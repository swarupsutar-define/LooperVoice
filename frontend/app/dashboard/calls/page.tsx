"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import {
  formatPhone,
  formatRelativeTime,
  formatUtc,
  formatDuration,
  formatNumber,
  formatCost,
} from "@/lib/formatters";
import StatusBadge from "@/components/StatusBadge";
import type { CallLog, PaginatedResponse } from "@/lib/api";

const PAGE_SIZE = 20;

export default function CallsPage() {
  const { authFetch } = useAuth();
  const router = useRouter();
  const [clubId, setClubId] = useState("");
  const [courseId, setCourseId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<PaginatedResponse<CallLog> | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => { loadCalls(1); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function loadCalls(p = page) {
    setError("");
    setLoading(true);
    const params = new URLSearchParams({ page: String(p), page_size: String(PAGE_SIZE) });
    if (clubId.trim()) params.set("club_id", clubId.trim());
    if (courseId.trim()) params.set("course_id", courseId.trim());
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);

    try {
      const resp = await authFetch(`/admin/calls?${params}`);
      if (!resp) return;
      if (!resp.ok) { setError("Server error loading calls."); return; }
      setData(await resp.json());
    } catch {
      setError("Failed to load calls. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  function search() { setPage(1); loadCalls(1); }

  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const start = data ? (data.page - 1) * PAGE_SIZE + 1 : 0;
  const end = data ? Math.min(data.page * PAGE_SIZE, total) : 0;

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">HISTORY</div>
          <h1>Call Logs</h1>
          <div className="page-header-subtitle">Browse and search historical IVR calls</div>
        </div>
      </div>

      <div className="page-body">
        <div className="filter-bar" style={{ flexWrap: "wrap", gap: 10 }}>
          <div className="filter-group">
            <label>Club ID</label>
            <input
              className="input"
              type="number"
              placeholder="e.g. 42"
              min={1}
              style={{ width: 110 }}
              value={clubId}
              onChange={(e) => setClubId(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && search()}
            />
          </div>
          <div className="filter-group">
            <label>Course ID</label>
            <input
              className="input"
              type="number"
              placeholder="e.g. 7"
              min={1}
              style={{ width: 110 }}
              value={courseId}
              onChange={(e) => setCourseId(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && search()}
            />
          </div>
          <div className="filter-group">
            <label>From (UTC)</label>
            <input
              className="input"
              type="datetime-local"
              style={{ width: 190 }}
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
          </div>
          <div className="filter-group">
            <label>To (UTC)</label>
            <input
              className="input"
              type="datetime-local"
              style={{ width: 190 }}
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
          </div>
          <div className="filter-group" style={{ justifyContent: "flex-end" }}>
            <label>&nbsp;</label>
            <button className="btn primary" onClick={search} disabled={loading}>
              <i className="fa-solid fa-magnifying-glass" />{loading ? " Loading…" : " Search"}
            </button>
          </div>
          {data && (
            <span
              className="result-count"
              style={{ marginLeft: "auto", alignSelf: "flex-end", paddingBottom: 1, whiteSpace: "nowrap" }}
            >
              {total === 0
                ? "No calls found"
                : `Showing ${start}–${end} of ${total} call${total === 1 ? "" : "s"}`}
            </span>
          )}
        </div>

        {error && <p className="error-msg">{error}</p>}

        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Call SID</th>
                <th>Caller</th>
                <th>Called</th>
                <th>Status</th>
                <th>Started</th>
                <th>Duration</th>
                <th>Tokens</th>
                <th>Cost</th>
              </tr>
            </thead>
            <tbody data-testid="calls-tbody">
              {!data ? (
                <tr>
                  <td colSpan={8} className="empty-msg">
                    Loading…
                  </td>
                </tr>
              ) : data.items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="empty-msg">
                    No calls found.
                  </td>
                </tr>
              ) : (
                data.items.map((row) => {
                  const sid = row.call_sid || "";
                  const sidDisplay = sid.length > 14 ? sid.slice(0, 12) + "…" : sid;
                  return (
                    <tr
                      key={row.call_sid}
                      style={{ cursor: "pointer" }}
                      onClick={() =>
                        router.push(`/dashboard/calls/${encodeURIComponent(row.call_sid)}`)
                      }
                    >
                      <td title={sid}>
                        <span className="mono" style={{ color: "var(--text-2)" }}>
                          {sidDisplay}
                        </span>
                      </td>
                      <td>
                        <span className="mono" style={{ fontWeight: 600, color: "var(--blue-2)" }}>
                          {formatPhone(row.caller_number)}
                        </span>
                      </td>
                      <td>
                        <span className="mono" style={{ color: "var(--text-3)" }}>
                          {formatPhone(row.called_number)}
                        </span>
                      </td>
                      <td>
                        <StatusBadge status={row.call_status} />
                      </td>
                      <td
                        title={formatUtc(row.started_at)}
                        style={{ fontSize: 12, color: "var(--text-3)" }}
                      >
                        {formatRelativeTime(row.started_at)}
                      </td>
                      <td>
                        <span style={{ fontFamily: "var(--font-display)" }}>
                          {formatDuration(row.duration_secs)}
                        </span>
                      </td>
                      <td>
                        <span className="mono" style={{ color: "var(--text-2)" }}>
                          {formatNumber(row.total_tokens)}
                        </span>
                      </td>
                      <td>
                        <span className="mono" style={{ color: "var(--green)" }}>
                          {formatCost(row.total_cost_usd ?? row.estimated_cost_usd)}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
          <div className="pagination">
            <button
              className="btn ghost sm"
              data-testid="pagination-prev"
              disabled={!data || data.page <= 1}
              onClick={() => { const p = page - 1; setPage(p); loadCalls(p); }}
            >
              <i className="fa-solid fa-chevron-left" /> Prev
            </button>
            <span className="page-label" data-testid="pagination-label">
              {data ? `Page ${data.page} of ${totalPages}` : "Page 1"}
            </span>
            <button
              className="btn ghost sm"
              data-testid="pagination-next"
              disabled={!data || data.page >= totalPages}
              onClick={() => { const p = page + 1; setPage(p); loadCalls(p); }}
            >
              Next <i className="fa-solid fa-chevron-right" />
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
