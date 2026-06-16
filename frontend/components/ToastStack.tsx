"use client";

import { createContext, useContext, useState, useCallback, ReactNode } from "react";

type ToastType = "success" | "error" | "warning" | "info";

interface Toast {
  id: number;
  message: string;
  subtitle?: string;
  type?: ToastType;
  persist?: boolean;   // if true, won't auto-dismiss
  loading?: boolean;   // if true, shows spinner icon
}

interface ToastOptions {
  subtitle?: string;
  persist?: boolean;
  loading?: boolean;
}

interface ToastContextType {
  showToast: (message: string, type?: ToastType, opts?: ToastOptions) => number;
  updateToast: (id: number, updates: Partial<Omit<Toast, "id">>) => void;
  dismissToast: (id: number) => void;
}

const ToastContext = createContext<ToastContextType | null>(null);

let _counter = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismissToast = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback((message: string, type?: ToastType, opts?: ToastOptions): number => {
    const id = ++_counter;
    const toast: Toast = { id, message, type, ...opts };
    setToasts((prev) => [...prev, toast]);
    if (!opts?.persist) {
      setTimeout(() => dismissToast(id), 3500);
    }
    return id;
  }, [dismissToast]);

  const updateToast = useCallback((id: number, updates: Partial<Omit<Toast, "id">>) => {
    setToasts((prev) =>
      prev.map((t) => (t.id === id ? { ...t, ...updates } : t))
    );
    // If updating away from persist, start the auto-dismiss timer
    if (updates.persist === false || (updates.type && updates.type !== "info")) {
      setTimeout(() => dismissToast(id), 3500);
    }
  }, [dismissToast]);

  const iconMap: Record<string, string> = {
    success: "circle-check",
    error:   "circle-xmark",
    warning: "triangle-exclamation",
    info:    "circle-info",
  };

  return (
    <ToastContext.Provider value={{ showToast, updateToast, dismissToast }}>
      {children}
      <div className="toast-stack">
        {toasts.map((t) => (
          <div key={t.id} className={`toast${t.type ? ` ${t.type}` : ""}`}>
            <i className={`fa-solid fa-${t.loading ? "spinner fa-spin" : iconMap[t.type || "info"]} ic`} />
            <div className="body">
              <div className="title">{t.message}</div>
              {t.subtitle && <div className="msg">{t.subtitle}</div>}
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextType {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within ToastProvider");
  return ctx;
}
