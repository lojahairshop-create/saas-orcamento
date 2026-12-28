"use client";

import React from "react";

interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  hoverEffect?: boolean;
  header?: React.ReactNode;
  footer?: React.ReactNode;
}

export const Card: React.FC<CardProps> = ({
  children,
  hoverEffect = false,
  header,
  footer,
  className = "",
  ...props
}) => {
  return (
    <div
      className={`bg-white border border-slate-200 rounded-xl shadow-2xs p-5 transition-colors duration-150 ${
        hoverEffect ? "hover:border-slate-300" : ""
      } ${className}`}
      {...props}
    >
      {header && (
        <div className="border-b border-slate-100 pb-3.5 mb-4 font-semibold text-sm text-slate-900 flex items-center justify-between">
          {header}
        </div>
      )}
      <div className="text-slate-600">{children}</div>
      {footer && (
        <div className="border-t border-slate-100 pt-3.5 mt-4 text-sm text-slate-500">
          {footer}
        </div>
      )}
    </div>
  );
};
