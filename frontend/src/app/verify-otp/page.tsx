"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { ArrowLeft, CheckCircle2, Clock, Loader2, MailCheck, RefreshCw, ShieldCheck } from "lucide-react";
import { useAuth } from "@/lib/auth-context";

function formatCountdown(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export default function VerifyOtpPage() {
  const { session, isLoading, registerVerifyOtp, registerResendOtp } = useAuth();
  const router = useRouter();
  const [digits, setDigits] = useState<string[]>(["", "", "", "", "", ""]);
  const [remainingSeconds, setRemainingSeconds] = useState<number>(240);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [verifiedSuccess, setVerifiedSuccess] = useState(false);
  const verifiedSuccessRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const navTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const verifyRequestSeqRef = useRef(0);
  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    return () => {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
      if (navTimeoutRef.current) {
        clearTimeout(navTimeoutRef.current);
        navTimeoutRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (isLoading) return;
    if (!session || session.role !== "customer") {
      router.replace("/");
      return;
    }
    if (session.isVerified && !verifiedSuccessRef.current) {
      router.replace(session.isReturningCustomer ? "/customer?guide=1" : "/welcome");
    }
  }, [session, isLoading, router]);

  useEffect(() => {
    if (verifiedSuccess || session?.isVerified) {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
      return;
    }
    const updateRemaining = () => {
      if (verifiedSuccessRef.current) return;
      const expiryMs = session?.otpExpiresAt ? Date.parse(session.otpExpiresAt) : NaN;
      if (Number.isNaN(expiryMs)) {
        setRemainingSeconds(0);
        return;
      }
      const diff = Math.max(0, Math.ceil((expiryMs - Date.now()) / 1000));
      if (!verifiedSuccessRef.current) {
        setRemainingSeconds(diff);
      }
    };
    updateRemaining();
    timerRef.current = setInterval(updateRemaining, 500);
    const onVisibility = () => updateRemaining();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [session?.otpExpiresAt, session?.isVerified, verifiedSuccess]);

  const code = digits.join("");
  const isExpired = !verifiedSuccess && !session?.isVerified && remainingSeconds <= 0;

  const handleDigitChange = (index: number, raw: string) => {
    const cleaned = raw.replace(/\D/g, "");
    if (!cleaned) {
      const next = [...digits];
      next[index] = "";
      setDigits(next);
      return;
    }
    if (cleaned.length > 1) {
      const next = [...digits];
      for (let i = 0; i < 6 && index + i < 6; i++) {
        next[index + i] = cleaned[i];
      }
      setDigits(next);
      const nextFocus = Math.min(5, index + cleaned.length);
      inputRefs.current[nextFocus]?.focus();
      return;
    }
    const next = [...digits];
    next[index] = cleaned;
    setDigits(next);
    if (index < 5) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Backspace" && !digits[index] && index > 0) {
      inputRefs.current[index - 1]?.focus();
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
    if (!pasted) return;
    e.preventDefault();
    const next = ["", "", "", "", "", ""];
    for (let i = 0; i < pasted.length; i++) {
      next[i] = pasted[i];
    }
    setDigits(next);
    inputRefs.current[Math.min(5, pasted.length - 1)]?.focus();
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || verifiedSuccessRef.current || code.length !== 6) return;
    const requestSeq = ++verifyRequestSeqRef.current;
    setErrorMessage(null);
    setStatusMessage(null);
    setSubmitting(true);
    try {
      const verified = await registerVerifyOtp(code);
      if (verifiedSuccessRef.current || requestSeq !== verifyRequestSeqRef.current) {
        return;
      }
      verifiedSuccessRef.current = true;
      if (timerRef.current) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
      setErrorMessage(null);
      setStatusMessage(null);
      setVerifiedSuccess(true);
      const target = verified.isReturningCustomer ? "/customer?guide=1" : "/welcome";
      navTimeoutRef.current = setTimeout(() => {
        router.replace(target);
      }, 600);
    } catch (err: any) {
      if (!verifiedSuccessRef.current && requestSeq === verifyRequestSeqRef.current) {
        setErrorMessage(err?.message || "Invalid or expired OTP.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleResend = async () => {
    if (resending || !isExpired || verifiedSuccessRef.current) return;
    verifyRequestSeqRef.current += 1;
    setErrorMessage(null);
    setStatusMessage(null);
    setResending(true);
    try {
      await registerResendOtp();
      if (verifiedSuccessRef.current) return;
      setDigits(["", "", "", "", "", ""]);
      setStatusMessage("A new verification code has been sent to your email.");
      inputRefs.current[0]?.focus();
    } catch (err: any) {
      if (!verifiedSuccessRef.current) {
        setErrorMessage(err?.message || "Unable to resend OTP right now.");
      }
    } finally {
      setResending(false);
    }
  };

  if (isLoading || !session) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <Loader2 className="w-8 h-8 animate-spin text-sky-600" />
      </div>
    );
  }

  return (
    <div className="bm-estate-world min-h-screen flex flex-col">
      <header className="bm-welcome-nav">
        <Link href="/" className="bm-brand" aria-label="Brainmagic Real Estate Voice AI homepage">
          <Image src="/brainmagic-logo.png" alt="Brainmagic logo" width={37} height={58} priority className="bm-brand-mark" />
          <span>Brainmagic Real Estate Voice AI</span>
        </Link>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 py-6 sm:py-10">
        <div className="bm-auth-card w-full max-w-lg mx-auto p-6 sm:p-8 text-center">
          <div className="flex justify-start mb-2">
            <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900">
              <ArrowLeft size={16} aria-hidden="true" />
              Back
            </Link>
          </div>

          <div className="mx-auto mb-3 w-12 h-12 rounded-2xl bg-sky-100 text-sky-700 flex items-center justify-center">
            <ShieldCheck size={26} aria-hidden="true" />
          </div>

          <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 text-center">
            Verify Your Email
          </h1>
          <p className="mt-2 text-sm text-slate-600 text-center">
            We have sent a six-digit OTP verification code to your registered email address.
          </p>

          {/* Prominent centered Check your email section directly below description and above OTP boxes */}
          <div className="mt-4 mb-5 rounded-2xl border border-sky-200 bg-sky-50/90 px-4 py-3 text-center">
            <div className="inline-flex items-center justify-center gap-1.5 text-sky-900">
              <MailCheck size={18} className="text-sky-700" aria-hidden="true" />
              <h2 className="text-base font-bold text-center">Check your email</h2>
            </div>
            <p className="mt-1 text-xs sm:text-sm font-medium text-slate-700 text-center">
              Please check your Inbox, Spam or Junk Email folder for the verification code.
            </p>
          </div>

          {verifiedSuccess && (
            <div
              role="status"
              data-testid="otp-verified-banner"
              className="mb-4 rounded-xl border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800 flex items-center justify-center gap-2 text-center shadow-xs"
            >
              <CheckCircle2 size={18} className="text-emerald-600 flex-shrink-0" aria-hidden="true" />
              <span>OTP successfully verified.</span>
            </div>
          )}
          {!verifiedSuccess && errorMessage && (
            <p role="alert" className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700 text-center">
              {errorMessage}
            </p>
          )}
          {!verifiedSuccess && statusMessage && (
            <p role="status" className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800 text-center">
              {statusMessage}
            </p>
          )}

          <form onSubmit={handleVerify} className="space-y-4">
            <div className="flex items-center justify-center gap-2 sm:gap-3" role="group" aria-label="Six-digit OTP input">
              {digits.map((digit, idx) => (
                <input
                  key={idx}
                  ref={(el) => { inputRefs.current[idx] = el; }}
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  maxLength={6}
                  autoComplete={idx === 0 ? "one-time-code" : "off"}
                  aria-label={`OTP digit ${idx + 1}`}
                  value={digit}
                  onChange={(e) => handleDigitChange(idx, e.target.value)}
                  onKeyDown={(e) => handleKeyDown(idx, e)}
                  onPaste={handlePaste}
                  disabled={verifiedSuccess || submitting}
                  className="w-10 h-12 sm:w-12 sm:h-14 text-center text-lg sm:text-xl font-bold rounded-xl border-2 border-slate-300 bg-white text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-2 focus:ring-sky-200 disabled:bg-slate-100 disabled:text-slate-500"
                />
              ))}
            </div>

            {!verifiedSuccess && (
              <div className="flex flex-col items-center justify-center gap-1 text-sm text-slate-700">
                <div className="inline-flex items-center gap-1.5 font-semibold">
                  <Clock size={16} className={isExpired ? "text-rose-600" : "text-sky-700"} aria-hidden="true" />
                  <span>OTP expires in</span>
                  <span className={`font-mono font-bold ${isExpired ? "text-rose-600" : "text-sky-800"}`} data-testid="otp-countdown">
                    {formatCountdown(remainingSeconds)}
                  </span>
                </div>
                {isExpired && (
                  <p role="status" className="text-xs sm:text-sm font-semibold text-rose-700 text-center">
                    Your OTP has expired. Please request a new verification code.
                  </p>
                )}
              </div>
            )}

            <button
              type="submit"
              disabled={verifiedSuccess || submitting || code.length !== 6 || isExpired}
              className={`w-full flex items-center justify-center gap-2 rounded-xl p-3.5 font-semibold transition ${
                verifiedSuccess
                  ? "bg-emerald-600 text-white shadow-sm cursor-default"
                  : !submitting && code.length === 6 && !isExpired
                  ? "bg-sky-700 hover:bg-sky-800 text-white shadow-sm"
                  : "bg-slate-200 text-slate-500 cursor-not-allowed"
              }`}
            >
              {submitting ? <Loader2 size={18} className="animate-spin" /> : <CheckCircle2 size={18} />}
              {verifiedSuccess ? "OTP Verified" : submitting ? "Verifying..." : "Verify OTP"}
            </button>
          </form>

          <div className="mt-5 pt-4 border-t border-slate-200 text-center space-y-1.5">
            <p className="text-xs sm:text-sm font-medium text-slate-700 text-center">Didn&apos;t receive the OTP?</p>
            <button
              type="button"
              disabled={verifiedSuccess || !isExpired || resending}
              onClick={() => void handleResend()}
              className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold transition ${
                !verifiedSuccess && isExpired && !resending
                  ? "text-sky-700 bg-sky-50 hover:bg-sky-100 border border-sky-300"
                  : "text-slate-600 bg-slate-100 border border-slate-300 cursor-not-allowed"
              }`}
            >
              {resending ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}
              Resend OTP
            </button>
          </div>
        </div>
      </main>
    </div>
  );
}
