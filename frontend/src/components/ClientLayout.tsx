"use client";
import { useEffect, useState } from "react";
import AuthProvider from "./AuthProvider";
import Sidebar from "./Sidebar";
import { ErrorBoundary } from "./ErrorBoundary";
import { ToastProvider } from "./Toast";

export default function ClientLayout({ children }: { children: React.ReactNode }) {
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  useEffect(() => {
    if (!mobileSidebarOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [mobileSidebarOpen]);

  return (
    <AuthProvider>
      <ToastProvider>
        <ErrorBoundary>
          <div className="relative flex h-dvh overflow-hidden">
            <Sidebar
              mobileOpen={mobileSidebarOpen}
              onToggleMobile={() => setMobileSidebarOpen((v) => !v)}
              onCloseMobile={() => setMobileSidebarOpen(false)}
            />
            <main className="flex-1 min-w-0 min-h-0 overflow-y-auto">{children}</main>
          </div>
        </ErrorBoundary>
      </ToastProvider>
    </AuthProvider>
  );
}
