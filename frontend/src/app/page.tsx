"use client";
import React, { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { Mic, User, ArrowRight, ArrowLeft, AlertCircle, Building2, Layers3, Waves, CalendarDays, Globe2, CheckCircle2, Loader2 } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { CountryCodePhoneInput } from "@/components/CountryCodePhoneInput";
import {
  DEFAULT_PHONE_COUNTRY,
  validateInternationalPhone,
  type PhoneCountry,
} from "@/lib/phone-countries";
export default function WelcomePage() {
  const { isLoading, registerSendOtp } = useAuth();
  const router = useRouter();
  const [viewMode, setViewMode] = useState<"selection" | "customer_form">("selection");
  const [customerMode, setCustomerMode] = useState<"new" | "existing">("new");
  const [fullName,setFullName] = useState("");
  const [phoneCountry, setPhoneCountry] = useState<PhoneCountry>(DEFAULT_PHONE_COUNTRY);
  const [phone,setPhone] = useState("");
  const [email,setEmail] = useState("");
  const [formError,setFormError] = useState<string|null>(null);
  const [submitting,setSubmitting] = useState(false);
  const submissionIdRef = useRef<string>("");

  const isNameValid = fullName.trim().length >= 2 && fullName.trim().length <= 255;
  const phoneValidation = validateInternationalPhone(phoneCountry, phone);
  const isPhoneValid = phoneValidation.valid;
  const isEmailValid = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim()) && email.trim().length <= 254;
  const isFormValid = customerMode === "new" ? (isNameValid && isPhoneValid && isEmailValid) : isEmailValid;

  const resetSubmissionId = () => { submissionIdRef.current = ""; };

  const handleCustomerSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || !isFormValid) return;
    setFormError(null); setSubmitting(true);
    try {
      await registerSendOtp(
        customerMode === "new" ? fullName.trim() : "",
        customerMode === "new" ? phoneValidation.e164 : "",
        email.trim(),
        customerMode
      );
      router.push("/verify-otp");
    } catch (err: any) { setFormError(err?.message || "Unable to send OTP. Please try again."); }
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
    <div className={`bm-estate-world bm-welcome-page v3-home-page ${viewMode === "selection" ? "bm-landing-fit" : ""}`}>
      <style>{`
        .v3-home-page .bm-welcome-nav {
          padding-left: clamp(12px, 1.5vw, 24px);
          padding-right: clamp(16px, 2.6vw, 48px);
        }
        .v3-home-page .bm-brand {
          gap: 10px;
          padding-right: 24px;
        }
        .v3-home-page .bm-brand::before {
          left: -24px;
        }
        .v3-home-page .bm-otp-info-new {
          font-size: 12.5px;
          font-weight: 600;
          color: #1E293B;
          text-align: left;
          line-height: 1.35;
          margin: 0;
          white-space: normal;
          overflow-wrap: break-word;
          word-break: normal;
        }
        .v3-home-page .bm-auth-card {
          max-width: 560px !important;
          width: 100%;
          margin-inline: auto;
          padding: 24px 18px !important;
        }
        .v3-home-page .bm-auth-card .v3-onboarding-heading {
          font-size: 22px !important;
          line-height: 1.2;
        }
        .v3-home-page .bm-auth-card .v3-onboarding-form {
          display: flex;
          flex-direction: column;
          gap: 16px;
          margin: 0;
        }
        .v3-home-page .bm-auth-card .v3-onboarding-form > * {
          margin-top: 0 !important;
          margin-bottom: 0 !important;
        }
        .v3-home-page .bm-auth-card .v3-onboarding-form input,
        .v3-home-page .bm-auth-card .v3-onboarding-form select {
          height: 44px;
          min-height: 44px;
          padding-top: 0 !important;
          padding-bottom: 0 !important;
          line-height: 42px;
          font-size: 14px;
        }
        .v3-home-page .bm-auth-card .v3-onboarding-form button[type="submit"] {
          height: 48px;
          min-height: 48px;
          padding-top: 0 !important;
          padding-bottom: 0 !important;
        }
        @media (min-width: 951px) {
          .v3-home-page .bm-auth-card {
            margin-bottom: 0;
          }
        }
        @media (min-width: 951px) and (max-height: 725px) {
          .v3-home-page .bm-auth-card {
            padding: 18px !important;
          }
          .v3-home-page .bm-auth-card .v3-onboarding-form {
            gap: 12px;
          }
          .v3-home-page .bm-auth-card .v3-onboarding-form input,
          .v3-home-page .bm-auth-card .v3-onboarding-form select {
            height: 42px;
            min-height: 42px;
            line-height: 40px;
          }
          .v3-home-page .bm-auth-card .v3-onboarding-form button[type="submit"] {
            height: 44px;
            min-height: 44px;
          }
        }
        @media (min-width: 951px) {
          .v3-home-page.bm-landing-fit {
            min-height: 100dvh;
          }
          .v3-home-page.bm-landing-fit .bm-welcome-nav {
            padding-left: clamp(14px, 1.5vw, 24px);
            padding-right: clamp(20px, 2.5vw, 44px);
            padding-block: clamp(6px, 1.2vh, 12px);
          }
          .v3-home-page.bm-landing-fit .bm-welcome-main {
            display: flex;
            flex-direction: column;
            justify-content: flex-start;
            align-items: center;
            padding: clamp(8px, 1.6vh, 20px) 24px clamp(12px, 2.2vh, 26px);
            gap: 0;
          }
          .v3-home-page.bm-landing-fit .bm-home-intro {
            padding-left: 0 !important;
            width: 100%;
            align-items: center;
            text-align: center;
            margin-top: clamp(2px, 0.8vh, 10px);
          }
          .v3-home-page.bm-landing-fit .bm-home-intro h1 {
            margin: 0;
            transform: none !important;
            font-size: clamp(34px, min(3.8vw, 6.4vh), 64px);
            line-height: 1.08;
            white-space: nowrap;
            text-align: center;
          }
          .v3-home-page.bm-landing-fit .bm-home-intro p {
            margin: clamp(8px, 1.2vh, 12px) auto 0;
            text-align: center;
            max-width: 820px;
            font-size: clamp(14px, min(1.25vw, 2.2vh), 20px);
            line-height: 1.45;
          }
          .v3-home-page.bm-landing-fit .bm-entry-cards {
            margin: calc(clamp(24px, 4.2vh, 52px) + 44px) auto 0 !important;
            max-width: min(460px, 42vw) !important;
            width: 100%;
            position: relative;
            z-index: 3;
          }
          .v3-home-page.bm-landing-fit .bm-home-features {
            position: static !important;
            transform: none !important;
            margin: 22px auto 0 !important;
            width: min(740px, calc(100% - 32px));
            display: grid !important;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 8px;
            justify-content: center;
            align-items: stretch;
            z-index: 3;
          }
          .v3-home-page.bm-landing-fit .bm-home-features > div {
            display: flex !important;
            flex-direction: row !important;
            align-items: center;
            justify-content: center;
            height: 56px;
            min-height: 52px;
            max-height: 58px;
            padding: 6px 8px;
            gap: 7px;
            border-radius: 999px;
            font-size: clamp(10.5px, 0.78vw, 12.5px);
            line-height: 1.18;
            white-space: normal;
            text-align: left;
            min-width: 0;
          }
          .v3-home-page.bm-landing-fit .bm-home-features svg {
            width: clamp(18px, 1.35vw, 22px);
            height: clamp(18px, 1.35vw, 22px);
            flex-shrink: 0;
          }
          .v3-home-page.bm-landing-fit .bm-welcome-robot {
            top: auto;
            bottom: 0;
            left: clamp(0px, 2.2vw, 44px);
            width: min(22vw, 44vh, 380px);
            transform: none;
          }
          .v3-home-page.bm-landing-fit .bm-greeting-bubble {
            top: auto;
            bottom: min(41vh, 360px);
            left: clamp(24px, 7.5vw, 150px);
          }
          .v3-home-page .bm-form-view {
            padding: clamp(2px, 0.6vh, 8px) 20px clamp(6px, 1vh, 12px);
          }
          .v3-home-page .bm-form-view .bm-home-intro {
            padding-left: 0 !important;
            margin-top: 0;
            text-align: center;
          }
          .v3-home-page .bm-form-view .bm-home-intro h1 {
            margin: 0;
            transform: none !important;
            font-size: clamp(26px, min(2.4vw, 4.1vh), 40px);
            line-height: 1.06;
            text-align: center;
          }
          .v3-home-page .bm-form-view .bm-home-intro p {
            margin: 4px auto 0;
            font-size: clamp(12.5px, min(1vw, 1.75vh), 15.5px);
            line-height: 1.3;
            max-width: 780px;
            text-align: center;
          }
          .v3-home-page .bm-welcome-form-stage {
            padding: clamp(6px, 1vh, 12px) 8px clamp(16px, 3vh, 34px);
          }
          .v3-home-page:not(.bm-landing-fit) .bm-welcome-nav {
            padding-top: clamp(4px, 0.7vh, 8px);
            padding-bottom: clamp(4px, 0.7vh, 8px);
          }
          .v3-home-page:not(.bm-landing-fit) .bm-brand {
            min-height: clamp(36px, 5vh, 50px);
          }
          .v3-home-page:not(.bm-landing-fit) .bm-brand-mark {
            height: clamp(30px, 4.8vh, 46px);
          }
        }
        @media (min-width: 951px) and (max-width: 1440px) {
          .v3-home-page.bm-landing-fit .bm-welcome-robot {
            left: clamp(0px, 1.4vw, 24px);
            width: min(19vw, 40vh, 250px);
          }
          .v3-home-page.bm-landing-fit .bm-greeting-bubble {
            left: clamp(18px, 5vw, 90px);
            bottom: min(37vh, 300px);
            width: clamp(180px, 16vw, 240px);
            font-size: clamp(13px, 1.8vh, 17px);
          }
        }
        @media (min-width: 1450px) and (max-height: 1050px) {
          .v3-home-page .bm-welcome-nav {
            padding-left: 22px;
            padding-right: 44px;
          }
          .v3-home-page .bm-brand::before {
            left: -22px;
            width: 500px;
          }
        }
        @media (max-width: 950px) {
          .v3-home-page.bm-landing-fit .bm-home-intro {
            padding-left: 0 !important;
            padding-right: 0 !important;
            max-width: 100%;
            box-sizing: border-box;
          }
          .v3-home-page.bm-landing-fit .bm-home-intro h1 {
            transform: none !important;
            white-space: normal !important;
            text-align: center;
          }
          .v3-home-page.bm-landing-fit .bm-welcome-robot {
            position: relative !important;
            left: auto !important;
            bottom: auto !important;
            top: auto !important;
            margin: 12px auto 0 !important;
            width: min(160px, 42vw) !important;
            z-index: 2;
          }
          .v3-home-page.bm-landing-fit .bm-greeting-bubble {
            position: relative !important;
            left: auto !important;
            bottom: auto !important;
            top: auto !important;
            margin: 10px auto 0 !important;
            max-width: min(320px, 90vw);
            z-index: 2;
          }
          .v3-home-page.bm-landing-fit .bm-entry-cards {
            margin: 16px auto 0 !important;
            max-width: min(460px, calc(100% - 24px)) !important;
            width: 100% !important;
            box-sizing: border-box;
            position: relative;
            z-index: 3;
          }
          .v3-home-page.bm-landing-fit .bm-home-features {
            display: flex !important;
            flex-wrap: wrap;
            justify-content: center;
            gap: 8px;
            margin: 18px auto 0 !important;
            width: min(100%, 740px);
            padding-inline: 12px;
            box-sizing: border-box;
          }
          .v3-home-page.bm-landing-fit .bm-home-features > div {
            display: flex !important;
            flex-direction: row !important;
            align-items: center;
            justify-content: center;
            min-height: 48px;
            padding: 6px 10px;
            gap: 6px;
            border-radius: 999px;
            text-align: left;
          }
          .v3-home-page .bm-welcome-form-stage {
            padding: 16px 10px 24px;
          }
        }
        @media (max-width: 620px) {
          html, body, .v3-home-page {
            overflow-x: hidden !important;
            max-width: 100% !important;
            width: 100% !important;
          }
          .v3-home-page .bm-brand::before {
            width: 100vw !important;
            max-width: 100% !important;
            left: -10px !important;
          }
          .v3-home-page .bm-welcome-nav {
            padding-left: 10px;
            padding-right: 10px;
            box-sizing: border-box;
            max-width: 100%;
            width: 100%;
            overflow: hidden;
          }
          .v3-home-page .bm-brand {
            padding-right: 8px;
            min-width: 0;
            max-width: 100%;
            font-size: 13px;
          }
          .v3-home-page .bm-welcome-main,
          .v3-home-page .bm-home-intro {
            padding-inline: 12px !important;
            max-width: 100%;
            width: 100%;
            box-sizing: border-box;
          }
          .v3-home-page.bm-landing-fit .bm-home-intro h1 {
            font-size: clamp(24px, 6.5vw, 32px) !important;
            white-space: normal !important;
            word-break: break-word;
            line-height: 1.15;
            max-width: 100%;
          }
          .v3-home-page.bm-landing-fit .bm-home-intro p {
            font-size: 13px !important;
            max-width: 100% !important;
            width: 100% !important;
            box-sizing: border-box;
          }
          .v3-home-page.bm-landing-fit .bm-entry-cards {
            max-width: calc(100% - 24px) !important;
            width: calc(100% - 24px) !important;
            margin-inline: auto !important;
            box-sizing: border-box;
          }
          .v3-home-page .bm-entry-card {
            max-width: 100% !important;
            width: 100% !important;
            min-width: 0 !important;
            box-sizing: border-box;
          }
          .v3-home-page.bm-landing-fit .bm-home-features > div {
            width: calc(50% - 4px);
            min-height: 46px;
            font-size: 11px;
            padding: 6px 8px;
            gap: 6px;
            box-sizing: border-box;
          }
          .v3-home-page.bm-landing-fit .bm-home-features svg {
            width: 18px;
            height: 18px;
          }
          .v3-home-page .bm-auth-card {
            padding: 16px !important;
            max-width: calc(100% - 20px) !important;
            box-sizing: border-box;
          }
          .v3-home-page .bm-otp-info-new {
            white-space: normal;
            font-size: 12.5px;
          }
        }
      `}</style>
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
          <h1>Real Estate Voice AI</h1>
          <p>Speak naturally to discover properties, get project details, explore amenities, and schedule site visits — all through a simple voice conversation.</p>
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
              <div><Building2 size={22} aria-hidden="true" /><span>Project<br/>Information</span></div>
              <div><Layers3 size={22} aria-hidden="true" /><span>Floor Plans<br/>&amp; Pricing</span></div>
              <div><Waves size={22} aria-hidden="true" /><span>Amenities<br/>&amp; Features</span></div>
              <div><CalendarDays size={22} aria-hidden="true" /><span>Site Visit<br/>Scheduling</span></div>
              <div><Globe2 size={22} aria-hidden="true" /><span>English Voice<br/>Assistance</span></div>
            </div>
          </>
        ) : (
          <div className="bm-welcome-form-stage">
            <div className="bm-auth-card mx-auto">
              <button type="button" onClick={() => setViewMode("selection")} className="flex items-center gap-2 text-sm text-slate-600 mb-1.5"><ArrowLeft size={16}/> Back</button>
              <h2 className="v3-onboarding-heading font-bold text-slate-900">Customer Onboarding</h2>
              <p className="text-xs text-slate-600 mt-1 mb-2.5">Enter your details to receive a six-digit email OTP and verify access to the AI property advisor.</p>
              <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-100 mb-2.5" role="tablist" aria-label="Customer onboarding type">
                <button
                  type="button"
                  role="tab"
                  aria-selected={customerMode === "new"}
                  onClick={() => { setCustomerMode("new"); setFormError(null); resetSubmissionId(); }}
                  className={`rounded-lg py-1.5 px-3 text-sm font-semibold transition ${customerMode === "new" ? "bg-white text-sky-700 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
                >
                  New Customer
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={customerMode === "existing"}
                  onClick={() => { setCustomerMode("existing"); setFormError(null); resetSubmissionId(); }}
                  className={`rounded-lg py-1.5 px-3 text-sm font-semibold transition ${customerMode === "existing" ? "bg-white text-sky-700 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
                >
                  Existing Customer
                </button>
              </div>
              {formError && <p role="alert" className="text-sm text-red-700 mb-2">{formError}</p>}
              <form onSubmit={handleCustomerSubmit} className="v3-onboarding-form" noValidate>
                {customerMode === "new" && (
                  <>
                    <label className="block text-sm font-semibold">
                      Name
                      <div className="relative mt-1">
                        <input
                          autoComplete="name"
                          required
                          minLength={2}
                          maxLength={255}
                          value={fullName}
                          onChange={e => { setFullName(e.target.value); resetSubmissionId(); }}
                          className="block w-full border border-slate-300 rounded-lg px-3 pr-10"
                          placeholder="Enter your name"
                        />
                        {isNameValid && (
                          <CheckCircle2 size={18} className="absolute right-3 top-1/2 -translate-y-1/2 text-sky-600" aria-label="Full name format valid" data-valid-tick="fullName" />
                        )}
                      </div>
                    </label>
                    <div className="block text-sm font-semibold">
                      Mobile Number
                      <CountryCodePhoneInput
                        country={phoneCountry}
                        onCountryChange={(next) => { setPhoneCountry(next); resetSubmissionId(); }}
                        nationalNumber={phone}
                        onNationalNumberChange={(val) => { setPhone(val); resetSubmissionId(); }}
                        isValid={isPhoneValid}
                        error={phoneValidation.error}
                        required={true}
                      />
                    </div>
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
                      className="block w-full border border-slate-300 rounded-lg px-3 pr-10"
                      placeholder="Enter your email address"
                    />
                    {isEmailValid && (
                      <CheckCircle2 size={18} className="absolute right-3 top-1/2 -translate-y-1/2 text-sky-600" aria-label="Email format valid" data-valid-tick="email" />
                    )}
                  </div>
                </label>
                {customerMode === "new" ? (
                  <p className="bm-otp-info-new">
                    A 6-digit OTP will be sent to your email. Check your Inbox, Spam or Junk folder. Valid for 4 minutes.
                  </p>
                ) : (
                  <p className="text-xs text-slate-500">
                    Enter your registered email address to receive a 6-digit OTP and sign in.
                  </p>
                )}
                <button
                  type="submit"
                  disabled={!isFormValid || submitting}
                  className={`w-full flex items-center justify-center gap-2 rounded-xl px-4 font-semibold transition ${
                    isFormValid && !submitting
                      ? "bg-sky-700 hover:bg-sky-800 text-white shadow-sm"
                      : "bg-slate-200 text-slate-500 cursor-not-allowed"
                  }`}
                >
                  {submitting ? <Loader2 size={20} className="animate-spin" /> : isFormValid ? <CheckCircle2 size={20} /> : <Mic size={20} />}
                  {submitting ? "Sending OTP…" : "Send OTP"}
                </button>
              </form>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
