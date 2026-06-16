"use client";

import { useEffect, useState, ReactNode } from "react";
import Sidebar from "./Sidebar";

export default function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  useEffect(() => {
    const savedCollapsed = localStorage.getItem("sidebar_collapsed") === "1";
    const savedTheme = (localStorage.getItem("lv_theme") as "dark" | "light") || "dark";
    setCollapsed(savedCollapsed);
    setTheme(savedTheme);
    document.documentElement.setAttribute("data-theme", savedTheme);
  }, []);

  function toggleCollapse() {
    const next = !collapsed;
    setCollapsed(next);
    localStorage.setItem("sidebar_collapsed", next ? "1" : "0");
  }

  function applyTheme(t: "dark" | "light") {
    setTheme(t);
    localStorage.setItem("lv_theme", t);
    document.documentElement.setAttribute("data-theme", t);
  }

  return (
    <>
      <div
        className={`sidebar-overlay${mobileOpen ? " active" : ""}`}
        onClick={() => setMobileOpen(false)}
      />

      <div className={`app-shell${collapsed ? " collapsed" : ""}`} id="app-shell">
        <aside className={`sidebar${mobileOpen ? " mobile-open" : ""}`}>
          <button
            className="sidebar-collapse-btn"
            onClick={toggleCollapse}
            title="Toggle sidebar"
          >
            {collapsed ? (
              <i className="fa-solid fa-chevron-right icon-expand" />
            ) : (
              <i className="fa-solid fa-chevron-left icon-collapse" />
            )}
          </button>

          <Sidebar onNavigate={() => setMobileOpen(false)} />

          <div style={{ padding: "0 12px 8px", borderTop: "1px solid var(--border)", paddingTop: 8 }}>
            <div className="theme-switch-row">
              <span className="lbl">Theme</span>
              <div className="theme-switch" id="theme-switch">
                <div
                  className={`ts-opt${theme === "dark" ? " active" : ""}`}
                  data-theme="dark"
                  title="Dark"
                  onClick={() => applyTheme("dark")}
                >
                  <i className="fa-solid fa-moon" />
                </div>
                <div
                  className={`ts-opt${theme === "light" ? " active" : ""}`}
                  data-theme="light"
                  title="Light"
                  onClick={() => applyTheme("light")}
                >
                  <i className="fa-solid fa-sun" />
                </div>
              </div>
            </div>
          </div>
        </aside>

        <main className="main">
          <div className="mobile-topbar">
            <button
              className="mobile-menu-btn"
              onClick={() => setMobileOpen(true)}
              title="Open menu"
            >
              <i className="fa-solid fa-bars" />
            </button>
            <div className="mobile-brand">
              Looper<span style={{ color: "var(--blue-2)" }}>Voice</span>
            </div>
          </div>

          {children}
        </main>
      </div>
    </>
  );
}
