"use client";
import {ProtectedRoute} from '@/components/ProtectedRoute';
import {useAuth} from '@/lib/auth-context';
import {CatalogueHierarchy} from '@/components/CatalogueHierarchy';
export default function CataloguePage(){const {session}=useAuth();return <ProtectedRoute allowedRoles={['customer']}>{session&&<CatalogueHierarchy key={`${session.userId}:${session.customerId}:${session.accessToken}`} session={session}/>}</ProtectedRoute>;}
