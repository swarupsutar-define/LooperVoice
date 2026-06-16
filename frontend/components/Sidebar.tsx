"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";

interface EnvHealth {
  healthy: number;
  total: number;
  degraded: number;
}

function decodeUsername(): string {
  try {
    const token = localStorage.getItem("dashboard_token");
    if (!token) return "Admin";
    const payload = JSON.parse(atob(token.split(".")[1]));
    return payload.sub || "Admin";
  } catch {
    return "Admin";
  }
}

function makeInitials(name: string): string {
  const parts = name.split(/[\s._-]+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return name.slice(0, 2).toUpperCase();
}

function formatDisplayName(username: string): string {
  return username
    .split(/[._-]+/)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export default function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { authFetch, logout } = useAuth();
  const [liveCount, setLiveCount] = useState(0);
  const [envHealth, setEnvHealth] = useState<EnvHealth>({ healthy: 0, total: 0, degraded: 0 });
  const [userName, setUserName] = useState("Admin");

  useEffect(() => {
    setUserName(decodeUsername());
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function fetchLive() {
      try {
        const resp = await authFetch("/admin/live");
        if (!resp || !resp.ok || cancelled) return;
        const data = await resp.json();
        if (!cancelled) setLiveCount(data.count || 0);
      } catch {
        // badge is non-critical
      }
    }
    fetchLive();
    const interval = setInterval(fetchLive, 15000);
    return () => { cancelled = true; clearInterval(interval); };
  }, [authFetch]);

  useEffect(() => {
    let cancelled = false;
    async function fetchEnvHealth() {
      try {
        const resp = await authFetch("/admin/environments");
        if (!resp || !resp.ok || cancelled) return;
        const data = await resp.json();
        if (!cancelled) {
          const envs: { status: string }[] = data.environments || [];
          const total = envs.length;
          const healthy = data.healthy_count || 0;
          const degraded = envs.filter(
            (e) => e.status === "degraded" || e.status === "unreachable"
          ).length;
          setEnvHealth({ healthy, total, degraded });
        }
      } catch {
        // non-critical
      }
    }
    fetchEnvHealth();
    const interval = setInterval(fetchEnvHealth, 30000);
    return () => { cancelled = true; clearInterval(interval); };
  }, [authFetch]);

  function navCls(href: string) {
    return pathname === href || pathname.startsWith(href + "/") ? "nav-item active" : "nav-item";
  }

  const displayName = formatDisplayName(userName);
  const initials = makeInitials(userName);
  const statusLabel =
    envHealth.total === 0 || envHealth.degraded === 0
      ? "All Systems Operational"
      : `${envHealth.degraded} env${envHealth.degraded !== 1 ? "s" : ""} degraded`;

  return (
    <>
      <div className="sidebar-brand">
        <div className="brand-icon">
          <i className="fa-solid fa-headset" style={{ color: "white", fontSize: 14 }} />
        </div>
        <span className="brand-wordmark">
          Looper<span className="accent">Voice</span>
        </span>
      </div>

      <div className="env-badge-pill">
        <span className="dot" />
        <span>PRODUCTION</span>
      </div>

      <nav className="sidebar-nav">
        <Link href="/dashboard" className={navCls("/dashboard")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-gauge" /></span>
          <span className="label">Dashboard</span>
        </Link>
        <Link href="/dashboard/registry" className={navCls("/dashboard/registry")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-list-check" /></span>
          <span className="label">Registry</span>
        </Link>
        <Link href="/dashboard/live" className={navCls("/dashboard/live")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-tower-broadcast" /></span>
          <span className="label">Live Calls</span>
          {liveCount > 0 && (
            <span className="count green live-count-badge">{liveCount}</span>
          )}
        </Link>
        <Link href="/dashboard/calls" className={navCls("/dashboard/calls")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-phone" /></span>
          <span className="label">Call Logs</span>
        </Link>
        <Link href="/dashboard/stats" className={navCls("/dashboard/stats")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-chart-bar" /></span>
          <span className="label">Analytics</span>
        </Link>
        <Link href="/dashboard/environments" className={navCls("/dashboard/environments")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-server" /></span>
          <span className="label">Environments</span>
          {envHealth.degraded > 0 && (
            <span className="count amber">{envHealth.degraded}</span>
          )}
        </Link>
        <Link href="/dashboard/test-call" className={navCls("/dashboard/test-call")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-flask" /></span>
          <span className="label">Test Call</span>
        </Link>
        <Link href="/dashboard/settings" className={navCls("/dashboard/settings")} onClick={onNavigate}>
          <span className="icon"><i className="fa-solid fa-sliders" /></span>
          <span className="label">Settings</span>
        </Link>
      </nav>

      <div className="sidebar-foot">
        <div className="sidebar-user">
          <div className="avatar">{initials}</div>
          <div className="meta">
            <div className="name">{displayName}</div>
            <div className="role">Ops Engineer</div>
          </div>
        </div>
        <div className={`sidebar-status${envHealth.degraded > 0 ? " degraded" : ""}`}>
          <span className="dot" />
          <div className="text">
            {statusLabel}
            {envHealth.total > 0 && (
              <span className="tag">{envHealth.healthy} / {envHealth.total} envs healthy</span>
            )}
          </div>
        </div>
        <button
          className="btn ghost sm btn-full"
          onClick={logout}
          style={{ marginTop: 4 }}
        >
          <i className="fa-solid fa-arrow-right-from-bracket" /> Sign Out
        </button>
      </div>
    </>
  );
}
