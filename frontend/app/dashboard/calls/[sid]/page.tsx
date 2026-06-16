"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import {
  formatUtc,
  formatPhone,
  formatDuration,
  formatNumber,
  formatCost,
} from "@/lib/formatters";
import StatusBadge from "@/components/StatusBadge";
import AudioPlayer from "@/components/AudioPlayer";
import type { CallDetail } from "@/lib/api";

const META_FIELDS = [
  { key: "call_sid",          label: "Call SID",          fmt: "mono" },
  { key: "call_status",       label: "Status",             fmt: "badge" },
  { key: "caller_number",     label: "Caller",             fmt: "phone" },
  { key: "called_number",     label: "Called",             fmt: "phone" },
  { key: "club_id",           label: "Club ID",            fmt: "mono" },
  { key: "course_id",         label: "Course ID",          fmt: "mono" },
  { key: "started_at",        label: "Started",            fmt: "utc" },
  { key: "ended_at",          label: "Ended",              fmt: "utc" },
  { key: "duration_secs",     label: "Duration",           fmt: "duration" },
  { key: "recording_path",    label: "Recording",          fmt: "audio" },
];

// ── Cost Breakdown Card ───────────────────────────────────────────────────────
function CostBreakdownCard({ data }: { data: CallDetail }) {
  const providerLabel = (provider: string, model: string) => {
    const p = (provider || "").toLowerCase();
    const name = p === "openai" ? "OpenAI" : p === "cartesia" ? "Cartesia" : p === "elevenlabs" ? "ElevenLabs" : p || "—";
    return model ? `${name} · ${model}` : name;
  };

  const rows: { label: string; sub: string; metric: string; cost: number }[] = [
    {
      label: "LLM",
      sub: "GPT-4o",
      metric: data.total_tokens ? `${(data.total_tokens).toLocaleString()} tokens` : "—",
      cost: data.estimated_cost_usd ?? 0,
    },
    {
      label: "TTS",
      sub: providerLabel(data.tts_provider ?? "", data.tts_model ?? ""),
      metric: data.tts_characters ? `${data.tts_characters.toLocaleString()} chars` : "—",
      cost: data.tts_cost_usd ?? 0,
    },
    {
      label: "STT",
      sub: (data.stt_provider || "deepgram").toLowerCase() === "openai" ? "OpenAI Whisper" : "Deepgram",
      metric: data.stt_audio_secs ? `${Math.round(data.stt_audio_secs)}s audio` : "—",
      cost: data.stt_cost_usd ?? 0,
    },
    {
      label: "PSTN",
      sub: "Twilio",
      metric: data.duration_secs ? `${Math.ceil(data.duration_secs / 60)} min billed` : "—",
      cost: data.twilio_cost_usd ?? 0,
    },
  ];

  const rowTotal = rows.reduce((s, r) => s + r.cost, 0);
  const total = rowTotal > 0 ? rowTotal : (data.total_cost_usd ?? 0);
  const hasAny = rows.some((r) => r.cost > 0);

  if (!hasAny) return null;

  return (
    <div className="card" style={{ marginBottom: "1.25rem" }}>
      <div className="card-title">
        <i className="fa-solid fa-receipt" /> Cost Breakdown
        <span style={{ marginLeft: "auto", fontFamily: "var(--font-mono)", fontSize: 10.5, color: "var(--text-3)" }}>
          Total&nbsp;
          <span style={{ color: "var(--green)", fontFamily: "var(--font-mono)" }}>
            {formatCost(total)}
          </span>
        </span>
      </div>
      <div style={{ padding: "4px 0 8px" }}>
        {rows.map((row) => (
          <div
            key={row.label}
            style={{
              display: "grid",
              gridTemplateColumns: "100px 1fr auto auto",
              alignItems: "center",
              gap: "0 16px",
              padding: "10px 18px",
              borderBottom: "1px solid var(--border-soft)",
            }}
          >
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: ".1em" }}>
              {row.label}
            </span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--text-2)" }}>
              {row.sub}
            </span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--text-3)", textAlign: "right" }}>
              {row.metric}
            </span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 13, color: row.cost > 0 ? "var(--green)" : "var(--text-4)", textAlign: "right", minWidth: 80 }}>
              {row.cost > 0 ? formatCost(row.cost) : "—"}
            </span>
          </div>
        ))}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "100px 1fr auto auto",
            alignItems: "center",
            gap: "0 16px",
            padding: "12px 18px 6px",
          }}
        >
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: ".1em" }}>
            Total
          </span>
          <span />
          <span />
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 14, fontWeight: 600, color: "var(--green)", textAlign: "right", minWidth: 80 }}>
            {formatCost(total)}
          </span>
        </div>
      </div>
    </div>
  );
}

export default function CallDetailPage() {
  const { sid } = useParams<{ sid: string }>();
  const { authFetch } = useAuth();
  const [data, setData] = useState<CallDetail | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      try {
        const resp = await authFetch(`/admin/calls/${encodeURIComponent(sid)}`);
        if (!resp) return;
        if (resp.status === 404) { setNotFound(true); return; }
        if (!resp.ok) { setError("Server error loading call detail."); return; }
        setData(await resp.json());
      } catch {
        setError("Failed to load call detail. Please try again.");
      }
    }
    if (sid) load();
  }, [sid, authFetch]);

  function renderMetaValue(fmt: string, val: unknown) {
    if (fmt === "badge") return <StatusBadge status={String(val)} />;
    if (fmt === "phone")
      return (
        <span style={{ fontFamily: "var(--font-mono)", color: "var(--blue-2)" }}>
          {formatPhone(String(val))}
        </span>
      );
    if (fmt === "mono")
      return (
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--text-2)" }}>
          {String(val)}
        </span>
      );
    if (fmt === "utc") return <span>{formatUtc(String(val))}</span>;
    if (fmt === "duration")
      return <span style={{ fontFamily: "var(--font-display)" }}>{formatDuration(Number(val))}</span>;
    if (fmt === "number")
      return <span style={{ fontFamily: "var(--font-mono)" }}>{formatNumber(Number(val))}</span>;
    if (fmt === "cost")
      return (
        <span style={{ fontFamily: "var(--font-mono)", color: "var(--green)" }}>
          {formatCost(Number(val))}
        </span>
      );
    if (fmt === "audio") {
      const src = `/${String(val)}`;
      return (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <AudioPlayer src={src} />
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--text-4)", wordBreak: "break-all" }}>
            {String(val)}
          </span>
        </div>
      );
    }
    return <span>{String(val)}</span>;
  }

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">CALL LOGS / DETAIL</div>
          <h1>{data ? `Call: ${data.call_sid}` : "Call Detail"}</h1>
          <div
            className="page-header-subtitle"
            style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}
          >
            {data ? formatUtc(data.started_at) : ""}
          </div>
        </div>
        <div className="page-header-right">
          <Link href="/dashboard/calls" className="btn ghost sm">
            <i className="fa-solid fa-arrow-left" /> Back to Logs
          </Link>
        </div>
      </div>

      <div className="page-body">
        {notFound && (
          <div className="card not-found">
            <i className="fa-solid fa-circle-xmark" />
            <p>Call not found.</p>
            <Link href="/dashboard/calls" className="btn ghost sm" style={{ marginTop: ".75rem" }}>
              ← Back to Call Logs
            </Link>
          </div>
        )}

        {error && <p className="error-msg">{error}</p>}

        {data && (
          <>
            {/* Call metadata */}
            <div className="card" style={{ marginBottom: "1.25rem" }}>
              <div className="card-title">
                <i className="fa-solid fa-circle-info" /> Call Information
              </div>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
                  gap: 0,
                }}
              >
                {META_FIELDS.map((field) => {
                  const val = (data as unknown as Record<string, unknown>)[field.key];
                  if (val == null || val === "") return null;
                  return (
                    <div
                      key={field.key}
                      style={{
                        padding: "12px 18px",
                        borderBottom: "1px solid var(--border-soft)",
                        borderRight: "1px solid var(--border-soft)",
                        ...(field.fmt === "audio" ? { gridColumn: "span 2" } : {}),
                      }}
                    >
                      <div
                        style={{
                          fontFamily: "var(--font-mono)",
                          fontSize: 10,
                          color: "var(--text-3)",
                          textTransform: "uppercase",
                          letterSpacing: ".1em",
                          marginBottom: 5,
                        }}
                      >
                        {field.label}
                      </div>
                      <div style={{ fontSize: 13, color: "var(--text)" }}>
                        {renderMetaValue(field.fmt, val)}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Cost Breakdown */}
            <CostBreakdownCard data={data} />

            {/* Transcript */}
            <div className="card">
              <div className="card-title">
                <i className="fa-solid fa-comments" /> Transcript
                <span
                  style={{
                    marginLeft: "auto",
                    fontFamily: "var(--font-mono)",
                    fontSize: "10.5px",
                    color: "var(--text-3)",
                  }}
                >
                  {data.turns?.length
                    ? `${data.turns.length} turn${data.turns.length === 1 ? "" : "s"}`
                    : ""}
                </span>
              </div>
              <div className="timeline" style={{ padding: "4px 18px 12px", maxHeight: "60vh", overflowY: "auto" }}>
                {!data.turns || data.turns.length === 0 ? (
                  <div className="empty-msg">No transcript recorded.</div>
                ) : (
                  data.turns.map((turn, i) => {
                    const isUser = (turn.role || "").toLowerCase() === "user";
                    const nodeCls = isUser ? "node blue" : "node green";
                    const badgeCls = isUser ? "badge blue" : "badge violet";
                    const roleLabel = isUser ? "Caller" : "Bot";
                    const fullTs = turn.timestamp ? formatUtc(turn.timestamp) : "—";
                    const timeOnly = turn.timestamp
                      ? formatUtc(turn.timestamp)
                          .replace(/^\d{4}-\d{2}-\d{2} /, "")
                          .replace(" UTC", "")
                      : "—";
                    return (
                      <div
                        key={i}
                        className="t-row"
                        style={{
                          alignItems: "start",
                          gridTemplateColumns: "72px 18px 1fr 28px",
                        }}
                      >
                        <div
                          className="ts"
                          title={fullTs}
                          style={{ paddingTop: 3, wordBreak: "keep-all" }}
                        >
                          {timeOnly}
                        </div>
                        <div className={nodeCls} style={{ marginTop: 5 }} />
                        <div
                          className="label"
                          style={{
                            display: "flex",
                            flexDirection: "column",
                            gap: 4,
                            minWidth: 0,
                            paddingBottom: 6,
                          }}
                        >
                          <div>
                            <span
                              className={badgeCls}
                              style={{ fontSize: ".6rem", letterSpacing: ".06em" }}
                            >
                              {roleLabel}
                            </span>
                          </div>
                          <div
                            style={{
                              lineHeight: 1.55,
                              color: "var(--text)",
                              wordBreak: "break-word",
                            }}
                          >
                            {turn.content || ""}
                          </div>
                        </div>
                        <div className="meta" style={{ paddingTop: 3, textAlign: "right" }}>
                          #{turn.turn_index != null ? turn.turn_index : "—"}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </>
  );
}
