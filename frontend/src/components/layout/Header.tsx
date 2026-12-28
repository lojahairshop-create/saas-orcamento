"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronRight, Calendar, Plus } from "lucide-react";

const LABELS: Record<string, string> = {
  dashboard: "Visão Geral",
  orcamentos: "Orçamentos",
  novo: "Novo Orçamento",
  "agente-ia": "Orçamentista IA",
  producao: "Ordens de Produção",
  "arranjo-chapas": "Arranjo de Chapas",
  estoque: "Estoque",
  configuracoes: "Configurações",
};

export const Header: React.FC = () => {
  const pathname = usePathname();
  const getBreadcrumbs = () => {
    const parts = pathname.split("/").filter(Boolean);
    const breadcrumbs: { label: string; href: string }[] = [];
    let currentPath = "";
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      currentPath += `/${part}`;
      let label = LABELS[part] || part;
      if (/^[0-9a-fA-F-]{36}$/.test(part)) label = "Detalhes";
      breadcrumbs.push({ label, href: currentPath });
    }
    return breadcrumbs;
  };

  const breadcrumbs = getBreadcrumbs();
  const currentDate = new Date().toLocaleDateString("pt-BR", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
  const isNovoPage = pathname === "/orcamentos/novo" || pathname === "/agente-ia";

  return (
    <header className="h-14 border-b border-slate-200 flex items-center justify-between px-6 bg-white/95 backdrop-blur-sm sticky top-0 z-20">
      <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
        <span className="text-slate-400">MetalCut Pro</span>
        {breadcrumbs.map((bc, idx) => (
          <React.Fragment key={bc.href}>
            <ChevronRight className="h-3.5 w-3.5 text-slate-300" />
            {idx === breadcrumbs.length - 1 ? (
              <span className="text-slate-900 font-semibold">{bc.label}</span>
            ) : (
              <Link href={bc.href} className="text-slate-500 hover:text-slate-800 transition-colors">
                {bc.label}
              </Link>
            )}
          </React.Fragment>
        ))}
      </div>

      <div className="flex items-center gap-3">
        <div className="hidden sm:flex items-center gap-1.5 text-slate-500 text-xs font-medium bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5">
          <Calendar className="h-3.5 w-3.5 text-teal-700" />
          <span className="capitalize">{currentDate}</span>
        </div>

        {!isNovoPage && (
          <Link
            href="/orcamentos/novo"
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white px-3 py-1.5 text-xs font-semibold transition-colors shadow-2xs"
          >
            <Plus className="h-3.5 w-3.5" />
            Novo Orçamento
          </Link>
        )}
      </div>
    </header>
  );
};
export default Header;
