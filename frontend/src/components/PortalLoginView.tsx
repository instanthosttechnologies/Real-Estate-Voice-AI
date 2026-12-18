"use client";

import React, { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, CheckCircle2, Eye, EyeOff, KeyRound, Lock, Mail, ShieldCheck } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { api } from "@/lib/api";

interface PortalLoginViewProps {
  portalRole: "admin" | "super_owner";
  title: string;
  subtitle: string;
}

type ViewStep = "login" | "super_owner_otp" | "forgot_email" | "forgot_otp" | "forgot_reset" | "forgot_done";

export function PortalLoginView({ portalRole, title, subtitle }: PortalLoginViewProps) {
  const { login, verifySuperOwnerOtp } = useAuth();
  const [step, setStep] = useState<ViewStep>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [challengeId, setChallengeId] = useState("");
  const [otpSecondsLeft, setOtpSecondsLeft] = useState(300);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (step !== "super_owner_otp" && step !== "forgot_otp") return;
    const timer = setInterval(() => {
      setOtpSecondsLeft((s) => (s > 0 ? s - 1 : 0));
      setResendCooldown((c) => (c > 0 ? c - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [step]);

  const formatTimer = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };

  const handleSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      const res = await login(email.trim(), password, true, portalRole);
      if (res.otpRequired && res.challengeId) {
        setChallengeId(res.challengeId);
        setOtpCode("");
        setOtpSecondsLeft(res.otpExpiresIn || 300);
        setResendCooldown(60);
        setNotice("A 6-digit verification code has been sent to your registered Super Owner email.");
        setStep("super_owner_otp");
      }
    } catch (err: any) {
      setError(err.message || "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifySuperOwnerOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await verifySuperOwnerOtp(email.trim(), challengeId, otpCode.trim());
    } catch (err: any) {
      setError(err.message || "Invalid or expired verification code.");
    } finally {
      setLoading(false);
    }
  };

  const handleResendSuperOwnerOtp = async () => {
    if (resendCooldown > 0 || !challengeId) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.auth.superOwnerOtpResend(challengeId);
      setOtpCode("");
      setOtpSecondsLeft(res.otp_expires_in || 300);
      setResendCooldown(60);
      setNotice("A fresh 6-digit verification code has been sent.");
    } catch (err: any) {
      setError(err.message || "Could not resend OTP.");
    } finally {
      setLoading(false);
    }
  };

  const handleForgotRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.auth.forgotPasswordRequest(email.trim(), portalRole);
      setChallengeId(res.challenge_id);
      setOtpCode("");
      setOtpSecondsLeft(res.otp_expires_in || 300);
      setResendCooldown(60);
      setNotice(res.message);
      setStep("forgot_otp");
    } catch (err: any) {
      setError(err.message || "Could not initiate password recovery.");
    } finally {
      setLoading(false);
    }
  };

  const handleForgotVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.auth.forgotPasswordVerify(challengeId, otpCode.trim(), portalRole);
      setResetToken(res.reset_token);
      setStep("forgot_reset");
    } catch (err: any) {
      setError(err.message || "Invalid or expired OTP.");
    } finally {
      setLoading(false);
    }
  };

  const handleForgotResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      await api.auth.forgotPasswordReset(resetToken, newPassword, confirmPassword, portalRole);
      setPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setStep("forgot_done");
    } catch (err: any) {
      setError(err.message || "Could not reset password.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-[82vh] flex items-center justify-center px-4 py-10 bg-gradient-to-b from-sky-50/70 via-white to-slate-50">
      <div className="w-full max-w-md bg-white border border-sky-100 rounded-2xl shadow-lg shadow-sky-900/5 p-6 sm:p-8 space-y-6">
        <div className="flex flex-col items-center text-center space-y-2">
          <div className="flex items-center justify-center gap-2.5">
            <Image src="/brainmagic-logo.png" alt="Brainmagic" width={36} height={58} className="h-10 w-auto" />
            <span className="text-xs font-bold uppercase tracking-wider px-2.5 py-1 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
              {portalRole === "super_owner" ? "Master Security Tier" : "Operations Tier"}
            </span>
          </div>
          <h1 className="text-2xl font-bold text-slate-900">{title}</h1>
          <p className="text-xs sm:text-sm text-slate-500">{subtitle}</p>
        </div>

        {error && (
          <div role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs sm:text-sm text-red-700">
            {error}
          </div>
        )}
        {notice && (
          <div role="status" className="p-3 rounded-xl bg-sky-50 border border-sky-200 text-xs sm:text-sm text-sky-800">
            {notice}
          </div>
        )}

        {step === "login" && (
          <form onSubmit={handleSignIn} className="space-y-4">
            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-slate-700">Email Address</span>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  autoComplete="username"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Enter authorized email"
                  className="w-full pl-9 pr-3 py-2.5 border border-slate-200 rounded-xl text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-500"
                />
              </div>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-slate-700">Password</span>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type={showPassword ? "text" : "password"}
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  className="w-full pl-9 pr-10 py-2.5 border border-slate-200 rounded-xl text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-500"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </label>

            <div className="flex items-center justify-end">
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setNotice(null);
                  setStep("forgot_email");
                }}
                className="text-xs font-semibold text-sky-700 hover:text-sky-900"
              >
                Forgot Password?
              </button>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full bg-sky-700 hover:bg-sky-800 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl text-sm transition-colors shadow-sm"
            >
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>
        )}

        {step === "super_owner_otp" && (
          <form onSubmit={handleVerifySuperOwnerOtp} className="space-y-4">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-center space-y-1">
              <div className="flex items-center justify-center gap-1.5 text-xs font-semibold text-slate-800">
                <ShieldCheck className="w-4 h-4 text-sky-600" />
                <span>Two-Factor Email Verification</span>
              </div>
              <p className="text-xs text-slate-500">
                Expires in <span className="font-mono font-bold text-slate-800">{formatTimer(otpSecondsLeft)}</span>
              </p>
            </div>

            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-slate-700">6-Digit Verification OTP</span>
              <input
                type="text"
                inputMode="numeric"
                maxLength={6}
                required
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="000000"
                className="w-full text-center tracking-[0.4em] font-mono text-lg py-2.5 border border-slate-200 rounded-xl text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-500"
              />
            </label>

            <button
              type="submit"
              disabled={loading || otpCode.length !== 6 || otpSecondsLeft === 0}
              className="w-full bg-sky-700 hover:bg-sky-800 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl text-sm"
            >
              {loading ? "Verifying..." : "Verify & Open Super Owner Portal"}
            </button>

            <div className="flex items-center justify-between text-xs">
              <button
                type="button"
                onClick={() => {
                  setStep("login");
                  setError(null);
                  setNotice(null);
                }}
                className="text-slate-500 hover:text-slate-800 inline-flex items-center gap-1"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Back
              </button>
              <button
                type="button"
                disabled={resendCooldown > 0 || loading}
                onClick={handleResendSuperOwnerOtp}
                className="font-semibold text-sky-700 disabled:text-slate-400"
              >
                {resendCooldown > 0 ? `Resend OTP in ${resendCooldown}s` : "Resend OTP"}
              </button>
            </div>
          </form>
        )}

        {step === "forgot_email" && (
          <form onSubmit={handleForgotRequest} className="space-y-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <KeyRound className="w-4 h-4 text-sky-600" />
              <span>Reset {portalRole === "super_owner" ? "Super Owner" : "Admin"} Password</span>
            </div>
            <label className="block space-y-1.5">
              <span className="text-xs font-semibold text-slate-700">Registered Email Address</span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Enter registered email"
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm text-slate-900"
              />
            </label>
            <button
              type="submit"
              disabled={loading}
              className="w-full bg-sky-700 hover:bg-sky-800 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl text-sm"
            >
              {loading ? "Sending OTP..." : "Send Verification OTP"}
            </button>
            <button
              type="button"
              onClick={() => {
                setError(null);
                setNotice(null);
                setStep("login");
              }}
              className="w-full text-xs text-slate-500 hover:text-slate-800 py-1"
            >
              Return to Sign In
            </button>
          </form>
        )}

        {step === "forgot_otp" && (
          <form onSubmit={handleForgotVerifyOtp} className="space-y-4">
            <p className="text-xs text-slate-600 text-center">
              Enter the 6-digit OTP sent to your email. Expires in{" "}
              <span className="font-mono font-bold">{formatTimer(otpSecondsLeft)}</span>.
            </p>
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              required
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="000000"
              className="w-full text-center tracking-[0.4em] font-mono text-lg py-2.5 border border-slate-200 rounded-xl text-slate-900"
            />
            <button
              type="submit"
              disabled={loading || otpCode.length !== 6 || otpSecondsLeft === 0}
              className="w-full bg-sky-700 hover:bg-sky-800 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl text-sm"
            >
              {loading ? "Verifying..." : "Verify OTP"}
            </button>
            <button
              type="button"
              onClick={() => setStep("forgot_email")}
              className="w-full text-xs text-slate-500 hover:text-slate-800"
            >
              Request a new OTP
            </button>
          </form>
        )}

        {step === "forgot_reset" && (
          <form onSubmit={handleForgotResetPassword} className="space-y-4">
            <p className="text-xs text-slate-600">
              Minimum 8 characters with uppercase, lowercase, digit, and special character.
            </p>
            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-700">New Password</span>
              <div className="relative">
                <input
                  type={showNewPassword ? "text" : "password"}
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full px-3 pr-10 py-2.5 border border-slate-200 rounded-xl text-sm"
                />
                <button
                  type="button"
                  onClick={() => setShowNewPassword((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400"
                >
                  {showNewPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </label>
            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-700">Confirm New Password</span>
              <input
                type={showNewPassword ? "text" : "password"}
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full px-3 py-2.5 border border-slate-200 rounded-xl text-sm"
              />
            </label>
            <button
              type="submit"
              disabled={loading}
              className="w-full bg-sky-700 hover:bg-sky-800 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl text-sm"
            >
              {loading ? "Resetting..." : "Reset Password"}
            </button>
          </form>
        )}

        {step === "forgot_done" && (
          <div className="text-center space-y-4">
            <CheckCircle2 className="w-10 h-10 text-emerald-600 mx-auto" />
            <p className="text-sm font-semibold text-slate-900">Password reset successfully.</p>
            <button
              type="button"
              onClick={() => {
                setError(null);
                setNotice(null);
                setStep("login");
              }}
              className="w-full bg-sky-700 hover:bg-sky-800 text-white font-semibold py-2.5 rounded-xl text-sm"
            >
              Return to {portalRole === "super_owner" ? "Super Owner" : "Admin"} Login
            </button>
          </div>
        )}

        <div className="pt-3 border-t border-slate-100 text-center text-xs text-slate-500">
          <Link href="/" className="text-sky-700 hover:underline">
            Customer Voice Portal
          </Link>
        </div>
      </div>
    </div>
  );
}
