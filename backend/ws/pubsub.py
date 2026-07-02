import asyncio
import hashlib
import hmac
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis
from pydantic import ValidationError

from backend.config import settings
from backend.schemas.signal import SignalResponse

logger = logging.getLogger(__name__)

SIGNAL_EVENTS_CHANNEL = "arbitex:signal_events"
ALLOWED_EVENT_TYPES = frozenset({"signal_new", "signal_analyzed"})
SignalEventHandler = Callable[[dict[str, Any]], Awaitable[None]]


def _canonical_envelope_bytes(envelope: dict[str, Any]) -> bytes:
    return json.dumps(envelope, separators=(",", ":"), sort_keys=True).encode()


def _sign_envelope(envelope: dict[str, Any]) -> str:
    digest = hmac.new(
        settings.SIGNAL_EVENT_SECRET.encode(),
        _canonical_envelope_bytes(envelope),
        hashlib.sha256,
    )
    return digest.hexdigest()


def _verify_signed_message(raw: dict[str, Any]) -> dict[str, Any] | None:
    envelope = raw.get("envelope")
    signature = raw.get("sig")
    if not isinstance(envelope, dict) or not isinstance(signature, str):
        return None
    expected = _sign_envelope(envelope)
    if not hmac.compare_digest(expected, signature):
        logger.warning("[ws/pubsub] invalid event signature")
        return None
    return envelope


def _validate_client_event(envelope: dict[str, Any]) -> dict[str, Any] | None:
    event_type = envelope.get("type")
    if event_type not in ALLOWED_EVENT_TYPES:
        logger.warning("[ws/pubsub] rejected event type=%s", event_type)
        return None
    data = envelope.get("data")
    if not isinstance(data, dict):
        return None
    try:
        SignalResponse.model_validate(data)
    except ValidationError as e:
        logger.warning("[ws/pubsub] invalid signal payload: %s", e)
        return None
    return {"type": event_type, "data": data}


async def publish_signal_event(event_type: str, data: dict[str, Any]) -> None:
    envelope = {"type": event_type, "data": data}
    wire = json.dumps({"envelope": envelope, "sig": _sign_envelope(envelope)})
    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        await client.publish(SIGNAL_EVENTS_CHANNEL, wire)
    except Exception as e:
        logger.error("[ws/pubsub/publish] event_type=%s %s", event_type, e)
    finally:
        await client.aclose()


async def run_subscriber(handler: SignalEventHandler) -> None:
    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe(SIGNAL_EVENTS_CHANNEL)
    logger.info("[ws/pubsub] subscribed to %s", SIGNAL_EVENTS_CHANNEL)

    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                raw = json.loads(message["data"])
            except (TypeError, json.JSONDecodeError) as e:
                logger.warning("[ws/pubsub] invalid message: %s", e)
                continue
            if not isinstance(raw, dict):
                continue
            envelope = _verify_signed_message(raw)
            if envelope is None:
                continue
            client_event = _validate_client_event(envelope)
            if client_event is None:
                continue
            try:
                await handler(client_event)
            except Exception as e:
                logger.error("[ws/pubsub/handler] %s", e)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.error("[ws/pubsub] subscriber error: %s", e)
        raise
    finally:
        await pubsub.unsubscribe(SIGNAL_EVENTS_CHANNEL)
        await pubsub.aclose()
        await client.aclose()


if __name__ == "__main__":
    sample = {"type": "signal_new", "data": {"id": "00000000-0000-0000-0000-000000000001"}}
    sig = _sign_envelope(sample)
    assert _verify_signed_message({"envelope": sample, "sig": sig}) == sample
    assert _verify_signed_message({"envelope": sample, "sig": "bad"}) is None
    print("pubsub self-check ok")
