"use client";

import useSWR from "swr";
import Link from "next/link";
import { useState } from "react";
import { authFetcher } from "@/lib/fetcher";
import { useLiveSSE } from "@/lib/useLiveSSE";
import {
  formatNumber,
  formatDuration,
  formatDurationLive,
  formatPhone,
  formatRelativeTime,
} from "@/lib/formatters";
import type { DashboardSummary } from "@/lib/api";

export default function DashboardPage() {
  const [autoRefresh, setAutoRefresh] = useState(true);

  const { data: summary, mutate: mutateSummary } = useSWR<DashboardSummary>(
    "/admin/dashboard/summary",
    authFetcher,
    { refreshInterval: autoRefresh ? 15000 : 0 }
  );


  const { data: liveData } = useLiveSSE();

  const { data: registryData } = useSWR(
    "/admin/registry?page_size=100",
    authFetcher,
    { refreshInterval: autoRefresh ? 60000 : 0 }
  );

  function refresh() {
    mutateSummary();
  }

  const activeCount = liveData?.count ?? 0;
  const activity = summary?.recent_activity || [];
  const regItems = registryData?.items || [];
  const regActive = regItems.filter((r: { status: string }) => r.status === "active").length;

  const envs = [
    { name: "IVR", status: "HEALTHY", color: "green" },
    { name: "DB", status: "HEALTHY", color: "green" },
    { name: "API", status: "HEALTHY", color: "green" },
  ];

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">OVERVIEW</div>
          <h1>System Dashboard</h1>
          <div className="page-header-subtitle" style={{ fontSize: 12 }}>
            {summary ? `Updated ${new Date().toLocaleTimeString("en-US", { hour12: false })}` : ""}
          </div>
        </div>
        <div className="page-header-right">
          <span className="chip">
            <i className="fa-solid fa-circle-check" /> System Healthy
          </span>
          <label className="toggle-wrap">
            <span>Auto-refresh</span>
            <span className="toggle">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
              />
              <span className="toggle-track" />
              <span className="toggle-thumb" />
            </span>
          </label>
          <button className="btn ghost sm" onClick={refresh}>
            <i className="fa-solid fa-rotate-right" /> Refresh
          </button>
        </div>
      </div>

      <div className="page-body">
        {/* Stat cards */}
        <div className="stat-grid" style={{ marginBottom: "1.75rem" }}>
          <div className="stat-card live">
            <div className="label">
              <span>
                <span className="live-dot" /> Active Calls
              </span>
            </div>
            <div className="value">{activeCount}</div>
            <div className="row">
              <span className="delta flat">live now</span>
            </div>
          </div>
          <div className="stat-card">
            <div className="label">
              <span>Calls Today</span>
              <span className="metric-icon green">
                <i className="fa-solid fa-calendar-day" />
              </span>
            </div>
            <div className="value">{summary?.calls_today ?? "—"}</div>
            <div className="row">
              <span style={{ color: "var(--text-3)" }}>since midnight UTC</span>
            </div>
          </div>
          <div className="stat-card">
            <div className="label">
              <span>Total Calls</span>
              <span className="metric-icon muted">
                <i className="fa-solid fa-phone" />
              </span>
            </div>
            <div className="value">
              {summary?.total_calls != null ? formatNumber(summary.total_calls) : "—"}
            </div>
            <div className="row">
              <span style={{ color: "var(--text-3)" }}>all time</span>
            </div>
          </div>
          <div className="stat-card">
            <div className="label">
              <span>Avg Duration</span>
              <span className="metric-icon violet">
                <i className="fa-solid fa-clock" />
              </span>
            </div>
            <div className="value">
              {summary?.avg_duration_secs != null
                ? formatDuration(summary.avg_duration_secs)
                : "—"}
            </div>
            <div className="row">
              <span style={{ color: "var(--text-3)" }}>per call</span>
            </div>
          </div>
          <div className="stat-card">
            <div className="label">
              <span>Total Cost</span>
              <span className="metric-icon amber">
                <i className="fa-solid fa-dollar-sign" />
              </span>
            </div>
            <div className="value">
              {summary?.total_cost_usd != null
                ? "$" + Number(summary.total_cost_usd).toFixed(4)
                : "—"}
            </div>
            <div className="row">
              <span style={{ color: "var(--text-3)" }}>all time (USD)</span>
            </div>
          </div>
        </div>

        {/* Two-column section */}
        <div className="section-row">
          {/* Left column */}
          <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
            {/* Active calls live table */}
            <div className="card" style={{ padding: 0, overflow: "hidden" }}>
              <div
                style={{
                  padding: "1rem 1.25rem",
                  borderBottom: "1px solid var(--border)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: ".65rem" }}>
                  {activeCount > 0 && <span className="pulse-dot" />}
                  <span style={{ fontSize: ".86rem", fontWeight: 600, color: "var(--text)" }}>
                    Active Calls
                  </span>
                  <span className={`badge ${activeCount > 0 ? "green" : "muted"}`}>
                    {activeCount}
                  </span>
                </div>
                <Link href="/dashboard/live" className="btn ghost sm">
                  <i className="fa-solid fa-arrow-up-right-from-square" /> View All
                </Link>
              </div>
              <div className="table-wrap" style={{ border: "none", borderRadius: 0, boxShadow: "none" }}>
                <table>
                  <thead>
                    <tr>
                      <th>Caller</th>
                      <th>Called</th>
                      <th>Duration</th>
                      <th>Turns</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {!liveData?.calls || liveData.calls.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="empty-msg">
                          No active calls
                        </td>
                      </tr>
                    ) : (
                      liveData.calls.map((c) => (
                        <tr key={c.call_sid} className="live-row">
                          <td className="td-mono">{formatPhone(c.caller_number)}</td>
                          <td className="td-mono td-muted">{formatPhone(c.called_number)}</td>
                          <td style={{ fontFamily: "var(--font-display)", fontWeight: 600 }}>
                            {formatDurationLive(c.duration_secs)}
                          </td>
                          <td className="td-mono">{c.turn_count}</td>
                          <td>
                            <span className="badge green">
                              <span
                                className="pulse-dot"
                                style={{ width: 6, height: 6, marginRight: 3 }}
                              />
                              Live
                            </span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Recent Activity */}
            <div className="card">
              <div className="card-title">
                <i className="fa-solid fa-clock-rotate-left" /> Recent Activity
              </div>
              <div className="activity-feed">
                {activity.length === 0 ? (
                  <div className="empty-msg" style={{ padding: ".75rem 0" }}>
                    No recent activity
                  </div>
                ) : (
                  activity.map((item, i) => {
                    const evt = (item.event || "").toLowerCase();
                    const dotColor = evt.includes("completed")
                      ? "var(--green)"
                      : evt.includes("failed") || evt.includes("busy")
                      ? "var(--red)"
                      : "var(--text-3)";
                    return (
                      <div className="activity-item" key={i}>
                        <span
                          style={{
                            width: 8,
                            height: 8,
                            borderRadius: "50%",
                            background: dotColor,
                            flexShrink: 0,
                            marginTop: 4,
                          }}
                        />
                        <div style={{ flex: 1 }}>
                          <div style={{ fontSize: 12.5, color: "var(--text)", fontWeight: 500 }}>
                            {item.event}
                          </div>
                          <div style={{ fontSize: 12, color: "var(--text-3)" }}>
                            {formatPhone(item.detail)}
                          </div>
                        </div>
                        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)" }}>
                          {formatRelativeTime(item.timestamp)}
                        </span>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>

          {/* Right column */}
          <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
            {/* Environment Health */}
            <div className="card">
              <div className="card-title">
                <i className="fa-solid fa-server" /> Environment Health
              </div>
              <div className="env-grid" style={{ padding: "0 18px 16px" }}>
                {envs.map((e) => (
                  <div className="env-card" key={e.name}>
                    <div className="env-name">{e.name}</div>
                    <div className="status">
                      <span className="dot" style={{ background: `var(--${e.color})` }} />
                      {e.status}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Registry quick stats */}
            <div className="card">
              <div className="card-title">
                <i className="fa-solid fa-database" /> Registry
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 0, padding: "0 18px 16px" }}>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    padding: "10px 0",
                    borderBottom: "1px solid var(--border-soft)",
                    fontSize: ".84rem",
                  }}
                >
                  <span style={{ color: "var(--text-3)" }}>Total Mappings</span>
                  <span
                    style={{
                      fontWeight: 600,
                      color: "var(--text)",
                      fontFamily: "var(--font-mono)",
                    }}
                  >
                    {registryData?.total ?? "—"}
                  </span>
                </div>
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    padding: "10px 0",
                    borderBottom: "1px solid var(--border-soft)",
                    fontSize: ".84rem",
                  }}
                >
                  <span style={{ color: "var(--text-3)" }}>Active</span>
                  <span
                    style={{
                      fontWeight: 600,
                      color: "var(--green)",
                      fontFamily: "var(--font-mono)",
                    }}
                  >
                    {registryData ? regActive : "—"}
                  </span>
                </div>
                <div style={{ paddingTop: 12 }}>
                  <Link href="/dashboard/registry" className="btn ghost sm btn-full">
                    <i className="fa-solid fa-list-check" /> Manage Registry
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </div>

      </div>
    </>
  );
}
