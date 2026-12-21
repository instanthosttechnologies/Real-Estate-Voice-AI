"use client";

import React from "react";
import Link from "next/link";
import Image from "next/image";
import { LogOut, UserRound } from "lucide-react";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";

export function Navbar() {
  const { session, logout } = useAuth();
  const pathname = usePathname();
  // The public welcome and OTP steps draw their own reference-matched header.
  // Keep the unverified customer's one-time-code flow unobscured.
  if (!session || pathname === "/" || (session.role === "customer" && pathname !== "/customer")) return null;

  const label = {
    customer: "Customer Portal",
    admin: "Admin Portal",
    super_owner: "Platform Super Owner",
  }[session.role];
  const isVoicePage = pathname === "/customer";

  return (
    <header className={`bm-navbar ${isVoicePage ? "bm-navbar-voice" : ""}`}>
      <div className="bm-navbar-shell">
        <Link href={session.role === "customer" ? "/customer" : session.role === "super_owner" ? "/super-owner" : "/admin"} className="bm-navbar-brand">
          <Image src="/brainmagic-logo.png" alt="Brainmagic" width={34} height={58} className="bm-navbar-logo" priority />
          <span>Brainmagic Real Estate Voice AI</span>
        </Link>
        <div className="bm-navbar-actions">
          {(session.role === "admin" || session.role === "super_owner") && (
            <>
              <Link href="/admin/calendar" className="bm-navbar-calendar">Calendar</Link>
              <Link href="/admin/advisor-requests" className="bm-navbar-calendar">Advisor requests</Link>
              <Link href="/admin/visit-requests" className="bm-navbar-calendar">Visit requests</Link>
              <Link href="/admin/property-gallery" className="bm-navbar-calendar">Property gallery</Link>
            </>
          )}
          <span className="bm-navbar-role"><UserRound size={18} aria-hidden="true" />{label}</span>
          <span className="bm-navbar-user"><UserRound size={18} aria-hidden="true" /><span>{session.email}</span></span>
          <button type="button" onClick={() => logout()} className="bm-navbar-logout" title="Log out">
            <LogOut size={19} aria-hidden="true" /><span>Logout</span>
          </button>
        </div>
      </div>
    </header>
  );
}
