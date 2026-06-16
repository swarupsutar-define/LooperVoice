"use client";

import { createContext, useContext, useCallback, ReactNode } from "react";
import { useRouter } from "next/navigation";

interface AuthContextType {
  getToken: () => string | null;
  authFetch: (url: string, options?: RequestInit) => Promise<Response | null>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();

  const getToken = useCallback((): string | null => {
    if (typeof window === "undefined") return null;
    return localStorage.getItem("dashboard_token");
  }, []);

  const authFetch = useCallback(
    async (url: string, options?: RequestInit): Promise<Response | null> => {
      const token = getToken();
      if (!token) {
        router.push("/login");
        return null;
      }
      const headers = {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
        ...((options?.headers as Record<string, string>) || {}),
      };
      const resp = await fetch(url, { ...options, headers });
      if (resp.status === 401) {
        localStorage.removeItem("dashboard_token");
        document.cookie = "dashboard_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT";
        router.push("/login");
        return null;
      }
      return resp;
    },
    [getToken, router]
  );

  const logout = useCallback(() => {
    localStorage.removeItem("dashboard_token");
    document.cookie = "dashboard_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT";
    router.push("/login");
  }, [router]);

  return (
    <AuthContext.Provider value={{ getToken, authFetch, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextType {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
