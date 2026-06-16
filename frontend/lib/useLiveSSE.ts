"use client";

import { useEffect, useRef, useState } from "react";
import type { LiveCallsResponse } from "@/lib/api";

const EMPTY: LiveCallsResponse = { calls: [], count: 0 };
const RETRY_DELAY_MS = 3000;

// Connect directly to FastAPI — bypasses Next.js proxy/Route Handler hop.
// Falls back to same-origin /api/live-stream if NEXT_PUBLIC_API_BASE_URL is unset.
function buildSseUrl(token: string): string {
  const base =
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    (typeof window !== "undefined" ? window.location.origin : "");
  return `${base}/admin/live/stream?token=${encodeURIComponent(token)}`;
}

export function useLiveSSE(): {
  data: LiveCallsResponse;
  connected: boolean;
  error: boolean;
} {
  const [data, setData] = useState<LiveCallsResponse>(EMPTY);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(false);
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    let destroyed = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    function connect() {
      if (destroyed) return;

      const token = localStorage.getItem("dashboard_token");
      if (!token) {
        window.location.href = "/login";
        return;
      }

      const es = new EventSource(buildSseUrl(token));
      esRef.current = es;

      es.onopen = () => {
        setConnected(true);
        setError(false);
      };

      es.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data) as LiveCallsResponse;
          setData(payload);
        } catch {
          // ignore malformed frames
        }
      };

      es.onerror = () => {
        setConnected(false);
        setError(true);
        es.close();
        esRef.current = null;
        if (!destroyed) {
          retryTimer = setTimeout(connect, RETRY_DELAY_MS);
        }
      };
    }

    connect();

    return () => {
      destroyed = true;
      if (retryTimer) clearTimeout(retryTimer);
      esRef.current?.close();
      esRef.current = null;
    };
  }, []);

  return { data, connected, error };
}
