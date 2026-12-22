"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import { ProtectedRoute } from "@/components/ProtectedRoute";

export default function WelcomeOnboardingPage() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/customer?guide=1");
  }, [router]);

  return (
    <ProtectedRoute allowedRoles={["customer", "super_owner"]}>
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <p className="text-sm font-medium text-slate-500">Redirecting to your property assistant...</p>
      </div>
    </ProtectedRoute>
  );
}
