"use client";

import React, { useId } from "react";

interface BrandLogoProps {
  size?: "sm" | "md" | "lg";
  theme?: "dark" | "light";
  showWordmark?: boolean;
}

export const BrandLogo: React.FC<BrandLogoProps> = ({
  size = "md",
  theme = "dark",
  showWordmark = true,
}) => {
  const uid = useId().replace(/:/g, "");
  const plateId = `mc-plate-${uid}`;
  const beamId = `mc-beam-${uid}`;

  const iconDims =
    size === "sm" ? "h-7 w-7" : size === "lg" ? "h-11 w-11" : "h-9 w-9";
  const textSize =
    size === "sm"
      ? "text-[15px]"
      : size === "lg"
      ? "text-2xl"
      : "text-xl";
  const badgeSize =
    size === "sm"
      ? "text-[9px] px-1.5 py-0.5"
      : "text-[10px] px-1.5 py-0.5";

  const titleColor = theme === "dark" ? "text-white" : "text-slate-900";
  const badgeStyle =
    theme === "dark"
      ? "bg-teal-500/15 border-teal-400/30 text-teal-300"
      : "bg-teal-50 border-teal-200 text-teal-700";

  return (
    <div className="inline-flex items-center gap-2.5 select-none">
      <svg
        viewBox="0 0 40 40"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className={`${iconDims} shrink-0`}
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={plateId} x1="4" y1="4" x2="36" y2="36" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#14B8A6" />
            <stop offset="100%" stopColor="#0F766E" />
          </linearGradient>
          <linearGradient id={beamId} x1="8" y1="31" x2="32" y2="9" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#99F6E4" stopOpacity="0.25" />
            <stop offset="60%" stopColor="#5EEAD4" />
            <stop offset="100%" stopColor="#FFFFFF" />
          </linearGradient>
        </defs>

        {/* Chapa chanfrada industrial */}
        <path
          d="M9 3H31L37 9V31L31 37H9L3 31V9L9 3Z"
          fill={`url(#${plateId})`}
        />
        <path
          d="M9.4 4H30.6L36 9.4V30.6L30.6 36H9.4L4 30.6V9.4L9.4 4Z"
          stroke="#FFFFFF"
          strokeOpacity="0.18"
          strokeWidth="1"
        />

        {/* Monograma geométrico M cortado a laser */}
        <path
          d="M11 28.5V12.5H14.6L20 20.4L25.4 12.5H29V28.5H25.5V18.3L20 26L14.5 18.3V28.5H11Z"
          fill="#FFFFFF"
        />

        {/* Feixe de corte laser diagonal */}
        <path
          d="M9 31L31 9"
          stroke={`url(#${beamId})`}
          strokeWidth="1.6"
          strokeLinecap="round"
        />

        {/* Ponto focal do laser */}
        <circle cx="31" cy="9" r="2.2" fill="#FFFFFF" />
        <circle cx="31" cy="9" r="4" fill="#99F6E4" fillOpacity="0.35" />
      </svg>

      {showWordmark && (
        <div className="flex items-baseline gap-1.5 min-w-0">
          <span className={`${textSize} font-bold tracking-tight truncate ${titleColor}`}>
            MetalCut
          </span>
          <span
            className={`rounded border font-bold uppercase tracking-widest ${badgeSize} ${badgeStyle}`}
          >
            PRO
          </span>
        </div>
      )}
    </div>
  );
};

export default BrandLogo;
