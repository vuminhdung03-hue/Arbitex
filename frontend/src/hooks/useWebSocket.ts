import { useEffect, useRef, useState } from "react";

type WsMessage = { type: string; data: unknown };

export function useWebSocket(url: string, onMessage: (msg: WsMessage) => void) {
  const [connected, setConnected] = useState(false);
  const handlerRef = useRef(onMessage);
  handlerRef.current = onMessage;

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let stopped = false;

    function clearTimers() {
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
    }

    function connect() {
      ws = new WebSocket(url);

      ws.onopen = () => setConnected(true);

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data as string) as WsMessage;
          handlerRef.current(msg);
        } catch {
          // ponytail: ignore malformed frames
        }
      };

      ws.onclose = () => {
        setConnected(false);
        clearTimers();
        if (!stopped) {
          reconnectTimer = setTimeout(connect, 3000);
        }
      };

      pingTimer = setInterval(() => {
        if (ws?.readyState === WebSocket.OPEN) ws.send("ping");
      }, 30_000);
    }

    connect();

    return () => {
      stopped = true;
      clearTimers();
      ws?.close();
    };
  }, [url]);

  return { connected };
}
