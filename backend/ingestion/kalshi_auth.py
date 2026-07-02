import base64
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_SIGN_PATH = "/trade-api/v2/markets"


_cached_key: rsa.RSAPrivateKey | None = None
_cached_key_path: str | None = None


def load_private_key(path: str) -> rsa.RSAPrivateKey:
    pem = Path(path).read_bytes()
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise TypeError(f"Kalshi private key at {path} is not RSA")
    return key


def get_private_key(path: str) -> rsa.RSAPrivateKey | None:
    """Load and cache the private key; return None if the file is missing or invalid."""
    global _cached_key, _cached_key_path
    if _cached_key is not None and _cached_key_path == path:
        return _cached_key
    try:
        key = load_private_key(path)
    except (OSError, TypeError, ValueError):
        return None
    _cached_key = key
    _cached_key_path = path
    return key


def sign_request(private_key: rsa.RSAPrivateKey, method: str, path: str) -> dict[str, str]:
    timestamp = str(int(time.time() * 1000))
    sign_path = path.split("?", 1)[0]
    message = f"{timestamp}{method.upper()}{sign_path}".encode()
    signature = private_key.sign(
        message,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.DIGEST_LENGTH,
        ),
        hashes.SHA256(),
    )
    return {
        "KALSHI-ACCESS-TIMESTAMP": timestamp,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode(),
    }


def auth_headers(
    api_key_id: str,
    private_key: rsa.RSAPrivateKey,
    method: str = "GET",
    path: str = _SIGN_PATH,
) -> dict[str, str]:
    return {
        "KALSHI-ACCESS-KEY": api_key_id,
        **sign_request(private_key, method, path),
    }


if __name__ == "__main__":
    from backend.config import settings

    if not settings.KALSHI_API_KEY_ID or not settings.KALSHI_PRIVATE_KEY_PATH:
        raise SystemExit("Set KALSHI_API_KEY_ID and KALSHI_PRIVATE_KEY_PATH to run self-check")
    key = load_private_key(settings.KALSHI_PRIVATE_KEY_PATH)
    headers = auth_headers(settings.KALSHI_API_KEY_ID, key)
    assert headers["KALSHI-ACCESS-KEY"] == settings.KALSHI_API_KEY_ID
    assert len(headers["KALSHI-ACCESS-SIGNATURE"]) > 20
    print("kalshi_auth self-check ok")
