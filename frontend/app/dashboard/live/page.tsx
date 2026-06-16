"use client";

import { useState } from "react";
import { useLiveSSE } from "@/lib/useLiveSSE";
import { formatPhone, formatDurationLive } from "@/lib/formatters";
import type { LiveCallsResponse } from "@/lib/api";

const STAGE_LABELS: Record<string, string> = {
  initiated:      "Initiated",
  agent_ready:    "Agent Ready",
  greeting:       "Greeting",
  listening:      "Listening",
  lookup:         "Looking Up Customer",
  checking_slots: "Checking Slots",
  booking:        "Booking",
  cancelling:     "Cancelling",
  schedule_info:  "Schedule Info",
  wrapping_up:    "Wrapping Up",
};

const STAGE_COLOR: Record<string, string> = {
  initiated:      "muted",
  agent_ready:    "blue",
  greeting:       "blue",
  listening:      "green",
  lookup:         "amber",
  checking_slots: "amber",
  booking:        "amber",
  cancelling:     "red",
  schedule_info:  "blue",
  wrapping_up:    "muted",
};

const TOOL_INTENT: Record<string, string> = {
  lookup_customer:       "Customer identification",
  get_available_slots:   "Checking tee time availability",
  book_tee_time:         "Booking a tee time",
  cancel_booking:        "Cancelling a booking",
  get_tee_schedule_info: "Getting schedule information",
};

// ── Progress steps ──────────────────────────────────────────────────────────

const PROGRESS_STEPS = [
  { key: "incoming",  label: "Incoming",  color: "muted",  stages: new Set(["initiated"]) },
  { key: "routing",   label: "Routing",   color: "blue",   stages: new Set(["agent_ready", "greeting"]) },
  { key: "ai_active", label: "AI_Active", color: "green",  stages: new Set(["listening", "lookup", "checking_slots", "schedule_info"]) },
  { key: "booking",   label: "Booking",   color: "amber",  stages: new Set(["booking", "cancelling"]) },
  { key: "complete",  label: "Complete",  color: "green",  stages: new Set(["wrapping_up"]) },
] as const;

type StepColor = "muted" | "blue" | "green" | "amber";

const STEP_COLORS: Record<StepColor, { bg: string; shadow: string; anim: string }> = {
  muted: { bg: "var(--text-3)",  shadow: "rgba(107,122,153,0.3)", anim: "none" },
  blue:  { bg: "var(--blue)",    shadow: "rgba(59,130,246,0.55)",  anim: "pulse-blue 1.8s infinite" },
  green: { bg: "var(--green)",   shadow: "rgba(34,197,94,0.55)",   anim: "pulse-green 1.8s infinite" },
  amber: { bg: "var(--amber)",   shadow: "rgba(245,158,11,0.55)",  anim: "pulse-amber 1.8s infinite" },
};

function getStepIndex(stage: string): number {
  for (let i = 0; i < PROGRESS_STEPS.length; i++) {
    if ((PROGRESS_STEPS[i].stages as Set<string>).has(stage)) return i;
  }
  return 0;
}

function getStepKey(stage: string): string {
  return PROGRESS_STEPS[getStepIndex(stage)].key;
}

function fmtAgo(secs?: number | null): string {
  if (secs == null) return "—";
  if (secs < 60) return `${secs}s ago`;
  return `${Math.floor(secs / 60)}m ${secs % 60}s ago`;
}

function StageProgressBar({ stage }: { stage: string }) {
  const currentIdx = getStepIndex(stage);
  return (
    <div className="steps lc-steps">
      {PROGRESS_STEPS.map((s, i) => {
        const isDone = i < currentIdx;
        const isActive = i === currentIdx;
        const col = STEP_COLORS[s.color as StepColor];
        return (
          <div key={s.key} className={`step${isDone ? " done" : isActive ? " active" : ""}`}>
            <div
              className="node"
              style={isActive ? {
                background: col.bg,
                borderColor: col.bg,
                boxShadow: `0 0 0 0 ${col.shadow}`,
                animation: col.anim,
              } : undefined}
            >
              {isDone ? "✓" : i + 1}
            </div>
            <span>{s.label}</span>
          </div>
        );
      })}
    </div>
  );
}

function StageBadge({ stage }: { stage: string }) {
  const color = STAGE_COLOR[stage] ?? "muted";
  const label = STAGE_LABELS[stage] ?? stage;
  const isActive = ["listening", "lookup", "checking_slots", "booking", "cancelling"].includes(stage);
  return (
    <span className={`badge ${color}`} style={{ fontSize: ".68rem", gap: ".3rem" }}>
      {isActive && <span className="pulse-dot" style={{ width: 6, height: 6 }} />}
      {label}
    </span>
  );
}

// Footer badge — shows step-level label (ROUTING, AI_ACTIVE, BOOKING…) with step color
function StepBadge({ stage }: { stage: string }) {
  const step = PROGRESS_STEPS[getStepIndex(stage)];
  const col = STEP_COLORS[step.color as StepColor];
  const isActive = step.key !== "incoming" && step.key !== "complete";
  return (
    <span className={`badge ${step.color}`} style={{ fontSize: ".68rem", gap: ".3rem" }}>
      {isActive && (
        <span
          style={{
            width: 6, height: 6,
            borderRadius: "50%",
            background: col.bg,
            boxShadow: `0 0 0 0 ${col.shadow}`,
            animation: col.anim,
            display: "inline-block",
            flexShrink: 0,
          }}
        />
      )}
      {step.label}
    </span>
  );
}

export default function LiveCallsPage() {
  const [viewMode, setViewMode] = useState<"table" | "grid">("grid");
  const { data, connected, error } = useLiveSSE();

  const calls = data?.calls || [];
  const cnt = data?.count ?? 0;

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">MONITORING</div>
          <h1>Live Calls</h1>
          <div className="page-header-subtitle">
            <span
              className={`badge ${cnt > 0 ? "green" : "muted"}`}
              style={{ fontSize: ".72rem" }}
            >
              {cnt > 0 && <span className="pulse-dot" style={{ width: 7, height: 7 }} />}
              <span>{cnt}</span> ACTIVE
            </span>
          </div>
        </div>
        <div className="page-header-right">
          <div className="view-toggle">
            <button
              className={`view-toggle-btn${viewMode === "table" ? " active" : ""}`}
              onClick={() => setViewMode("table")}
              title="Table view"
            >
              <i className="fa-solid fa-table-list" /> Table
            </button>
            <button
              className={`view-toggle-btn${viewMode === "grid" ? " active" : ""}`}
              onClick={() => setViewMode("grid")}
              title="Grid view"
            >
              <i className="fa-solid fa-grip" /> Grid
            </button>
          </div>
          <span className={`badge ${connected ? "green" : error ? "red" : "muted"}`} style={{ fontSize: ".72rem" }}>
            <span className={connected ? "pulse-dot" : undefined} style={{ width: 6, height: 6 }} />
            {connected ? "Live" : error ? "Reconnecting…" : "Connecting…"}
          </span>
        </div>
      </div>

      <div className="page-body">
        {error && !connected && <p className="error-msg">SSE connection lost. Reconnecting…</p>}

        {viewMode === "table" ? (
          <div className="table-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>Caller</th>
                  <th>Club / Course</th>
                  <th>Env</th>
                  <th>Duration</th>
                  <th>Status</th>
                  <th>Last Tool</th>
                  <th>Turns</th>
                </tr>
              </thead>
              <tbody>
                {calls.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="empty-msg">
                      <i
                        className="fa-solid fa-tower-broadcast"
                        style={{ fontSize: "1.5rem", display: "block", marginBottom: ".5rem", color: "var(--text-4)" }}
                      />
                      No active calls — waiting for incoming calls
                    </td>
                  </tr>
                ) : (
                  calls.map((c) => (
                    <tr key={c.call_sid} className="live-row">
                      <td className="td-mono" style={{ fontWeight: 600 }}>
                        {formatPhone(c.caller_number)}
                        <div className="td-muted td-mono" style={{ fontSize: ".75rem", fontWeight: 400 }}>
                          → {formatPhone(c.called_number)}
                        </div>
                      </td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{c.club_name || `Club ${c.club_id}`}</div>
                        <div className="td-muted" style={{ fontSize: ".75rem" }}>{c.course_name || `Course ${c.course_id}`}</div>
                      </td>
                      <td>
                        {c.env_name ? (
                          <span className="badge muted" style={{ fontSize: ".7rem" }}>{c.env_name}</span>
                        ) : "—"}
                      </td>
                      <td style={{ fontFamily: "var(--font-display)", fontWeight: 700, fontSize: "1rem" }}>
                        {formatDurationLive(c.duration_secs)}
                      </td>
                      <td>
                        <StageBadge stage={c.call_stage ?? "initiated"} />
                      </td>
                      <td>
                        {c.last_tool ? (
                          <span className="badge muted" style={{ fontSize: ".7rem" }}>
                            <i className="fa-solid fa-wrench" style={{ marginRight: 3 }} />
                            {c.last_tool}()
                          </span>
                        ) : <span className="td-muted">—</span>}
                      </td>
                      <td>
                        <span className="badge muted">{c.turn_count} turns</span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="live-cards-grid">
            {calls.length === 0 ? (
              <div className="empty-msg" style={{ gridColumn: "1 / -1" }}>
                <i
                  className="fa-solid fa-tower-broadcast"
                  style={{ fontSize: "1.5rem", display: "block", marginBottom: ".5rem", color: "var(--text-4)" }}
                />
                No active calls — waiting for incoming calls
              </div>
            ) : (
              calls.map((c) => {
                const stage = c.call_stage ?? "initiated";
                const intent = TOOL_INTENT[c.last_tool ?? ""] ?? "";
                return (
                  <div key={c.call_sid} className="call-card" data-step={getStepKey(stage)}>
                    <div className="top-strip" />
                    <div className="body">

                      {/* Header: phone + duration */}
                      <div className="lc-header">
                        <div>
                          <div className="phone">{formatPhone(c.caller_number)}</div>
                          <div className="lc-club">
                            <span>{c.club_name || `Club ${c.club_id}`}</span>
                            {c.env_name && (
                              <span className="env-badge" data-env={c.env_name}>{c.env_name}</span>
                            )}
                          </div>
                        </div>
                        <div className="lc-duration-block">
                          <div className="lc-duration-label">Duration</div>
                          <div className="lc-duration-val">{formatDurationLive(c.duration_secs)}</div>
                        </div>
                      </div>

                      {/* Progress bar */}
                      <StageProgressBar stage={stage} />

                      {/* Intent detected */}
                      <div className="lc-intent-box">
                        <div className="lc-kv-label">Intent Detected</div>
                        <div className="lc-intent-text">{intent || "—"}</div>
                      </div>

                      {/* Tool call + turns */}
                      <div className="lc-kv-row">
                        <div>
                          <div className="lc-kv-label">Last Tool Call</div>
                          <div className="lc-kv-val lc-mono">
                            {c.last_tool ? `${c.last_tool}()` : "—"}
                          </div>
                        </div>
                        <div>
                          <div className="lc-kv-label">Triggered</div>
                          <div className="lc-kv-val lc-mono">
                            {fmtAgo(c.last_tool_secs_ago)}
                          </div>
                        </div>
                      </div>

                      {/* Footer: CallSid + step badge */}
                      <div className="lc-footer">
                        <span className="lc-callsid">
                          CallSid: {c.call_sid.slice(0, 14)}…
                        </span>
                        <StepBadge stage={stage} />
                      </div>

                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}
      </div>
    </>
  );
}
