export function formatUtc(val: string | null | undefined): string {
  if (!val) return "—";
  return String(val).replace("T", " ").replace("Z", "").split(".")[0] + " UTC";
}

export function formatDuration(secs: number | null | undefined): string {
  if (secs == null) return "—";
  const n = Math.round(Number(secs));
  if (n >= 3600) {
    const h = Math.floor(n / 3600);
    const m = Math.floor((n % 3600) / 60);
    const s = n % 60;
    return `${h}h ${String(m).padStart(2, "0")}m ${String(s).padStart(2, "0")}s`;
  }
  if (n >= 60) {
    const m = Math.floor(n / 60);
    const s = n % 60;
    return `${m}m ${String(s).padStart(2, "0")}s`;
  }
  return `${n}s`;
}

export function formatDurationLive(secs: number | null | undefined): string {
  if (secs == null) return "0:00";
  const n = Math.floor(Number(secs));
  if (n >= 3600) {
    const h = Math.floor(n / 3600);
    const m = Math.floor((n % 3600) / 60);
    const s = n % 60;
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  const m = Math.floor(n / 60);
  const s = n % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function formatCost(usd: number | null | undefined): string {
  return "$" + Number(usd).toFixed(6);
}

export function formatNumber(n: number | null | undefined): string {
  return Number(n).toLocaleString();
}

export function formatPhone(s: string | null | undefined): string {
  if (!s) return "—";
  const m = s.match(/^\+1(\d{3})(\d{3})(\d{4})$/);
  if (m) return `(${m[1]}) ${m[2]}-${m[3]}`;
  return s;
}

export function formatRelativeTime(val: string | null | undefined): string {
  if (!val) return "—";
  const d = new Date(String(val).endsWith("Z") ? val : val + "Z");
  if (isNaN(d.getTime())) return String(val).split("T")[0];
  const diffSecs = Math.floor((Date.now() - d.getTime()) / 1000);
  if (diffSecs < 60) return `${diffSecs}s ago`;
  if (diffSecs < 3600) return `${Math.floor(diffSecs / 60)}m ago`;
  if (diffSecs < 86400) return `${Math.floor(diffSecs / 3600)}h ago`;
  return `${Math.floor(diffSecs / 86400)}d ago`;
}

export function timeAgo(dateStr: string | null | undefined): string {
  if (!dateStr) return "—";
  const diff = Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000);
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} days ago`;
  if (diff < 86400 * 30) return `${Math.floor(diff / 86400 / 7)} weeks ago`;
  return `${Math.floor(diff / 86400 / 30)} months ago`;
}

export function escHtml(s: string | null | undefined): string {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const ENV_PALETTE = ["green", "blue", "amber", "violet", "cyan", "red"];
export function envBadgeClass(name: string | null | undefined): string {
  if (!name) return "muted";
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) | 0;
  return ENV_PALETTE[Math.abs(h) % ENV_PALETTE.length];
}
