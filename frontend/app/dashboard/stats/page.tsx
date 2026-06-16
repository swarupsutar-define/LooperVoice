"use client";

import useSWR from "swr";
import { authFetcher } from "@/lib/fetcher";
import { formatNumber, formatDuration, formatCost } from "@/lib/formatters";
import type { CallStats, CostByProviderResponse, ComboStatsItem } from "@/lib/api";

function providerLabel(p: string) {
  const m: Record<string, string> = { openai: "OpenAI", cartesia: "Cartesia", elevenlabs: "ElevenLabs", deepgram: "Deepgram" };
  return m[p.toLowerCase()] ?? p;
}

export default function StatsPage() {
  const { data: stats } = useSWR<CallStats>("/admin/calls/stats", authFetcher, { refreshInterval: 60000 });
  const { data: cost }  = useSWR<CostByProviderResponse>("/admin/calls/cost-by-provider", authFetcher, { refreshInterval: 60000 });
  const { data: combos } = useSWR<ComboStatsItem[]>("/admin/calls/combo-stats", authFetcher, { refreshInterval: 60000 });

  const loaded = !!stats && !!cost;

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">ANALYTICS</div>
          <h1>Usage &amp; Cost</h1>
          <div className="page-header-subtitle">All-time call statistics and provider cost breakdown</div>
        </div>
      </div>

      <div className="page-body">

        {/* Summary stat cards */}
        <div className="stat-grid" style={{ marginBottom: "1.75rem" }}>
          <div className="stat-card">
            <div className="label">
              <span>Total Calls</span>
              <span className="metric-icon muted"><i className="fa-solid fa-phone" /></span>
            </div>
            <div className="value">{stats ? formatNumber(stats.total_calls) : "—"}</div>
            <div className="row"><span style={{ color: "var(--text-3)" }}>all time</span></div>
          </div>

          <div className="stat-card">
            <div className="label">
              <span>Avg Duration</span>
              <span className="metric-icon violet"><i className="fa-solid fa-clock" /></span>
            </div>
            <div className="value">{stats?.avg_duration_secs != null ? formatDuration(stats.avg_duration_secs) : "—"}</div>
            <div className="row"><span style={{ color: "var(--text-3)" }}>per call</span></div>
          </div>

          <div className="stat-card">
            <div className="label">
              <span>Total Tokens</span>
              <span className="metric-icon blue"><i className="fa-solid fa-brain" /></span>
            </div>
            <div className="value">{stats ? formatNumber(stats.total_tokens) : "—"}</div>
            <div className="row">
              <span style={{ color: "var(--text-3)", fontFamily: "var(--font-mono)", fontSize: 11 }}>
                {stats ? `${formatNumber(stats.total_prompt_tokens)} in · ${formatNumber(stats.total_completion_tokens)} out` : ""}
              </span>
            </div>
          </div>

          <div className="stat-card">
            <div className="label">
              <span>Total Cost</span>
              <span className="metric-icon amber"><i className="fa-solid fa-dollar-sign" /></span>
            </div>
            <div className="value" style={{ color: "var(--green)" }}>
              {cost ? formatCost(cost.grand_total_cost_usd) : "—"}
            </div>
            <div className="row"><span style={{ color: "var(--text-3)" }}>all providers combined</span></div>
          </div>
        </div>

        {/* Cost by Provider */}
        <div className="card">
          <div className="card-title">
            <i className="fa-solid fa-chart-pie" /> Cost by Provider
            <span style={{ marginLeft: "auto", fontFamily: "var(--font-mono)", fontSize: 10.5, color: "var(--text-3)" }}>
              all time · {stats ? formatNumber(stats.total_calls) : "—"} total calls
            </span>
          </div>

          <table className="tbl">
            <thead>
              <tr>
                <th>Service</th>
                <th>Provider</th>
                <th style={{ textAlign: "right" }}>Calls</th>
                <th style={{ textAlign: "right" }}>Usage</th>
                <th style={{ textAlign: "right" }}>Cost (USD)</th>
                <th style={{ textAlign: "right" }}>Share</th>
              </tr>
            </thead>
            <tbody>
              {!loaded ? (
                <tr><td colSpan={6} className="empty-msg">Loading…</td></tr>
              ) : (
                <>
                  {cost!.llm.total_cost_usd > 0 && (
                    <tr>
                      <td><span className="badge violet">LLM</span></td>
                      <td><span className="mono" style={{ color: "var(--text-2)" }}>GPT-4o</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{formatNumber(stats!.total_calls)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{formatNumber(cost!.llm.total_tokens)} tokens</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--green)" }}>{formatCost(cost!.llm.total_cost_usd)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{cost!.grand_total_cost_usd > 0 ? ((cost!.llm.total_cost_usd / cost!.grand_total_cost_usd) * 100).toFixed(1) + "%" : "—"}</span></td>
                    </tr>
                  )}

                  {cost!.tts.map((t) => (
                    <tr key={`tts-${t.provider}`}>
                      <td><span className="badge blue">TTS</span></td>
                      <td><span className="mono" style={{ color: "var(--text-2)" }}>{providerLabel(t.provider)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{formatNumber(t.call_count)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{formatNumber(t.total_chars)} chars</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--green)" }}>{formatCost(t.total_cost_usd)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{cost!.grand_total_cost_usd > 0 ? ((t.total_cost_usd / cost!.grand_total_cost_usd) * 100).toFixed(1) + "%" : "—"}</span></td>
                    </tr>
                  ))}

                  {cost!.stt.map((s) => (
                    <tr key={`stt-${s.provider}`}>
                      <td><span className="badge amber">STT</span></td>
                      <td><span className="mono" style={{ color: "var(--text-2)" }}>{providerLabel(s.provider)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{formatNumber(s.call_count)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{Math.round(s.total_secs)}s audio</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--green)" }}>{formatCost(s.total_cost_usd)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{cost!.grand_total_cost_usd > 0 ? ((s.total_cost_usd / cost!.grand_total_cost_usd) * 100).toFixed(1) + "%" : "—"}</span></td>
                    </tr>
                  ))}

                  {cost!.twilio.total_cost_usd > 0 && (
                    <tr>
                      <td><span className="badge muted">PSTN</span></td>
                      <td><span className="mono" style={{ color: "var(--text-2)" }}>Twilio</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{formatNumber(stats!.total_calls)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>—</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--green)" }}>{formatCost(cost!.twilio.total_cost_usd)}</span></td>
                      <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>{cost!.grand_total_cost_usd > 0 ? ((cost!.twilio.total_cost_usd / cost!.grand_total_cost_usd) * 100).toFixed(1) + "%" : "—"}</span></td>
                    </tr>
                  )}

                  <tr style={{ borderTop: "2px solid var(--border)" }}>
                    <td colSpan={4} style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: ".1em" }}>Grand Total</td>
                    <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--green)", fontWeight: 600, fontSize: 13 }}>{formatCost(cost!.grand_total_cost_usd)}</span></td>
                    <td style={{ textAlign: "right" }}><span className="mono" style={{ color: "var(--text-3)" }}>100%</span></td>
                  </tr>
                </>
              )}
            </tbody>
          </table>
        </div>

        {/* Token breakdown */}
        {stats && stats.total_tokens > 0 && (
          <div className="card" style={{ marginTop: "1.25rem" }}>
            <div className="card-title">
              <i className="fa-solid fa-brain" /> LLM Token Breakdown
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 0 }}>
              {[
                { label: "Prompt Tokens",     value: formatNumber(stats.total_prompt_tokens),     sub: "input to GPT-4o" },
                { label: "Completion Tokens",  value: formatNumber(stats.total_completion_tokens), sub: "output from GPT-4o" },
                { label: "Total Tokens",       value: formatNumber(stats.total_tokens),            sub: "combined" },
              ].map((item) => (
                <div key={item.label} style={{ padding: "14px 18px", borderRight: "1px solid var(--border-soft)" }}>
                  <div style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--text-3)", textTransform: "uppercase", letterSpacing: ".1em", marginBottom: 6 }}>
                    {item.label}
                  </div>
                  <div style={{ fontFamily: "var(--font-display)", fontSize: 22, fontWeight: 600, color: "var(--text)" }}>
                    {item.value}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--text-3)", marginTop: 3 }}>{item.sub}</div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Provider Combination Breakdown */}
        <div style={{ marginTop: "1.75rem" }}>
          <div style={{ marginBottom: "1rem", display: "flex", alignItems: "center", gap: 8 }}>
            <h2 style={{ fontSize: 14, fontWeight: 600, color: "var(--text)", margin: 0 }}>
              <i className="fa-solid fa-shuffle" style={{ marginRight: 8, color: "var(--text-3)" }} />
              Provider Combinations
            </h2>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)" }}>
              {combos ? `${combos.length} unique config${combos.length !== 1 ? "s" : ""}` : ""}
            </span>
          </div>

          {!combos ? (
            <div className="card" style={{ padding: "24px 18px", textAlign: "center", color: "var(--text-3)" }}>Loading…</div>
          ) : combos.length === 0 ? (
            <div className="card" style={{ padding: "24px 18px", textAlign: "center", color: "var(--text-3)" }}>No combination data yet</div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(420px, 1fr))", gap: "1.25rem" }}>
              {combos.map((c, i) => {
                const ttsLabel = providerLabel(c.tts_provider) + (c.tts_model ? ` · ${c.tts_model}` : "");
                const sttLabel = c.stt_provider === "openai" ? "OpenAI Whisper" : providerLabel(c.stt_provider);
                const avgMins  = Math.ceil(c.avg_duration_secs / 60);
                const rows = [
                  { badge: "violet", service: "LLM",  label: "GPT-4o",    metric: `${c.total_tokens.toLocaleString()} tokens`,       cost: c.llm_cost_usd },
                  { badge: "blue",   service: "TTS",  label: ttsLabel,    metric: `${c.tts_chars.toLocaleString()} chars`,           cost: c.tts_cost_usd },
                  { badge: "amber",  service: "STT",  label: sttLabel,    metric: `${Math.round(c.stt_secs)}s audio`,                cost: c.stt_cost_usd },
                  { badge: "muted",  service: "PSTN", label: "Twilio",    metric: `${avgMins * c.call_count} min billed total`,      cost: c.twilio_cost_usd },
                ];
                return (
                  <div key={i} className="card">
                    {/* Card header */}
                    <div style={{ padding: "12px 16px", borderBottom: "1px solid var(--border-soft)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                        <span className="badge blue" style={{ fontSize: "0.65rem" }}>{providerLabel(c.tts_provider)}</span>
                        <span style={{ color: "var(--text-4)", fontSize: 11 }}>TTS</span>
                        <span style={{ color: "var(--text-4)", fontSize: 11 }}>+</span>
                        <span className="badge amber" style={{ fontSize: "0.65rem" }}>{sttLabel}</span>
                        <span style={{ color: "var(--text-4)", fontSize: 11 }}>STT</span>
                      </div>
                      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)" }}>
                        {c.call_count} call{c.call_count !== 1 ? "s" : ""}
                      </span>
                    </div>

                    {/* Service rows */}
                    {rows.map((row) => (
                      <div key={row.service} style={{ display: "grid", gridTemplateColumns: "48px 1fr 1fr auto", alignItems: "center", gap: "0 12px", padding: "9px 16px", borderBottom: "1px solid var(--border-soft)" }}>
                        <span className={`badge ${row.badge}`} style={{ fontSize: "0.6rem", justifyContent: "center" }}>{row.service}</span>
                        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11.5, color: "var(--text-2)" }}>{row.label}</span>
                        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)", textAlign: "right" }}>{row.metric}</span>
                        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: row.cost > 0 ? "var(--green)" : "var(--text-4)", textAlign: "right", minWidth: 72 }}>{row.cost > 0 ? formatCost(row.cost) : "—"}</span>
                      </div>
                    ))}

                    {/* Footer: call count + totals */}
                    <div style={{ display: "grid", gridTemplateColumns: "1fr auto auto", gap: "0 16px", padding: "10px 16px", alignItems: "center" }}>
                      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)" }}>
                        {c.call_count} call{c.call_count !== 1 ? "s" : ""} · avg {formatDuration(c.avg_duration_secs)}
                      </span>
                      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-3)" }}>
                        avg/call {formatCost(c.avg_cost_per_call)}
                      </span>
                      <span style={{ fontFamily: "var(--font-mono)", fontSize: 13, fontWeight: 600, color: "var(--green)" }}>
                        {formatCost(c.total_cost_usd)}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

      </div>
    </>
  );
}
