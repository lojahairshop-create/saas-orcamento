"use client";

import React from "react";
import { useAuth, AuthProvider } from "@/hooks/useAuth";
import Sidebar from "./Sidebar";
import Header from "./Header";

const LayoutContent: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-[#f4f6f9] flex flex-col items-center justify-center gap-3">
        <div className="h-9 w-9 rounded-full border-2 border-slate-200 border-t-teal-700 animate-spin" />
        <span className="text-xs font-semibold text-slate-500 tracking-wider uppercase">
          Autenticando...
        </span>
      </div>
    );
  }

  if (!isAuthenticated) {
    return null;
  }

  return (
    <div className="min-h-screen bg-[#f4f6f9] text-slate-800 flex">
      <Sidebar />
      <div className="flex-1 pl-60 flex flex-col min-h-screen min-w-0">
        <Header />
        <main className="flex-1 px-6 py-6 overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  );
};

export const AppLayout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  return (
    <AuthProvider>
      <LayoutContent>{children}</LayoutContent>
    </AuthProvider>
  );
};
export default AppLayout;
