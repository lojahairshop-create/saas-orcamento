"use client";

import React from "react";
import { Card } from "@/components/ui/Card";
import { LucideIcon } from "lucide-react";

interface KPICardProps {
  label: string;
  value: string | number;
  icon: LucideIcon;
  color?: "blue" | "emerald" | "amber" | "red";
  trend?: string;
  trendDirection?: "up" | "down";
}

export const KPICard: React.FC<KPICardProps> = ({
  label,
  value,
  icon: Icon,
  color = "blue",
  trend,
  trendDirection = "up",
}) => {
  const accentColors = {
    blue: "border-t-2 border-t-slate-900",
    emerald: "border-t-2 border-t-teal-600",
    amber: "border-t-2 border-t-amber-500",
    red: "border-t-2 border-t-red-500",
  };

  const iconColors = {
    blue: "text-slate-700 bg-slate-100 border-slate-200",
    emerald: "text-teal-700 bg-teal-50 border-teal-200",
    amber: "text-amber-700 bg-amber-50 border-amber-200",
    red: "text-red-600 bg-red-50 border-red-200",
  };

  return (
    <Card className={`${accentColors[color]} p-5`} hoverEffect>
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1 min-w-0">
          <span className="text-[11px] font-semibold text-slate-500 tracking-wider uppercase">
            {label}
          </span>
          <span className="text-2xl font-bold text-slate-900 tracking-tight tabular-nums mt-0.5 truncate">
            {value}
          </span>
          {trend && (
            <span
              className={`text-[11px] font-medium mt-1 ${
                trendDirection === "up" ? "text-slate-500" : "text-red-600"
              }`}
            >
              {trend}
            </span>
          )}
        </div>

        <div className={`h-9 w-9 rounded-lg border flex items-center justify-center shrink-0 ${iconColors[color]}`}>
          <Icon className="h-4.5 w-4.5" />
        </div>
      </div>
    </Card>
  );
};
export default KPICard;
