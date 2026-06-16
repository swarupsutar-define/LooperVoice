"use client";

import { useState, useEffect, useRef } from "react";
import { useAuth } from "@/lib/auth";
import { useToast } from "@/components/ToastStack";
import { timeAgo, envBadgeClass } from "@/lib/formatters";
import type { RegistryEntry, PaginatedResponse } from "@/lib/api";

const PAGE_SIZE = 20;

export default function RegistryPage() {
  const { authFetch } = useAuth();
  const { showToast } = useToast();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<PaginatedResponse<RegistryEntry> | null>(null);
  const [error, setError] = useState("");
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  async function loadRegistry(p = page, q = search, sf = statusFilter) {
    setError("");
    const params = new URLSearchParams({ page: String(p), page_size: String(PAGE_SIZE) });
    if (q.trim()) params.set("q", q.trim());
    if (sf && sf !== "all") params.set("status_filter", sf);

    try {
      const resp = await authFetch(`/admin/registry?${params}`);
      if (!resp) return;
      if (!resp.ok) { setError("Server error loading registry."); return; }
      setData(await resp.json());
    } catch {
      setError("Failed to load registry.");
    }
  }

  useEffect(() => { loadRegistry(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function handleSearchChange(val: string) {
    setSearch(val);
    if (searchTimer.current) clearTimeout(searchTimer.current);
    searchTimer.current = setTimeout(() => {
      setPage(1);
      loadRegistry(1, val, statusFilter);
    }, 350);
  }

  function handleStatusChange(val: string) {
    setStatusFilter(val);
    setPage(1);
    loadRegistry(1, search, val);
  }

  async function deleteEntry(id: number, phoneDisplay: string) {
    if (!confirm(`Delete registry entry for ${phoneDisplay}?`)) return;
    try {
      const resp = await authFetch(`/admin/registry/${id}`, { method: "DELETE" });
      if (!resp) return;
      if (resp.status !== 204 && !resp.ok) {
        showToast("Delete failed.", "error");
        return;
      }
      showToast("Entry deleted.", "success");
      loadRegistry();
    } catch {
      showToast("Delete failed.", "error");
    }
  }

  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const start = data ? (data.page - 1) * PAGE_SIZE + 1 : 0;
  const end = data ? Math.min(data.page * PAGE_SIZE, total) : 0;

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">CONFIGURATION</div>
          <h1>Registry</h1>
          <div className="page-header-subtitle">
            Phone number to ClubCaddie environment mappings
          </div>
        </div>
        <div className="page-header-right" />
      </div>

      <div className="page-body">
        {error && <p className="error-msg">{error}</p>}

        <div className="filter-bar">
          <div className="search-input grow">
            <span className="ic">
              <i className="fa-solid fa-magnifying-glass" />
            </span>
            <input
              className="input"
              type="text"
              placeholder="Search phone, club or environment…"
              value={search}
              onChange={(e) => handleSearchChange(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") { setPage(1); loadRegistry(1); }
              }}
            />
          </div>
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => handleStatusChange(e.target.value)}
          >
            <option value="all">All Status</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
          {data && (
            <span className="result-count" style={{ marginLeft: "auto", whiteSpace: "nowrap" }}>
              {total === 0
                ? "No mappings"
                : `Showing ${start}–${end} of ${total} mapping${total === 1 ? "" : "s"}`}
            </span>
          )}
        </div>

        <div className="table-wrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Phone Number</th>
                <th>Friendly Number</th>
                <th>Club Name</th>
                <th>Env</th>
                <th>DC Base URL</th>
                <th>Club ID</th>
                <th>Course ID</th>
                <th>Twilio SID</th>
                <th>Registered</th>
                <th>Status</th>
                <th style={{ textAlign: "right" }}>Actions</th>
              </tr>
            </thead>
            <tbody id="reg-tbody">
              {!data ? (
                <tr>
                  <td colSpan={11} className="empty-msg">
                    Loading…
                  </td>
                </tr>
              ) : data.items.length === 0 ? (
                <tr>
                  <td colSpan={11} className="empty-msg">
                    No registry entries found.
                  </td>
                </tr>
              ) : (
                data.items.map((row) => {
                  const statusCls = row.status === "active" ? "green" : "red";
                  const envCls = envBadgeClass(row.env_name);
                  const dcUrl = row.dc_base_url || "—";
                  const dcDisplay = dcUrl.length > 28 ? dcUrl.slice(0, 26) + "…" : dcUrl;
                  const sid = row.twilio_sid || "—";
                  const sidDisplay = sid.length > 18 ? sid.slice(0, 16) + "…" : sid;
                  const regTime = timeAgo(row.registered_at);
                  const regFull = row.registered_at
                    ? new Date(row.registered_at).toLocaleString()
                    : "";
                  return (
                    <tr key={row.id}>
                      <td>
                        <span className="mono" style={{ fontWeight: 600, color: "var(--blue-2)" }}>
                          {row.phone_number}
                        </span>
                      </td>
                      <td>
                        <span className="mono" style={{ color: "var(--cyan)" }}>
                          {row.friendly_number || "—"}
                        </span>
                      </td>
                      <td style={{ fontWeight: 500 }}>{row.club_name}</td>
                      <td>
                        {row.env_name ? (
                          <span className={`badge ${envCls}`}>
                            <span className="bdot" />
                            {row.env_name}
                          </span>
                        ) : (
                          <span style={{ color: "var(--text-4)" }}>—</span>
                        )}
                      </td>
                      <td className="muted mono" title={row.dc_base_url || ""}>
                        {dcDisplay}
                      </td>
                      <td className="mono">{row.club_id ?? <span style={{ color: "var(--text-4)" }}>—</span>}</td>
                      <td className="mono">{row.course_id ?? <span style={{ color: "var(--text-4)" }}>—</span>}</td>
                      <td className="muted mono" title={sid}>
                        {sidDisplay}
                      </td>
                      <td className="muted" title={regFull} style={{ fontSize: 12 }}>
                        {regTime}
                      </td>
                      <td>
                        <span className={`badge ${statusCls}`}>
                          <span className="bdot" />
                          {row.status}
                        </span>
                      </td>
                      <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                        <button
                          className="icon-btn danger"
                          title="Delete"
                          onClick={() => deleteEntry(row.id, row.phone_number)}
                        >
                          <i className="fa-solid fa-trash" />
                        </button>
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
              disabled={!data || data.page <= 1}
              onClick={() => {
                const p = page - 1;
                setPage(p);
                loadRegistry(p);
              }}
            >
              <i className="fa-solid fa-chevron-left" /> Prev
            </button>
            <span className="page-label">
              {data ? `Page ${data.page} of ${totalPages}` : "Page 1"}
            </span>
            <button
              className="btn ghost sm"
              disabled={!data || data.page >= totalPages}
              onClick={() => {
                const p = page + 1;
                setPage(p);
                loadRegistry(p);
              }}
            >
              Next <i className="fa-solid fa-chevron-right" />
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
