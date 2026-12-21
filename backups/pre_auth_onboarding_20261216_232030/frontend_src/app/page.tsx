"use client";
import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { Mic, User, ArrowRight, ArrowLeft, Sparkles, AlertCircle, Building2, Layers3, Waves, CalendarDays, Globe2, CheckCircle2, Loader2 } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
export default function WelcomePage() {
  const { isLoading, customerOnboard } = useAuth();
  const router = useRouter();
  const [viewMode, setViewMode] = useState<"selection" | "customer_form">("selection");
  const [customerMode, setCustomerMode] = useState<"new" | "existing">("new");
  const [fullName,setFullName] = useState("");
  const [phone,setPhone] = useState("");
  const [email,setEmail] = useState("");
  const [formError,setFormError] = useState<string|null>(null);
  const [submitting,setSubmitting] = useState(false);
  const submissionIdRef = useRef<string>("");

  const isNameValid = fullName.trim().length >= 2 && fullName.trim().length <= 255;
  const phoneDigits = phone.replace(/\D/g, "");
  const isPhoneValid = phoneDigits.length >= 7 && phoneDigits.length <= 15 && phone.trim().length <= 25;
  const isEmailValid = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim()) && email.trim().length <= 254;
  const isFormValid = customerMode === "new" ? (isNameValid && isPhoneValid && isEmailValid) : isEmailValid;

  const resetSubmissionId = () => { submissionIdRef.current = ""; };

  const handleCustomerSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || !isFormValid) return;
    setFormError(null); setSubmitting(true);
    if (!submissionIdRef.current) {
      submissionIdRef.current = typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    }
    try {
      await customerOnboard(
        customerMode === "new" ? fullName.trim() : "",
        customerMode === "new" ? phone.trim() : "",
        email.trim(),
        customerMode,
        submissionIdRef.current
      );
      router.push("/customer?start=1");
    } catch (err: any) { setFormError(err?.message || "Unable to start. Please try again."); }
    finally { setSubmitting(false); }
  };
  if (isLoading) {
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
    <div className={`bm-estate-world bm-welcome-page ${viewMode === "selection" ? "bm-landing-fit" : ""}`}>
      <header className="bm-welcome-nav">
        <Link href="/" className="bm-brand" aria-label="Brainmagic Real Estate Voice AI homepage">
          <Image src="/brainmagic-logo.png" alt="Brainmagic logo" width={37} height={58} priority className="bm-brand-mark" />
          <span>Brainmagic Real Estate Voice AI</span>
        </Link>
        <button type="button" className="bm-top-pill" onClick={() => { setViewMode("customer_form");  }}>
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
            <div
              className="bm-entry-cards"
              style={{ gridTemplateColumns: "minmax(0, 1fr)", maxWidth: "460px", marginInline: "auto" }}
            >
              <button
                type="button"
                className="bm-entry-card bm-entry-card-customer"
                onClick={() => { setViewMode("customer_form"); setFormError(null); }}
              >
                <span className="bm-entry-icon bm-customer-icon"><Mic size={31} aria-hidden="true" /></span>
                <span className="bm-entry-arrow"><ArrowRight size={25} aria-hidden="true" /></span>
                <span className="bm-entry-title">I’m a Customer</span>
                <span className="bm-entry-description">Explore properties with our AI voice assistant. Get project details, check floor plans and pricing, learn about amenities, and schedule a site visit.</span>
              </button>
            </div>
            <div className="bm-home-features" aria-label="Voice advisor features">
              <div><Building2 size={31} aria-hidden="true" /><span>Project<br/>Information</span></div>
              <div><Layers3 size={31} aria-hidden="true" /><span>Floor Plans<br/>&amp; Pricing</span></div>
              <div><Waves size={30} aria-hidden="true" /><span>Amenities<br/>&amp; Features</span></div>
              <div><CalendarDays size={30} aria-hidden="true" /><span>Site Visit<br/>Scheduling</span></div>
              <div><Globe2 size={31} aria-hidden="true" /><span>English Voice<br/>Assistance</span></div>
            </div>
          </>
        ) : (
          <div className="bm-welcome-form-stage">
            <div className="bm-auth-card mx-auto p-6 sm:p-8">
              <button type="button" onClick={() => setViewMode("selection")} className="flex items-center gap-2 text-sm text-slate-600 mb-3"><ArrowLeft size={16}/> Back to welcome</button>
              <h2 className="text-2xl font-bold text-slate-900">Customer Onboarding</h2>
              <p className="text-sm text-slate-600 mt-1.5 mb-4">Start exploring properties with our AI voice assistant. Verification is only needed when confirming a site visit.</p>
              <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-100 mb-4" role="tablist" aria-label="Customer onboarding type">
                <button
                  type="button"
                  role="tab"
                  aria-selected={customerMode === "new"}
                  onClick={() => { setCustomerMode("new"); setFormError(null); resetSubmissionId(); }}
                  className={`rounded-lg py-2 px-3 text-sm font-semibold transition ${customerMode === "new" ? "bg-white text-sky-700 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
                >
                  New Customer
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={customerMode === "existing"}
                  onClick={() => { setCustomerMode("existing"); setFormError(null); resetSubmissionId(); }}
                  className={`rounded-lg py-2 px-3 text-sm font-semibold transition ${customerMode === "existing" ? "bg-white text-sky-700 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
                >
                  Existing Customer
                </button>
              </div>
              {formError && <p role="alert" className="text-sm text-red-700 mb-3">{formError}</p>}
              <form onSubmit={handleCustomerSubmit} className="space-y-3.5" noValidate>
                {customerMode === "new" && (
                  <>
                    <label className="block text-sm font-semibold">
                      Full Name
                      <div className="relative mt-1">
                        <input
                          autoComplete="name"
                          required
                          minLength={2}
                          maxLength={255}
                          value={fullName}
                          onChange={e => { setFullName(e.target.value); resetSubmissionId(); }}
                          className="block w-full border border-slate-300 rounded-lg p-3 pr-10"
                          placeholder="Enter your full name"
                        />
                        {isNameValid && (
                          <CheckCircle2 size={18} className="absolute right-3 top-1/2 -translate-y-1/2 text-sky-600" aria-label="Full name format valid" data-valid-tick="fullName" />
                        )}
                      </div>
                    </label>
                    <label className="block text-sm font-semibold">
                      Phone Number
                      <div className="relative mt-1">
                        <input
                          type="tel"
                          autoComplete="tel"
                          required
                          minLength={7}
                          maxLength={25}
                          value={phone}
                          onChange={e => { setPhone(e.target.value); resetSubmissionId(); }}
                          className="block w-full border border-slate-300 rounded-lg p-3 pr-10"
                          placeholder="Enter your phone number"
                        />
                        {isPhoneValid && (
                          <CheckCircle2 size={18} className="absolute right-3 top-1/2 -translate-y-1/2 text-sky-600" aria-label="Phone number format valid" data-valid-tick="phone" />
                        )}
                      </div>
                    </label>
                  </>
                )}
                <label className="block text-sm font-semibold">
                  Email Address
                  <div className="relative mt-1">
                    <input
                      type="email"
                      autoComplete="email"
                      required
                      maxLength={254}
                      value={email}
                      onChange={e => { setEmail(e.target.value); resetSubmissionId(); }}
                      className="block w-full border border-slate-300 rounded-lg p-3 pr-10"
                      placeholder="Enter your email address"
                    />
                    {isEmailValid && (
                      <CheckCircle2 size={18} className="absolute right-3 top-1/2 -translate-y-1/2 text-sky-600" aria-label="Email format valid" data-valid-tick="email" />
                    )}
                  </div>
                </label>
                <p className="text-xs text-slate-500">
                  {customerMode === "new"
                    ? "Your details are collected for property assistance and site-visit coordination."
                    : "Enter your email to start exploring properties immediately. Name and phone are only requested if you book a site visit."}
                </p>
                <button
                  type="submit"
                  disabled={!isFormValid || submitting}
                  className={`w-full flex items-center justify-center gap-2 rounded-xl p-3.5 font-semibold transition ${
                    isFormValid && !submitting
                      ? "bg-sky-700 hover:bg-sky-800 text-white shadow-sm"
                      : "bg-slate-200 text-slate-500 cursor-not-allowed"
                  }`}
                >
                  {submitting ? <Loader2 size={20} className="animate-spin" /> : isFormValid ? <CheckCircle2 size={20} /> : <Mic size={20} />}
                  {submitting ? "Starting…" : "Start Conversation"}
                </button>
              </form>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
