import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-sans",
});

export const metadata: Metadata = {
  title: "MetalCut Pro | Orçamentista Industrial",
  description: "Plataforma industrial de orçamentos metalúrgicos, corte laser, dobra e caldeiraria",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR">
      <body
        className={`${inter.variable} antialiased bg-[#f4f6f9] min-h-screen text-slate-800`}
      >
        {children}
      </body>
    </html>
  );
}
