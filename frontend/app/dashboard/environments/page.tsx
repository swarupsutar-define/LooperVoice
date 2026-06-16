"use client";

import { useState, useEffect, useCallback } from "react";
import useSWR from "swr";
import { authFetcher } from "@/lib/fetcher";
import { useAuth } from "@/lib/auth";
import { useToast } from "@/components/ToastStack";

// ── Types ─────────────────────────────────────────────────────────────────────
type ClubInfo = { club_id: number; club_name: string };
type EnvCard = {
  env_name: string;
  base_url: string;
  status: string;
  latency_ms: number | null;
  latency_history: (number | null)[];
  last_ping_at: string | null;
  last_seen_at: string | null;
  clubs: ClubInfo[];
  active_calls: number;
  uptime_pct: number;
  uptime_bars: string[];
  error_msg: string | null;
};
type EnvsResponse = {
  environments: EnvCard[];
  total: number;
  healthy_count: number;
  total_active_calls: number;
  checked_at: string;
};

// ── Time helper ───────────────────────────────────────────────────────────────
function timeAgo(iso: string | null): string {
  if (!iso) return "—";
  const secs = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (secs < 5)  return "just now";
  if (secs < 60) return `${secs}s ago`;
  if (secs < 3600) return `${Math.floor(secs / 60)}m ago`;
  return `${Math.floor(secs / 3600)}h ago`;
}

// ── Sparkline SVG ─────────────────────────────────────────────────────────────
function Sparkline({ values, color }: { values: (number | null)[]; color: string }) {
  const pts = values.filter((v): v is number => v !== null);
  if (pts.length < 2) return <span className="sparkline-empty">——</span>;

  const W = 56, H = 18;
  const max = Math.max(...pts, 1);
  const coords = pts.map((v, i) => {
    const x = (i / (pts.length - 1)) * W;
    const y = H - (v / max) * H;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="sparkline-svg">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth="1.5"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={coords.join(" ")}
      />
    </svg>
  );
}

// ── Uptime Bar ────────────────────────────────────────────────────────────────
function UptimeBar({ bars, pct }: { bars: string[]; pct: number }) {
  const colorMap: Record<string, string> = {
    healthy:     "var(--green)",
    degraded:    "var(--amber)",
    unreachable: "var(--red)",
    unknown:     "var(--surface-3)",
  };
  const pctColor = pct >= 99 ? "var(--green)" : pct >= 90 ? "var(--amber)" : "var(--red)";

  return (
    <div className="env-uptime-row">
      <div className="env-uptime-bar-wrap">
        {bars.map((b, i) => (
          <span
            key={i}
            className="env-uptime-block"
            style={{ background: colorMap[b] ?? colorMap.unknown }}
            title={b}
          />
        ))}
      </div>
      <span className="env-uptime-pct" style={{ color: pctColor }}>
        {pct.toFixed(1)}% uptime
      </span>
    </div>
  );
}

// ── Latency display ───────────────────────────────────────────────────────────
function LatencyDisplay({ ms, history, status }: { ms: number | null; history: (number | null)[]; status: string }) {
  const color = status === "healthy" ? "var(--green)" : status === "degraded" ? "var(--amber)" : "var(--text-3)";
  const sparkColor = status === "healthy" ? "var(--green)" : status === "degraded" ? "var(--amber)" : "var(--border)";

  return (
    <div className="env-latency-wrap">
      <span className="env-metric-value" style={{ color }}>
        {ms !== null ? `${ms}ms` : "—"}
      </span>
      <Sparkline values={history} color={sparkColor} />
    </div>
  );
}

// ── Env Card ──────────────────────────────────────────────────────────────────
function EnvCardView({ card, onPing }: { card: EnvCard; onPing: (name: string) => Promise<void> }) {
  const [pinging, setPinging] = useState(false);
  const isUnreachable = card.status === "unreachable";
  const isUnknown = card.status === "unknown";

  async function handlePing() {
    if (pinging) return;
    setPinging(true);
    try { await onPing(card.env_name); } finally { setPinging(false); }
  }

  const badgeCls = isUnreachable ? "env-badge red" : card.status === "degraded" ? "env-badge amber" : isUnknown ? "env-badge gray" : "env-badge green";
  const badgeLabel = card.status.toUpperCase();

  return (
    <div className={`card env-card${isUnreachable ? " unreachable" : ""}`}>
      {/* Header */}
      <div className="env-card-header">
        <div className="env-card-title-row">
          <span className="env-name">{card.env_name}</span>
          <span className={badgeCls}>
            <span className="bdot" />
            {badgeLabel}
          </span>
        </div>
        <div className="env-card-actions">
          <button
            className="btn ghost xs"
            onClick={handlePing}
            disabled={pinging}
            title={isUnreachable ? "Retry Now" : "Ping Now"}
          >
            <i className={`fa-solid ${pinging ? "fa-spinner fa-spin" : isUnreachable ? "fa-rotate-right" : "fa-satellite-dish"}`} />
            {isUnreachable ? "Retry Now" : "Ping Now"}
          </button>
          <button className="btn ghost xs" disabled title="Logs">
            <i className="fa-solid fa-arrow-up-right-from-square" />
            Logs
          </button>
        </div>
      </div>

      {/* URL */}
      <div className="env-card-url">{card.base_url || "—"}</div>

      {/* Unreachable error box */}
      {isUnreachable && (
        <div className="env-error-box">
          <i className="fa-solid fa-triangle-exclamation" />
          <div>
            <div className="env-error-title">
              UNREACHABLE — Last seen {timeAgo(card.last_seen_at)}
            </div>
            {card.error_msg && (
              <div className="env-error-msg">{card.error_msg}</div>
            )}
          </div>
        </div>
      )}

      {/* 4-metric grid */}
      <div className="env-metrics-grid">
        <div className="env-metric">
          <span className="env-metric-label">LATENCY</span>
          <LatencyDisplay ms={card.latency_ms} history={card.latency_history} status={card.status} />
        </div>
        <div className="env-metric">
          <span className="env-metric-label">LAST PING</span>
          <span className="env-metric-value">{timeAgo(card.last_ping_at)}</span>
        </div>
        <div className="env-metric">
          <span className="env-metric-label">CLUBS ON ENV</span>
          <span className="env-metric-value">{card.clubs.length}</span>
        </div>
        <div className="env-metric">
          <span className="env-metric-label">ACTIVE CALLS</span>
          <span className="env-metric-value">
            {card.active_calls > 0 && <span className="live-dot" />}
            {card.active_calls}
          </span>
        </div>
      </div>

      {/* Clubs list */}
      {card.clubs.length > 0 && (
        <div className="env-clubs-section">
          <span className="env-clubs-label">CLUBS ({card.clubs.length})</span>
          <div className="env-clubs-list">
            {card.clubs.map((c) => (
              <span key={c.club_id} className="env-club-tag">{c.club_name}</span>
            ))}
          </div>
        </div>
      )}

      {/* 24h uptime bar */}
      <div className="env-uptime-section">
        <span className="env-metric-label">24H UPTIME</span>
        <UptimeBar bars={card.uptime_bars} pct={card.uptime_pct} />
      </div>
    </div>
  );
}

// ── Summary Bar ───────────────────────────────────────────────────────────────
function SummaryBar({ data, checkedAt }: { data: EnvsResponse; checkedAt: string | null }) {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, []);

  const total = data.total;
  const healthy = data.healthy_count;
  const degraded = data.environments.filter((e) => e.status === "degraded").length;
  const unreachable = data.environments.filter((e) => e.status === "unreachable").length;

  const healthyPct   = total ? (healthy / total) * 100 : 0;
  const degradedPct  = total ? (degraded / total) * 100 : 0;
  const unreachPct   = total ? (unreachable / total) * 100 : 0;

  return (
    <div className="env-summary-bar card">
      <div className="env-summary-left">
        <div className="env-summary-label">ENVIRONMENT STATUS</div>
        <div className="env-summary-count">
          <span className="env-summary-num">{healthy} / {total}</span>
          <span className="env-summary-sub">environments healthy</span>
        </div>
        <div className="env-progress-track">
          {healthyPct > 0  && <div className="env-progress-seg green"   style={{ width: `${healthyPct}%` }} />}
          {degradedPct > 0 && <div className="env-progress-seg amber"   style={{ width: `${degradedPct}%` }} />}
          {unreachPct > 0  && <div className="env-progress-seg red"     style={{ width: `${unreachPct}%` }} />}
        </div>
      </div>

      <div className="env-summary-right">
        <div className="env-summary-stat">
          <span className="env-summary-label">LAST GLOBAL CHECK</span>
          <span className="env-summary-val">{timeAgo(checkedAt)}</span>
          <span className="env-summary-hint">every 5 seconds</span>
        </div>
        <div className="env-summary-stat">
          <span className="env-summary-label">LIVE CALLS ACROSS ENVS</span>
          <span className="env-summary-val">
            {data.total_active_calls > 0 && <span className="live-dot" />}
            {data.total_active_calls} active
          </span>
        </div>
      </div>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function EnvironmentsPage() {
  const { authFetch } = useAuth();
  const { showToast, updateToast } = useToast();
  const [hideUnreachable, setHideUnreachable] = useState(false);
  const [pingingAll, setPingingAll] = useState(false);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);

  const { data, mutate } = useSWR<EnvsResponse>("/admin/environments", authFetcher, {
    refreshInterval: 5000,
    revalidateOnFocus: false,
    onSuccess: (d) => setCheckedAt(d.checked_at),
  });

  const handlePing = useCallback(async (envName: string) => {
    const toastId = showToast(`Pinging ${envName}…`, "info", {
      subtitle: "Awaiting response from ClubCaddie",
      persist: true,
      loading: true,
    });
    try {
      const resp = await authFetch(`/admin/environments/${encodeURIComponent(envName)}/ping`, { method: "POST" });
      if (resp?.ok) {
        const updated: EnvCard = await resp.json();
        mutate((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            environments: prev.environments.map((e) => e.env_name === envName ? updated : e),
          };
        }, false);

        if (updated.status === "unreachable") {
          updateToast(toastId, {
            message: `${envName} unreachable`,
            subtitle: updated.error_msg ?? "Connection failed",
            type: "error",
            loading: false,
            persist: false,
          });
        } else {
          const latency = updated.latency_ms !== null ? ` · ${updated.latency_ms}ms` : "";
          updateToast(toastId, {
            message: `${envName} reachable`,
            subtitle: `HTTP 200${latency}`,
            type: "success",
            loading: false,
            persist: false,
          });
        }
      } else {
        updateToast(toastId, {
          message: `${envName} ping failed`,
          subtitle: "Server returned an error",
          type: "error",
          loading: false,
          persist: false,
        });
      }
    } catch {
      updateToast(toastId, {
        message: `${envName} unreachable`,
        subtitle: "Network error",
        type: "error",
        loading: false,
        persist: false,
      });
    }
  }, [authFetch, mutate, showToast, updateToast]);

  async function handlePingAll() {
    if (pingingAll) return;
    setPingingAll(true);
    const toastId = showToast("Pinging all environments…", "info", {
      subtitle: "Awaiting responses from ClubCaddie",
      persist: true,
      loading: true,
    });
    try {
      const resp = await authFetch("/admin/environments/ping-all", { method: "POST" });
      if (resp?.ok) {
        const updated: EnvsResponse = await resp.json();
        setCheckedAt(updated.checked_at);
        mutate(updated, false);
        const healthy = updated.healthy_count;
        const total = updated.total;
        updateToast(toastId, {
          message: `Ping complete`,
          subtitle: `${healthy} / ${total} environments reachable`,
          type: healthy === total ? "success" : healthy > 0 ? "warning" : "error",
          loading: false,
          persist: false,
        });
      } else {
        updateToast(toastId, { message: "Ping All failed", type: "error", loading: false, persist: false });
      }
    } catch {
      updateToast(toastId, { message: "Ping All failed", subtitle: "Network error", type: "error", loading: false, persist: false });
    } finally {
      setPingingAll(false);
    }
  }

  const envs = data?.environments ?? [];
  const visible = hideUnreachable ? envs.filter((e) => e.status !== "unreachable") : envs;

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">INFRASTRUCTURE</div>
          <h1>Environments</h1>
          <div className="page-header-subtitle">ClubCaddie environment health and connectivity</div>
        </div>
        <div className="page-header-right">
          <button
            className={`btn ghost sm${hideUnreachable ? " active" : ""}`}
            onClick={() => setHideUnreachable((v) => !v)}
          >
            <i className="fa-solid fa-eye-slash" />
            {hideUnreachable ? "Show unreachable" : "Hide unreachable"}
          </button>
          <button className="btn primary sm" onClick={handlePingAll} disabled={pingingAll}>
            <i className={`fa-solid ${pingingAll ? "fa-spinner fa-spin" : "fa-satellite-dish"}`} />
            {pingingAll ? "Pinging…" : "Ping All"}
          </button>
        </div>
      </div>

      <div className="page-body">
        {data && <SummaryBar data={data} checkedAt={checkedAt} />}

        {!data && (
          <div className="env-loading">
            <i className="fa-solid fa-spinner fa-spin" style={{ marginRight: 8 }} />
            Loading environments…
          </div>
        )}

        {data && visible.length === 0 && (
          <div className="env-empty">
            <i className="fa-solid fa-circle-check" style={{ fontSize: 28, color: "var(--green)", marginBottom: 10 }} />
            <p>{hideUnreachable ? "All unreachable environments are hidden." : "No environments found in registry."}</p>
          </div>
        )}

        <div className="env-grid">
          {visible.map((card) => (
            <EnvCardView key={card.env_name} card={card} onPing={handlePing} />
          ))}
        </div>
      </div>
    </>
  );
}
