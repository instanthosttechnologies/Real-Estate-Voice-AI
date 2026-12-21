"use client";
import {ProtectedRoute} from "@/components/ProtectedRoute";
import {useAuth} from "@/lib/auth-context";
import {SearchMemory} from "@/components/SearchMemory";
export default function SearchMemoryPage(){const {session}=useAuth();return <ProtectedRoute allowedRoles={["customer"]}>{session&&<SearchMemory key={`${session.userId}:${session.customerId}:${session.accessToken}`} session={session}/>}</ProtectedRoute>;}
