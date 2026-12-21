"use client";
import {ProtectedRoute} from "@/components/ProtectedRoute";
import {CompanyGallery} from "@/components/CompanyGallery";
import {useAuth} from "@/lib/auth-context";
export default function PropertyGalleryPage(){const {session}=useAuth();return <ProtectedRoute allowedRoles={["admin","super_owner"]}>{session&&<CompanyGallery key={`${session.userId}:${session.customerId}:${session.role}:${session.accessToken}`} session={session} staff={true}/>}</ProtectedRoute>;}
