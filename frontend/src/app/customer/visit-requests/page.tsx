"use client";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { CompanyVisitQueue } from "@/components/CompanyVisitQueue";
import { useAuth } from "@/lib/auth-context";
export default function CustomerVisitRequestsPage() {
  const {session} = useAuth();
  return <ProtectedRoute allowedRoles={["customer"]}>
    {session && <CompanyVisitQueue key={`${session.userId}:${session.customerId}:${session.role}:${session.accessToken}`} session={session} staff={false} />}
  </ProtectedRoute>;
}
