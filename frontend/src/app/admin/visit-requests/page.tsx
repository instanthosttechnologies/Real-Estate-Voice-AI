"use client";
import Link from "next/link";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { CompanyVisitQueue } from "@/components/CompanyVisitQueue";
import { useAuth } from "@/lib/auth-context";
export default function StaffVisitRequestsPage() {
  const {session} = useAuth();
  return <ProtectedRoute allowedRoles={["admin", "super_owner"]}>
    {session && <><div className="mx-auto max-w-6xl px-4 pt-4"><Link href="/admin/visit-crm" className="text-sky-800 underline">Visit follow-up queue</Link></div><CompanyVisitQueue key={`${session.userId}:${session.role}:${session.accessToken}`} session={session} staff={true} /></>}
  </ProtectedRoute>;
}
