"use client";
import {useEffect,useState} from "react";
import {usePathname} from "next/navigation";
import {useAuth} from "@/lib/auth-context";
import {getStoredSession} from "@/lib/api";
import {validProperty} from "@/lib/company-gallery-client";
import {CompanyGallery} from "@/components/CompanyGallery";

/** Separate authenticated gallery, not the legacy platform renderer. */
export function VoiceCompanyGallery(){
 const {session}=useAuth();const path=usePathname();
 const [selection,setSelection]=useState<{property:string;revision:number;token:string}|null>(null);
 useEffect(()=>{
  setSelection(null);
  if(!session||session.role!=="customer"||path!=="/customer")return;
  const clear=()=>setSelection(null);
  const check=()=>{const saved=getStoredSession();if(saved?.accessToken!==session.accessToken||saved.userId!==session.userId)clear();};
  const show=(event:Event)=>{const value=(event as CustomEvent).detail?.property_identifier;const saved=getStoredSession();
   if(saved?.accessToken!==session.accessToken||saved.userId!==session.userId||typeof value!=="string"||!validProperty(value))return;
   setSelection(old=>({property:value,revision:(old?.revision||0)+1,token:session.accessToken}));};
  window.addEventListener("brainmagic-company-gallery",show);window.addEventListener("brainmagic-company-gallery-clear",clear);
  window.addEventListener("storage",check);window.addEventListener("focus",check);
  return()=>{window.removeEventListener("brainmagic-company-gallery",show);window.removeEventListener("brainmagic-company-gallery-clear",clear);window.removeEventListener("storage",check);window.removeEventListener("focus",check);};
 },[session,path]);
 if(!session||session.role!=="customer"||path!=="/customer"||!selection||selection.token!==session.accessToken)return null;
 return <section aria-label="Voice requested property gallery" className="mx-auto max-w-6xl px-4 py-3"><button className="rounded border px-3 py-2" type="button" onClick={()=>setSelection(null)}>Close voice gallery</button><CompanyGallery key={`${session.userId}:${session.accessToken}:${selection.property}:${selection.revision}`} session={session} staff={false} initialProperty={selection.property}/></section>;
}
