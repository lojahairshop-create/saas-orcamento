"use client";

import React, { useState } from "react";
import { useAuth, AuthProvider } from "@/hooks/useAuth";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { Mail, Lock, AlertTriangle, ShieldCheck } from "lucide-react";

function LoginContent() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const { login } = useAuth();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) {
      setError("Preencha seu e-mail e senha.");
      return;
    }

    setError(null);
    setLoading(true);
    try {
      await login(email, password);
    } catch (err: any) {
      setError(err.message || "Falha ao autenticar. Verifique seu e-mail e senha.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f4f6f9] grid lg:grid-cols-12">
      {/* Painel Esquerdo Minimalista */}
      <div
        className="hidden lg:flex lg:col-span-5 relative overflow-hidden bg-[#0B1120] text-slate-200 p-12 flex-col justify-between border-r border-slate-800"
        style={{
          backgroundImage:
            "radial-gradient(circle at 15% 15%, rgba(20, 184, 166, 0.08), transparent 42%), linear-gradient(rgba(148, 163, 184, 0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(148, 163, 184, 0.04) 1px, transparent 1px)",
          backgroundSize: "100% 100%, 36px 36px, 36px 36px",
        }}
      >
        <BrandLogo size="md" theme="dark" />

        <div className="space-y-6 max-w-sm">
          <div className="space-y-3">
            <h1 className="text-3xl font-semibold text-white leading-tight tracking-tight">
              Orçamentos e produção,
              <br />
              sem retrabalho.
            </h1>
            <p className="text-sm text-slate-400 leading-relaxed">
              Do desenho técnico à ordem de produção em um único fluxo.
            </p>
          </div>

          <div className="border-t border-slate-800/90 pt-5 flex flex-col gap-2.5 text-xs text-slate-400">
            <div className="flex items-center gap-2.5">
              <span className="h-1.5 w-1.5 rounded-full bg-teal-400" />
              <span>Orçamentista IA e modo manual</span>
            </div>
            <div className="flex items-center gap-2.5">
              <span className="h-1.5 w-1.5 rounded-full bg-teal-400" />
              <span>Arranjo de chapas e estoque</span>
            </div>
            <div className="flex items-center gap-2.5">
              <span className="h-1.5 w-1.5 rounded-full bg-teal-400" />
              <span>Ordens de produção integradas</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-500">
          <ShieldCheck className="h-4 w-4 text-teal-500" />
          <span>Acesso restrito</span>
        </div>
      </div>

      {/* Painel Direito — Formulário de Acesso */}
      <div className="lg:col-span-7 flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm space-y-6">
          <div className="lg:hidden">
            <BrandLogo size="md" theme="light" />
          </div>

          <div className="space-y-1">
            <h2 className="text-2xl font-bold text-slate-900 tracking-tight">Acesso ao Sistema</h2>
            <p className="text-xs text-slate-500">Entre com suas credenciais para continuar</p>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-xs">
            <form onSubmit={handleSubmit} className="space-y-4">
              <Input
                label="E-mail"
                type="email"
                placeholder="operador@empresa.com.br"
                icon={<Mail className="h-4 w-4 text-slate-400" />}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={loading}
                required
              />

              <Input
                label="Senha"
                type="password"
                placeholder="••••••••"
                icon={<Lock className="h-4 w-4 text-slate-400" />}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={loading}
                required
              />

              {error && (
                <div className="flex items-start gap-2 bg-red-50 border border-red-200 rounded-lg p-3 text-xs text-red-700 font-medium">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}

              <Button type="submit" className="w-full mt-1" loading={loading}>
                Entrar no Sistema
              </Button>
            </form>
          </div>

          <p className="text-[11px] text-slate-400 text-center">
            &copy; 2026 MetalCut Pro
          </p>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <AuthProvider>
      <LoginContent />
    </AuthProvider>
  );
}
