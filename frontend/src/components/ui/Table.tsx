"use client";

import React from "react";

interface TableProps extends React.HTMLAttributes<HTMLTableElement> {
  headers?: React.ReactNode[];
}

export const Table: React.FC<TableProps> = ({ headers, children, className = "", ...props }) => {
  return (
    <div className="w-full overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className={`w-full border-collapse text-left text-sm text-slate-700 ${className}`} {...props}>
        {headers && (
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/90">
              {headers.map((h, idx) => (
                <th
                  key={idx}
                  className="px-4 py-3 font-semibold text-slate-500 uppercase text-[11px] tracking-wider"
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  );
};

export const TableRow: React.FC<React.HTMLAttributes<HTMLTableRowElement>> = ({
  children,
  className = "",
  ...props
}) => {
  return (
    <tr className={`hover:bg-slate-50/80 transition-colors duration-100 ${className}`} {...props}>
      {children}
    </tr>
  );
};

export const TableCell: React.FC<React.TdHTMLAttributes<HTMLTableCellElement>> = ({
  children,
  className = "",
  ...props
}) => {
  return (
    <td className={`px-4 py-3 whitespace-nowrap text-[13px] text-slate-700 ${className}`} {...props}>
      {children}
    </td>
  );
};

export const TableHeader: React.FC<React.HTMLAttributes<HTMLTableSectionElement>> = ({
  children,
  className = "",
  ...props
}) => (
  <thead className={`bg-slate-50/90 border-b border-slate-200 ${className}`} {...props}>
    {children}
  </thead>
);

export const TableBody: React.FC<React.HTMLAttributes<HTMLTableSectionElement>> = ({
  children,
  className = "",
  ...props
}) => (
  <tbody className={`divide-y divide-slate-100 ${className}`} {...props}>
    {children}
  </tbody>
);

export const TableHead: React.FC<React.ThHTMLAttributes<HTMLTableCellElement>> = ({
  children,
  className = "",
  ...props
}) => (
  <th
    className={`px-4 py-3 font-semibold text-slate-500 uppercase text-[11px] tracking-wider ${className}`}
    {...props}
  >
    {children}
  </th>
);
