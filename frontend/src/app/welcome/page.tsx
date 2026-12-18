"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { ArrowRight, Sparkles } from "lucide-react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { MiniRobotGuide } from "@/components/MiniRobotGuide";
import { useAuth } from "@/lib/auth-context";

const WELCOME_SPEECH =
  "Welcome to Brainmagic Real Estate Voice AI! I'm here to guide you. Come, let's explore your dream property.";

export default function WelcomeOnboardingPage() {
  const { session } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (session?.role === "customer" && session.isVerified && session.isReturningCustomer) {
      router.replace("/customer?guide=1");
    }
  }, [session, router]);

  return (
    <ProtectedRoute allowedRoles={["customer", "super_owner"]}>
      <div className="bm-estate-world min-h-screen flex flex-col">
        <header className="bm-welcome-nav">
          <Link href="/welcome" className="bm-brand" aria-label="Brainmagic Real Estate Voice AI">
            <Image src="/brainmagic-logo.png" alt="Brainmagic logo" width={37} height={58} priority className="bm-brand-mark" />
            <span>Brainmagic Real Estate Voice AI</span>
          </Link>
        </header>

        <main className="flex-1 flex items-center justify-center px-4 py-6">
          <div className="bm-auth-card w-full max-w-xl mx-auto p-6 sm:p-10 text-center flex flex-col items-center">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-sky-100 px-3 py-1 text-xs font-bold uppercase tracking-wider text-sky-800 mb-4">
              <Sparkles size={14} aria-hidden="true" />
              Verified Customer Welcome
            </span>

            <MiniRobotGuide message={WELCOME_SPEECH} autoSpeak={true} className="mb-5" />

            <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 text-center">
              Welcome to Brainmagic Real Estate Voice AI!
            </h1>

            <p className="mt-2 text-sm text-slate-600 max-w-md text-center">
              Your account is verified. Next, we&apos;ll show you how to start your voice conversation with our property assistant.
            </p>

            <button
              type="button"
              onClick={() => router.push("/customer?guide=1")}
              className="mt-6 inline-flex items-center justify-center gap-2 rounded-full bg-sky-700 hover:bg-sky-800 text-white font-bold px-8 py-3.5 text-base shadow-lg shadow-sky-700/25 transition-all active:scale-95"
            >
              <span>Let&apos;s Get Started</span>
              <ArrowRight size={18} aria-hidden="true" />
            </button>
          </div>
        </main>
      </div>
    </ProtectedRoute>
  );
}
