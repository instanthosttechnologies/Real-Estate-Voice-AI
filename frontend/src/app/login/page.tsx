"use client";
import React, { useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
export default function LoginPage() {
  const {login}=useAuth(); const [email,setEmail]=useState(""); const [password,setPassword]=useState(""); const [error,setError]=useState(""); const [busy,setBusy]=useState(false);
  return <div className="min-h-[75vh] grid place-items-center p-4"><form className="w-full max-w-md bg-white rounded-2xl shadow-lg p-8 space-y-4" onSubmit={async e=>{e.preventDefault();if(busy)return;setBusy(true);setError("");try{await login(email,password,true)}catch(err:any){setError(err?.message||"Sign in failed.")}finally{setBusy(false)}}}>
  <Link href="/" className="text-sky-700 text-sm">Back to Customer Onboarding</Link><h1 className="text-2xl font-bold">Administrator Sign In</h1>{error&&<p role="alert" className="text-red-700">{error}</p>}
  <label className="block">Email<input type="email" required autoComplete="username" value={email} onChange={e=>setEmail(e.target.value)} className="block w-full border rounded-lg p-3"/></label><label className="block">Password<input type="password" required autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} className="block w-full border rounded-lg p-3"/></label><button disabled={busy} className="bg-sky-700 text-white w-full rounded-lg p-3 font-bold">{busy?"Signing in…":"Sign in as Administrator"}</button></form></div>;
}
