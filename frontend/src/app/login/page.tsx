"use client";

import React, { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ShieldCheck, UserCheck, Users } from "lucide-react";
import { useAuth } from "@/lib/auth-context";

export default function LoginPortalSelectorPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleAdminSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try {
      await login(email,password,true);
    } catch (error: any) {
      setErr(error?.message || "Invalid credentials");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-[82vh] flex items-center justify-center px-4 py-10 bg-gradient-to-b from-sky-50/70 via-white to-slate-50">
      <div className="w-full max-w-md bg-white border border-sky-100 rounded-2xl shadow-lg p-6 sm:p-8 space-y-5">
        <div className="flex flex-col items-center gap-2 text-center">
          <Image src="/brainmagic-logo.png" alt="Brainmagic" width={36} height={58} className="h-10 w-auto" />
          <h1 className="text-2xl font-bold text-slate-900">Administrator Sign In</h1>
          <p className="text-xs sm:text-sm text-slate-500">
            Select your dedicated portal or sign in with Administrator credentials.
          </p>
        </div>

        {err && <div className="p-2.5 rounded-xl bg-red-50 border border-red-200 text-xs text-red-700">{err}</div>}

        <form onSubmit={handleAdminSignIn} className="space-y-3">
          <input
            type="email"
            required
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Administrator email"
            className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm"
          />
          <input
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            className="w-full px-3 py-2 border border-slate-200 rounded-xl text-sm"
          />
          <button
            type="submit"
            disabled={busy}
            className="w-full bg-sky-700 hover:bg-sky-800 text-white font-semibold py-2.5 rounded-xl text-sm"
          >
            {busy ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="pt-3 border-t border-slate-100 space-y-2 text-left">
          <Link href="/" className="flex items-center gap-2.5 p-2.5 rounded-xl border border-sky-200 bg-sky-50/50 hover:bg-sky-100/60 text-xs font-semibold text-slate-800">
            <Users className="w-4 h-4 text-sky-700" /> Customer Voice Portal
          </Link>
          <Link href="/admin/login" className="flex items-center gap-2.5 p-2.5 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-semibold text-slate-800">
            <UserCheck className="w-4 h-4 text-indigo-700" /> Dedicated Admin Portal Login
          </Link>
          <Link href="/super-owner/login" className="flex items-center gap-2.5 p-2.5 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-semibold text-slate-800">
            <ShieldCheck className="w-4 h-4 text-emerald-700" /> Dedicated Super Owner Portal Login (2FA)
          </Link>
        </div>
      </div>
    </div>
  );
}
