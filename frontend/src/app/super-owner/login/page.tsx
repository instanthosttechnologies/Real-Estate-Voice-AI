"use client";

import { PortalLoginView } from "@/components/PortalLoginView";

export default function SuperOwnerLoginPage() {
  return (
    <PortalLoginView
      portalRole="super_owner"
      title="Super Owner Portal"
      subtitle="Master-tier login with password and 6-digit email OTP verification."
    />
  );
}
