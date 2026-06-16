"use client";

import { AuthProvider } from "@/lib/auth";
import { ToastProvider } from "@/components/ToastStack";
import AppShell from "@/components/AppShell";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <ToastProvider>
        <AppShell>{children}</AppShell>
      </ToastProvider>
    </AuthProvider>
  );
}
