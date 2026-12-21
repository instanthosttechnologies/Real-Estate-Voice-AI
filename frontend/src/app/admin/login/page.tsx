"use client";

import { PortalLoginView } from "@/components/PortalLoginView";

export default function AdminLoginPage() {
  return (
    <PortalLoginView
      portalRole="admin"
      title="Admin Portal"
      subtitle="Sign in with your authorized Brainmagic Administrator credentials."
    />
  );
}
