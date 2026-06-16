"use client";

import { useRef, useState, useEffect } from "react";

function fmt(s: number) {
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, "0")}`;
}

export default function AudioPlayer({ src }: { src: string }) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState(false);

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    const onTime = () => setCurrent(el.currentTime);
    const onMeta = () => setDuration(el.duration || 0);
    const onEnd = () => setPlaying(false);
    const onErr = () => setError(true);
    el.addEventListener("timeupdate", onTime);
    el.addEventListener("loadedmetadata", onMeta);
    el.addEventListener("ended", onEnd);
    el.addEventListener("error", onErr);
    return () => {
      el.removeEventListener("timeupdate", onTime);
      el.removeEventListener("loadedmetadata", onMeta);
      el.removeEventListener("ended", onEnd);
      el.removeEventListener("error", onErr);
    };
  }, []);

  function togglePlay() {
    const el = audioRef.current;
    if (!el) return;
    if (playing) { el.pause(); setPlaying(false); }
    else { el.play(); setPlaying(true); }
  }

  function seek(v: number) {
    const el = audioRef.current;
    if (!el) return;
    el.currentTime = v;
    setCurrent(v);
  }

  const pct = duration > 0 ? (current / duration) * 100 : 0;

  return (
    <div style={{
      display: "flex",
      alignItems: "center",
      gap: 10,
      background: "var(--surface-2)",
      border: "1px solid var(--border)",
      borderRadius: 8,
      padding: "8px 12px",
      maxWidth: 480,
    }}>
      <audio ref={audioRef} src={src} preload="metadata" />

      <button
        onClick={togglePlay}
        disabled={error}
        style={{
          width: 32, height: 32, borderRadius: "50%",
          background: error ? "var(--surface-3)" : "var(--blue-2)",
          border: "none", cursor: error ? "not-allowed" : "pointer",
          display: "flex", alignItems: "center", justifyContent: "center",
          color: "#fff", flexShrink: 0, fontSize: 12,
          transition: "background .15s",
        }}
      >
        <i className={`fa-solid ${playing ? "fa-pause" : "fa-play"}`} style={{ marginLeft: playing ? 0 : 2 }} />
      </button>

      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)", flexShrink: 0, minWidth: 34 }}>
        {fmt(current)}
      </span>

      <div style={{ flex: 1, position: "relative", height: 4, borderRadius: 2, background: "var(--border)", cursor: "pointer" }}>
        <div style={{ position: "absolute", left: 0, top: 0, height: "100%", width: `${pct}%`, background: "var(--blue-2)", borderRadius: 2, pointerEvents: "none" }} />
        <input
          type="range"
          min={0}
          max={duration || 0}
          step={0.1}
          value={current}
          onChange={(e) => seek(Number(e.target.value))}
          style={{
            position: "absolute", inset: 0,
            width: "100%", height: "100%",
            opacity: 0, cursor: "pointer", margin: 0,
          }}
        />
      </div>

      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-4)", flexShrink: 0, minWidth: 34, textAlign: "right" }}>
        {duration > 0 ? fmt(duration) : "--:--"}
      </span>

      {error && (
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--red, #EF4444)" }}>
          not found
        </span>
      )}
    </div>
  );
}
