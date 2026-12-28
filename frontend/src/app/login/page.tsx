"use client";

import React, { useState } from "react";
import { useAuth, AuthProvider } from "@/hooks/useAuth";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Mail, Lock, AlertTriangle, ShieldCheck, Layers, Sparkles, Factory } from "lucide-react";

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
      {/* Painel Esquerdo Corporativo */}
      <div className="hidden lg:flex lg:col-span-5 bg-[#0B1120] text-slate-200 p-12 flex-col justify-between border-r border-slate-800">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-lg bg-teal-600 flex items-center justify-center text-white font-black text-sm tracking-tighter">
            MC
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-xl font-bold text-white tracking-tight">MetalCut</span>
            <span className="rounded bg-teal-500/15 border border-teal-500/30 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-widest text-teal-300">
              PRO
            </span>
          </div>
        </div>

        <div className="space-y-6 max-w-md">
          <div className="space-y-2">
            <p className="text-[11px] font-bold uppercase tracking-widest text-teal-400">
              Plataforma de Engenharia & Orçamentos
            </p>
            <h1 className="text-3xl font-bold text-white leading-tight tracking-tight">
              Precisão industrial do desenho técnico ao orçamento aprovado.
            </h1>
            <p className="text-sm text-slate-400 leading-relaxed">
              Caldeiraria, corte laser, dobra, usinagem, arranjo de chapas True Shape e ordens de produção em um único fluxo operacional.
            </p>
          </div>

          <div className="space-y-3 pt-2">
            <div className="flex items-start gap-3 text-xs text-slate-300">
              <Sparkles className="h-4 w-4 text-teal-400 shrink-0 mt-0.5" />
              <span>Orçamentista IA unificado com prompt comercial editável e calibração progressiva</span>
            </div>
            <div className="flex items-start gap-3 text-xs text-slate-300">
              <Layers className="h-4 w-4 text-teal-400 shrink-0 mt-0.5" />
              <span>Motor True Shape, planificação calibrada e aproveitamento econômico de chapas</span>
            </div>
            <div className="flex items-start gap-3 text-xs text-slate-300">
              <Factory className="h-4 w-4 text-teal-400 shrink-0 mt-0.5" />
              <span>Aprovação direta com geração automática de OP e controle de estoque/retalhos</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-500">
          <ShieldCheck className="h-4 w-4 text-teal-500" />
          <span>Autenticação protegida · Dados isolados por conta</span>
        </div>
      </div>

      {/* Painel Direito — Formulário de Acesso */}
      <div className="lg:col-span-7 flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm space-y-6">
          <div className="lg:hidden flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-lg bg-teal-600 flex items-center justify-center text-white font-black text-xs">
              MC
            </div>
            <span className="text-lg font-bold text-slate-900 tracking-tight">MetalCut Pro</span>
          </div>

          <div className="space-y-1">
            <h2 className="text-2xl font-bold text-slate-900 tracking-tight">Acesso ao Sistema</h2>
            <p className="text-xs text-slate-500">Entre com suas credenciais corporativas para continuar</p>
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
            &copy; 2026 MetalCut Pro · Sistema de Orçamentos Industriais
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
