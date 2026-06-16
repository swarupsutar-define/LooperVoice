"use client";

import { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const passwordRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const token = localStorage.getItem("dashboard_token");
    if (token) router.replace("/dashboard");
  }, [router]);

  async function handleLogin() {
    setError("");
    if (!username.trim() || !password) {
      setError("Please enter your username and password.");
      return;
    }
    setLoading(true);
    try {
      const resp = await fetch("/admin/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: username.trim(), password }),
      });
      if (resp.status === 401) {
        setError("Invalid username or password.");
        return;
      }
      if (!resp.ok) {
        setError("Login failed — server error. Please try again.");
        return;
      }
      const data = await resp.json();
      localStorage.setItem("dashboard_token", data.access_token);
      document.cookie = `dashboard_token=${data.access_token}; path=/; SameSite=Lax`;
      router.push("/dashboard");
    } catch {
      setError("Login failed — please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <div className="login-logo">
          <div className="login-logo-icon">
            <i className="fa-solid fa-headset" />
          </div>
          <span className="login-logo-text">
            Looper<span style={{ color: "var(--blue-2)" }}>Voice</span>
          </span>
          <span className="login-logo-sub">Ops Dashboard</span>
        </div>

        <div className="field-row">
          <label htmlFor="username">Username</label>
          <input
            className="input"
            type="text"
            id="username"
            autoComplete="username"
            placeholder="admin"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && passwordRef.current?.focus()}
          />
        </div>
        <div className="field-row">
          <label htmlFor="password">Password</label>
          <input
            className="input"
            type="password"
            id="password"
            ref={passwordRef}
            autoComplete="current-password"
            placeholder="••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleLogin()}
          />
        </div>

        {error && <p className="error-msg">{error}</p>}

        <button
          className="btn primary btn-full"
          style={{ marginTop: "0.85rem" }}
          onClick={handleLogin}
          disabled={loading}
        >
          <i className="fa-solid fa-arrow-right-to-bracket" />
          {loading ? " Loading…" : " Sign in"}
        </button>
      </div>
    </div>
  );
}
