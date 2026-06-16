"use client";

interface StatusBadgeProps {
  status: string | null | undefined;
}

export default function StatusBadge({ status }: StatusBadgeProps) {
  const s = (status || "").toLowerCase().replace("-", "_");
  let cls = "badge";
  if (s === "completed" || s === "active" || s === "healthy") cls += " green";
  else if (s === "failed" || s === "busy" || s === "inactive" || s === "no_answer" || s === "action") cls += " red";
  else if (s === "degraded") cls += " amber";
  else if (s === "initiated" || s === "in_progress") cls += " blue";

  return <span className={cls}>{status || "—"}</span>;
}
