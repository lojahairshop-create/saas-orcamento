"use client";

import React from "react";

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  status?: string;
  variant?: "default" | "success" | "warning" | "danger" | "info";
}

export const Badge: React.FC<BadgeProps> = ({ status, variant, children, className = "", ...props }) => {
  if (status) {
    const normStatus = status.toLowerCase();

    const config: Record<string, { bg: string; text: string; dot: string; label: string }> = {
      rascunho: {
        bg: "bg-slate-100 border-slate-200",
        text: "text-slate-600",
        dot: "bg-slate-400",
        label: "Rascunho",
      },
      pendente: {
        bg: "bg-amber-50 border-amber-200",
        text: "text-amber-800",
        dot: "bg-amber-500",
        label: "Pendente",
      },
      aprovado: {
        bg: "bg-emerald-50 border-emerald-200",
        text: "text-emerald-800",
        dot: "bg-emerald-600",
        label: "Aprovado",
      },
      reprovado: {
        bg: "bg-red-50 border-red-200",
        text: "text-red-700",
        dot: "bg-red-500",
        label: "Reprovado",
      },
      cancelado: {
        bg: "bg-slate-100 border-slate-300",
        text: "text-slate-500",
        dot: "bg-slate-400",
        label: "Cancelado",
      },
    };

    const item = config[normStatus] || {
      bg: "bg-teal-50 border-teal-200",
      text: "text-teal-800",
      dot: "bg-teal-600",
      label: status,
    };

    return (
      <span
        className={`inline-flex items-center px-2.5 py-0.5 rounded-md text-[11px] font-semibold border ${item.bg} ${item.text} ${className}`}
        {...props}
      >
        <span className={`w-1.5 h-1.5 rounded-full ${item.dot} mr-1.5`} />
        {item.label}
      </span>
    );
  }

  const variants = {
    default: "bg-slate-100 text-slate-700 border-slate-200",
    success: "bg-emerald-50 text-emerald-800 border-emerald-200",
    warning: "bg-amber-50 text-amber-800 border-amber-200",
    danger: "bg-red-50 text-red-700 border-red-200",
    info: "bg-slate-100 text-slate-800 border-slate-300",
  };

  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-md text-[11px] font-semibold border ${variants[variant || "default"]} ${className}`}
      {...props}
    >
      {children}
    </span>
  );
};
export default Badge;
