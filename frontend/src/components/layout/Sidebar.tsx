"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/hooks/useAuth";
import {
  LayoutDashboard,
  FilePlus2,
  ClipboardList,
  Layers,
  Settings,
  LogOut,
  Database,
  Factory,
} from "lucide-react";

type NavItem = {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  matchPaths?: string[];
};

export const Sidebar: React.FC = () => {
  const pathname = usePathname();
  const { user, logout } = useAuth();

  const sections: { title: string; items: NavItem[] }[] = [
    {
      title: "Comercial",
      items: [
        { label: "Visão Geral", href: "/dashboard", icon: LayoutDashboard },
        {
          label: "Novo Orçamento",
          href: "/orcamentos/novo",
          icon: FilePlus2,
          matchPaths: ["/orcamentos/novo", "/agente-ia"],
        },
        { label: "Orçamentos", href: "/orcamentos", icon: ClipboardList },
      ],
    },
    {
      title: "Fábrica & Engenharia",
      items: [
        ...(process.env.NEXT_PUBLIC_ORDENS_PRODUCAO_HABILITADAS === "true"
          ? [{ label: "Ordens de Produção", href: "/producao", icon: Factory }]
          : []),
        { label: "Arranjo de Chapas", href: "/arranjo-chapas", icon: Layers },
        { label: "Estoque", href: "/estoque", icon: Database },
      ],
    },
    {
      title: "Administração",
      items: [{ label: "Configurações", href: "/configuracoes", icon: Settings }],
    },
  ];

  const isRouteActive = (item: NavItem) => {
    if (item.matchPaths) {
      return item.matchPaths.some((p) => pathname === p || pathname.startsWith(p + "/"));
    }
    if (item.href === "/orcamentos") {
      return pathname === "/orcamentos" || (pathname.startsWith("/orcamentos/") && !pathname.startsWith("/orcamentos/novo"));
    }
    return pathname === item.href || pathname.startsWith(item.href + "/");
  };

  const initials = (user?.nome || user?.email || "MC")
    .split(/[\s@._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase() || "")
    .join("");

  return (
    <aside className="w-60 bg-[#0B1120] text-slate-300 border-r border-slate-800/80 flex flex-col h-screen fixed left-0 top-0 z-30 select-none">
      {/* Brand Header */}
      <div className="h-14 flex items-center gap-2.5 px-5 border-b border-slate-800/80">
        <div className="h-7 w-7 rounded-md bg-teal-600 flex items-center justify-center text-white font-black text-xs tracking-tighter shrink-0">
          MC
        </div>
        <div className="flex items-baseline gap-1.5 min-w-0">
          <span className="text-[15px] font-bold text-white tracking-tight truncate">
            MetalCut
          </span>
          <span className="rounded bg-teal-500/15 border border-teal-500/30 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-widest text-teal-300">
            PRO
          </span>
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-3 py-4 space-y-5 overflow-y-auto">
        {sections.map((section) => (
          <div key={section.title} className="space-y-1">
            <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
              {section.title}
            </div>
            {section.items.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(item);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors ${
                    active
                      ? "bg-teal-500/15 text-teal-300 border-l-2 border-teal-400 rounded-l-none pl-2.5 font-semibold"
                      : "text-slate-400 hover:text-slate-100 hover:bg-white/[0.04]"
                  }`}
                >
                  <Icon className={`h-4 w-4 shrink-0 ${active ? "text-teal-400" : "text-slate-500"}`} />
                  <span className="truncate">{item.label}</span>
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      {/* User Footer */}
      {user && (
        <div className="p-3 border-t border-slate-800/80 bg-slate-950/40 space-y-2">
          <div className="flex items-center gap-2.5 px-2 py-1">
            <div className="h-8 w-8 rounded-md bg-slate-800 border border-slate-700 flex items-center justify-center text-xs font-bold text-teal-300 shrink-0">
              {initials || "MC"}
            </div>
            <div className="flex flex-col min-w-0">
              <span className="text-xs font-semibold text-slate-100 truncate">
                {user.nome || "Operador"}
              </span>
              <span className="text-[11px] text-slate-400 truncate">{user.email}</span>
            </div>
          </div>
          <button
            onClick={logout}
            className="w-full flex items-center justify-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-red-300 hover:bg-red-500/10 border border-slate-800 hover:border-red-500/30 transition-colors cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sair
          </button>
        </div>
      )}
    </aside>
  );
};
export default Sidebar;
