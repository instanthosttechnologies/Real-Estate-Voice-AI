"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import {
  Mic,
  ShieldCheck,
  User,
  Phone,
  Mail,
  ArrowRight,
  ArrowLeft,
  Sparkles,
  AlertCircle,
  CheckCircle2,
  KeyRound,
  RotateCcw,
  Clock,
  Building2,
  Layers3,
  Waves,
  CalendarDays,
  Globe2,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

export default function WelcomePage() {
  const {
    session,
    isLoading,
    developmentAutoLogin,
    customerOnboard,
    requestOtp,
    readDevelopmentOtp,
    verifyOtp,
  } = useAuth();
  const router = useRouter();
  const [developmentEntryResolved, setDevelopmentEntryResolved] = useState(false);

  // Mode: "selection" | "customer_form" | "otp_verification"
  const [viewMode, setViewMode] = useState<"selection" | "customer_form" | "otp_verification">("selection");
  const [isReturning, setIsReturning] = useState(false);

  // Customer form state
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");

  // OTP state
  const [otpCode, setOtpCode] = useState("");
  const [onboardingToken, setOnboardingToken] = useState<string | null>(null);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [otpDeliveryMode, setOtpDeliveryMode] = useState<
    "development_test_inbox" | "email" | "sms" | null
  >(null);
  const [loadingDevelopmentOtp, setLoadingDevelopmentOtp] = useState(false);

  // Status & error states
  const [formError, setFormError] = useState<string | null>(null);
  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [resending, setResending] = useState(false);

  // If already authenticated with a verified session, redirect to appropriate portal
  useEffect(() => {
    if (!isLoading && developmentEntryResolved && session) {
      if (session.role === "customer" && session.isVerified) {
        router.push("/customer");
      } else if (session.role === "admin") {
        router.push("/admin");
      } else if (session.role === "super_owner") {
        router.push("/super-owner");
      }
    }
  }, [session, isLoading, developmentEntryResolved, router]);

  // The backend decides whether the restricted local Development session is enabled.
  // A disabled or unavailable endpoint leaves the existing login flow unchanged.
  useEffect(() => {
    if (isLoading) return;
    let active = true;
    developmentAutoLogin()
      .then((enabled) => {
        if (!active) return;
        if (enabled) router.replace("/customer");
        setDevelopmentEntryResolved(true);
      })
      .catch(() => {
        if (active) setDevelopmentEntryResolved(true);
      });
    return () => {
      active = false;
    };
  }, [isLoading, developmentAutoLogin, router]);

  // Resend cooldown timer
  useEffect(() => {
    if (resendCooldown <= 0) return;
    const interval = setInterval(() => {
      setResendCooldown((prev) => {
        if (prev <= 1) {
          clearInterval(interval);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [resendCooldown]);

  // Step 1: Submit Customer Onboarding & Trigger Email OTP
  const handleCustomerSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setInfoMessage(null);

    const cleanName = fullName.trim();
    if (cleanName.length < 2) {
      setFormError("Please enter your full name (minimum 2 characters).");
      return;
    }

    const cleanPhone = phone.replace(/[^\d+]/g, "");
    const phoneDigits = cleanPhone.replace(/\D/g, "");
    if (phoneDigits.length < 7) {
      setFormError("Please enter a valid mobile number (at least 7 digits).");
      return;
    }

    const cleanEmail = email.trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setFormError("Please enter a valid email address.");
      return;
    }

    setSubmitting(true);
    try {
      // 1. Obtain unverified onboarding session token
      const onboardSession = await customerOnboard(cleanName, cleanPhone, cleanEmail);
      const token = onboardSession.accessToken;
      setOnboardingToken(token);

      // 2. Request an email OTP; the backend reports whether delivery is mocked.
      const delivery = await requestOtp(cleanPhone, "email", token);

      setResendCooldown(60);
      setOtpDeliveryMode(delivery.delivery_mode);
      setOtpCode("");
      setInfoMessage(delivery.message);
      setViewMode("otp_verification");
    } catch (err: any) {
      setFormError(err.message || "Failed to initialize verification. Please verify your details.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleLoadDevelopmentOtp = async () => {
    setFormError(null);
    setLoadingDevelopmentOtp(true);
    try {
      setOtpCode(await readDevelopmentOtp(onboardingToken || undefined));
    } catch (err: any) {
      setFormError(err.message || "Development OTP test inbox is unavailable.");
    } finally {
      setLoadingDevelopmentOtp(false);
    }
  };

  // Step 2: Verify OTP
  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setInfoMessage(null);

    const cleanOtp = otpCode.trim();
    if (!/^\d{6}$/.test(cleanOtp)) {
      setFormError("Please enter a valid 6-digit numeric verification code.");
      return;
    }

    const cleanPhone = phone.replace(/[^\d+]/g, "");
    setVerifying(true);
    try {
      await verifyOtp(cleanOtp, cleanPhone, "email", onboardingToken || undefined);
      // verifyOtp handles setting verified token and redirects to /customer
    } catch (err: any) {
      setFormError(err.message || "Invalid or expired verification code. Please check and try again.");
    } finally {
      setVerifying(false);
    }
  };

  // Step 3: Resend OTP
  const handleResendOtp = async () => {
    if (resendCooldown > 0 || resending) return;

    setFormError(null);
    setInfoMessage(null);
    setResending(true);

    const cleanPhone = phone.replace(/[^\d+]/g, "");
    const cleanEmail = email.trim().toLowerCase();
    try {
      const delivery = await requestOtp(cleanPhone, "email", onboardingToken || undefined);
      setResendCooldown(60);
      setOtpDeliveryMode(delivery.delivery_mode);
      setOtpCode("");
      setInfoMessage(delivery.message);
    } catch (err: any) {
      setFormError(err.message || "Failed to resend verification code. Please try again later.");
    } finally {
      setResending(false);
    }
  };

  if (isLoading || !developmentEntryResolved) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="flex flex-col items-center space-y-3">
          <div className="w-10 h-10 border-4 border-emerald-600 border-t-transparent rounded-full animate-spin"></div>
          <p className="text-sm font-medium text-slate-500">Loading Real Estate AI...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="bm-estate-world bm-welcome-page">
      <header className="bm-welcome-nav">
        <Link href="/" className="bm-brand" aria-label="Brainmagic Real Estate Voice AI homepage">
          <Image src="/brainmagic-logo.png" alt="Brainmagic logo" width={37} height={58} priority className="bm-brand-mark" />
          <span>Brainmagic Real Estate Voice AI</span>
        </Link>
        <button type="button" className="bm-top-pill" onClick={() => { setViewMode("customer_form"); setIsReturning(false); }}>
          <User size={21} aria-hidden="true" /> Customer Portal
        </button>
      </header>

      <main className={`bm-welcome-main ${viewMode !== "selection" ? "bm-form-view" : ""}`}>
        <div className="bm-home-intro">
          <span className="bm-eyebrow"><Sparkles size={19} aria-hidden="true" /> Voice Assistance <span aria-hidden="true">•</span> Real Estate AI</span>
          <h1>Real Estate Voice AI</h1>
          <p>Speak naturally to discover properties, get project details, explore amenities,<br className="bm-desktop-only" /> and schedule site visits — all through a simple voice conversation.</p>
        </div>

        {viewMode === "selection" && (
          <div className="bm-greeting-bubble">
            Hello! I'm your property assistant. How can I help you today?
          </div>
        )}

        {viewMode === "selection" ? (
          <>
            <div className="bm-welcome-robot" aria-hidden="true">
              <img src="/design/robot-reference-art.png" alt="" />
            </div>
            <div className="bm-entry-cards">
              <button
                type="button"
                className="bm-entry-card bm-entry-card-customer"
                onClick={() => { setViewMode("customer_form"); setFormError(null); setInfoMessage(null); }}
              >
                <span className="bm-entry-icon bm-customer-icon"><Mic size={31} aria-hidden="true" /></span>
                <span className="bm-entry-arrow"><ArrowRight size={25} aria-hidden="true" /></span>
                <span className="bm-entry-title">I’m a Customer</span>
                <span className="bm-entry-description">Explore properties with our AI voice assistant. Get project details, check floor plans and pricing, learn about amenities, and schedule a site visit.</span>
              </button>
              <Link href="/login" className="bm-entry-card bm-entry-card-admin">
                <span className="bm-entry-icon"><ShieldCheck size={34} aria-hidden="true" /></span>
                <span className="bm-entry-arrow"><ArrowRight size={25} aria-hidden="true" /></span>
                <span className="bm-entry-title">Admin Login</span>
                <span className="bm-entry-description">Secure access to platform management. Monitor leads, manage property listings, update project details, and view operational logs.</span>
              </Link>
            </div>
            <div className="bm-home-features" aria-label="Voice advisor features">
              <div><Building2 size={31} aria-hidden="true" /><span>Project<br/>Information</span></div>
              <div><Layers3 size={31} aria-hidden="true" /><span>Floor Plans<br/>&amp; Pricing</span></div>
              <div><Waves size={30} aria-hidden="true" /><span>Amenities<br/>&amp; Features</span></div>
              <div><CalendarDays size={30} aria-hidden="true" /><span>Site Visit<br/>Scheduling</span></div>
              <div><Globe2 size={31} aria-hidden="true" /><span>Multilingual<br/>Support</span></div>
            </div>
          </>
        ) : (
          <div className="bm-welcome-form-stage">
        {/* View 2: Customer Onboarding & Returning Customer Login Form */}
        {viewMode === "customer_form" && (
          <div className="bm-auth-card max-w-md mx-auto bg-white p-8 rounded-2xl border border-sky-100 shadow-sm">
            <button
              onClick={() => {
                setViewMode("selection");
                setFormError(null);
                setInfoMessage(null);
              }}
              className="inline-flex items-center text-xs font-semibold text-slate-500 hover:text-slate-800 mb-6 transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5 mr-1.5" />
              Back to role selection
            </button>

            {/* Mode Switcher: New Customer vs Returning Customer */}
            <div className="flex rounded-xl bg-slate-100 p-1 mb-6 text-xs font-semibold">
              <button
                type="button"
                onClick={() => {
                  setIsReturning(false);
                  setFormError(null);
                }}
                className={`flex-1 py-1.5 rounded-lg transition-all ${
                  !isReturning ? "bg-white text-sky-700 shadow-sm font-bold" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                New Customer
              </button>
              <button
                type="button"
                onClick={() => {
                  setIsReturning(true);
                  setFormError(null);
                }}
                className={`flex-1 py-1.5 rounded-lg transition-all ${
                  isReturning ? "bg-white text-sky-700 shadow-sm font-bold" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Returning Customer
              </button>
            </div>

            <div className="mb-6">
              <div className="h-12 w-12 rounded-xl bg-sky-600 flex items-center justify-center text-white mb-3 shadow-sm">
                <Mic className="h-6 w-6" />
              </div>
              <h2 className="text-2xl font-bold text-slate-900">
                {isReturning ? "Customer Sign In" : "Customer Onboarding"}
              </h2>
              <p className="text-sm text-slate-600 mt-1">
                {isReturning
                  ? "Enter your registered contact details to request your 6-digit Email verification code."
                  : "Provide your contact details to begin your voice session with our 3D AI assistant."}
              </p>
            </div>

            {formError && (
              <div className="mb-5 p-3.5 rounded-lg bg-red-50 border border-red-200 flex items-start space-x-2.5 text-red-700 text-sm">
                <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5 text-red-500" />
                <span>{formError}</span>
              </div>
            )}

            <form onSubmit={handleCustomerSubmit} className="space-y-4">
              {/* Field 1: Full Name */}
              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                  Full Name <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <User className="h-4 w-4" />
                  </div>
                  <input
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Ramesh Kumar"
                    className="block w-full pl-9 pr-3 py-2.5 border border-slate-300 rounded-lg text-sm placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-sky-500 transition-colors"
                  />
                </div>
              </div>

              {/* Field 2: Mobile Number */}
              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                  Mobile Number <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <Phone className="h-4 w-4" />
                  </div>
                  <input
                    type="tel"
                    required
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+91-9876543210"
                    className="block w-full pl-9 pr-3 py-2.5 border border-slate-300 rounded-lg text-sm placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-sky-500 transition-colors"
                  />
                </div>
              </div>

              {/* Field 3: Email Address */}
              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                  Email Address (for verification OTP) <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                    <Mail className="h-4 w-4" />
                  </div>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="ramesh.kumar@example.com"
                    className="block w-full pl-9 pr-3 py-2.5 border border-slate-300 rounded-lg text-sm placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-sky-500 transition-colors"
                  />
                </div>
              </div>

              <div className="pt-2">
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full flex items-center justify-center py-2.5 px-4 rounded-lg bg-sky-600 hover:bg-sky-700 text-white font-semibold text-sm shadow-sm transition-colors disabled:opacity-50"
                >
                  {submitting ? (
                    <span className="flex items-center space-x-2">
                      <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></span>
                      <span>Requesting verification code...</span>
                    </span>
                  ) : (
                    <span className="flex items-center space-x-1.5">
                      <span>Send Verification Code</span>
                      <ArrowRight className="w-4 h-4" />
                    </span>
                  )}
                </button>
              </div>

              <div className="flex items-center justify-center space-x-1.5 text-xs text-slate-500 pt-2">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                <span>Passwordless • 6-Digit Email Verification</span>
              </div>
            </form>
          </div>
        )}

        {/* View 3: Six-Digit Email OTP Verification Form */}
        {viewMode === "otp_verification" && (
          <div className="bm-auth-card max-w-md mx-auto bg-white p-8 rounded-2xl border border-sky-100 shadow-sm">
            <button
              onClick={() => {
                setViewMode("customer_form");
                setFormError(null);
                setInfoMessage(null);
              }}
              className="inline-flex items-center text-xs font-semibold text-slate-500 hover:text-slate-800 mb-6 transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5 mr-1.5" />
              Edit contact details
            </button>

            <div className="mb-6">
              <div className="h-12 w-12 rounded-xl bg-sky-600 flex items-center justify-center text-white mb-3 shadow-sm">
                <KeyRound className="h-6 w-6" />
              </div>
              <h2 className="text-2xl font-bold text-slate-900">Verify Your Identity</h2>
              <p className="text-sm text-slate-600 mt-1">
                Enter the 6-digit verification code for <span className="font-semibold text-slate-900">{email}</span>.
              </p>
            </div>

            {infoMessage && (
              <div className="mb-5 p-3.5 rounded-lg bg-sky-50 border border-sky-200 flex items-start space-x-2.5 text-sky-800 text-sm">
                <CheckCircle2 className="w-4 h-4 flex-shrink-0 mt-0.5 text-emerald-600" />
                <span>{infoMessage}</span>
              </div>
            )}

            {formError && (
              <div className="mb-5 p-3.5 rounded-lg bg-red-50 border border-red-200 flex items-start space-x-2.5 text-red-700 text-sm">
                <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5 text-red-500" />
                <span>{formError}</span>
              </div>
            )}

            <form onSubmit={handleVerifyOtp} className="space-y-5">
              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-2">
                  Enter 6-Digit Verification Code
                </label>
                <div className="relative">
                  <input
                    type="text"
                    required
                    maxLength={6}
                    autoComplete="one-time-code"
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    placeholder="••••••"
                    className="block w-full py-3 px-4 text-center tracking-[0.5em] text-2xl font-mono font-bold border border-slate-300 rounded-lg placeholder-slate-300 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-sky-500 transition-colors"
                  />
                </div>
                <p className="mt-1.5 text-xs text-slate-500 text-center">
                  Code expires in 10 minutes.{" "}
                  {otpDeliveryMode === "development_test_inbox"
                    ? "Load it from the Development test inbox."
                    : "Check your spam/junk folder if it is not visible."}
                </p>
              </div>
              {otpDeliveryMode === "development_test_inbox" && (
                <button
                  type="button"
                  onClick={handleLoadDevelopmentOtp}
                  disabled={loadingDevelopmentOtp}
                  className="w-full rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
                >
                  {loadingDevelopmentOtp
                    ? "Loading Development test inbox..."
                    : "Load code from Development test inbox"}
                </button>
              )}

              <div>
                <button
                  type="submit"
                  disabled={verifying || otpCode.length !== 6}
                  className="w-full flex items-center justify-center py-2.5 px-4 rounded-lg bg-sky-600 hover:bg-sky-700 text-white font-semibold text-sm shadow-sm transition-colors disabled:opacity-50"
                >
                  {verifying ? (
                    <span className="flex items-center space-x-2">
                      <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></span>
                      <span>Verifying Code...</span>
                    </span>
                  ) : (
                    <span className="flex items-center space-x-1.5">
                      <span>Verify & Access Voice Assistant</span>
                      <ArrowRight className="w-4 h-4" />
                    </span>
                  )}
                </button>
              </div>

              {/* Resend OTP Section */}
              <div className="pt-4 border-t border-sky-100 flex items-center justify-between text-xs">
                <span className="text-slate-500 flex items-center space-x-1">
                  <Clock className="w-3.5 h-3.5 text-slate-400" />
                  <span>Didn&apos;t receive code?</span>
                </span>
                <button
                  type="button"
                  onClick={handleResendOtp}
                  disabled={resendCooldown > 0 || resending}
                  className="font-semibold text-sky-600 hover:text-sky-700 disabled:text-slate-400 transition-colors inline-flex items-center space-x-1"
                >
                  <RotateCcw className={`w-3 h-3 ${resending ? "animate-spin" : ""}`} />
                  <span>
                    {resendCooldown > 0 ? `Resend Code in ${resendCooldown}s` : "Resend Code"}
                  </span>
                </button>
              </div>
            </form>
          </div>
        )}
          </div>
        )}
      </main>
    </div>
  );
}
