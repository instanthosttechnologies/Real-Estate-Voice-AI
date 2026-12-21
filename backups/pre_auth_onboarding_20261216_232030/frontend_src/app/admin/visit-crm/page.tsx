"use client";
import { useCallback,useEffect,useRef,useState } from "react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { useAuth } from "@/lib/auth-context";
import { getStoredSession, type UserSession } from "@/lib/api";
import { listVisitCRM,updateVisitCRM,crmNextStages,type CRMItem,type CRMDraft,type CRMStage } from "@/lib/company-visits-client";
const labels:Record<CRMStage,string>={new:"New",reviewed:"Reviewed",follow_up:"Follow-up needed",closed:"Closed"};
function CRMQueue({session}:{session:UserSession}) {
  const [rows,setRows]=useState<CRMItem[]>([]);
  const [busy,setBusy]=useState(true);
  const [invalid,setInvalid]=useState(false);
  const [error,setError]=useState("");
  const [message,setMessage]=useState("");
  const [loaded,setLoaded]=useState(false);
  const [pending,setPending]=useState<{id:string;draft:CRMDraft}|null>(null);
  const active=useRef<AbortController|null>(null);
  const invalidated=useRef(false);
  const sameSession=useCallback(()=>{const stored=getStoredSession();return !invalidated.current&&stored?.userId===session.userId&&stored.role===session.role&&stored.accessToken===session.accessToken;},[session]);
  const invalidate=useCallback(()=>{invalidated.current=true;active.current?.abort();active.current=null;setRows([]);setPending(null);setLoaded(false);setMessage("");setBusy(false);setInvalid(true);},[]);
  const run=useCallback(async (change?:{id:string;draft:CRMDraft})=>{
    if(active.current)return;
    if(!sameSession()){invalidate();return;}
    const controller=new AbortController();active.current=controller;setBusy(true);setError("");setMessage("");setRows([]);setLoaded(false);setPending(null);
    let saved=false;
    try{
      if(change){await updateVisitCRM(session.accessToken,change.id,change.draft,controller.signal);saved=true;if(!sameSession()){invalidate();return;}}
      const fresh=await listVisitCRM(session.accessToken,controller.signal);
      if(controller.signal.aborted||active.current!==controller)return;
      if(!sameSession()){invalidate();return;}
      setRows(fresh);setLoaded(true);if(saved)setMessage("Internal CRM stage updated. No notification or appointment change was made.");
    }catch(err){if(controller.signal.aborted||active.current!==controller)return;if(!sameSession()){invalidate();return;}setError(saved?"Update saved, but refresh failed. Refresh to see current state.":err instanceof Error?err.message:"CRM request failed. Refresh before retrying.");}
    finally{if(active.current===controller){active.current=null;setBusy(false);}}
  },[sameSession,invalidate,session.accessToken]);
  useEffect(()=>{invalidated.current=false;void run();const check=()=>{if(!sameSession())invalidate();};window.addEventListener("storage",check);window.addEventListener("focus",check);return()=>{active.current?.abort();active.current=null;window.removeEventListener("storage",check);window.removeEventListener("focus",check);};},[run,sameSession,invalidate]);
  return <section className="mx-auto max-w-6xl px-4 py-8" aria-label="Company visit CRM">
    <div className="flex flex-wrap items-center justify-between gap-4 mb-5"><div><h1 className="text-2xl font-bold text-slate-900">Visit follow-up queue</h1><p className="text-sm text-slate-600">Latest 100 visible visit requests for this company.</p></div><button type="button" disabled={busy||invalid} onClick={()=>void run()} className="rounded bg-sky-700 px-4 py-2 text-white disabled:opacity-50">Refresh queue</button></div>
    <p className="mb-4 rounded border bg-sky-50 p-3 text-sm">These are internal tracking stages only. Follow-up does not send a message or authorize contact. Closing an item does not cancel an appointment or record a sale.</p>
    {invalid&&<p role="alert">Session changed. Sign in again.</p>}{error&&<p role="alert" className="text-red-700">{error}</p>}{message&&<p role="status">{message}</p>}{busy&&<p role="status">Loading visit follow-up queue…</p>}
    {!invalid&&loaded&&!rows.length&&<p>No visit requests found.</p>}
    {!invalid&&rows.length>0&&<div className="overflow-x-auto rounded border bg-white"><table className="w-full text-left text-sm"><thead className="bg-slate-100"><tr>{["Request ID","Property","Visit status","CRM stage","Action"].map(t=><th key={t} scope="col" className="p-3">{t}</th>)}</tr></thead><tbody>{rows.map(row=><tr key={row.visit.id} className="border-t"><td className="break-all p-3">{row.visit.id}</td><td className="break-all p-3">{row.visit.property_identifier}</td><td className="p-3">{row.visit.status}</td><td className="p-3">{labels[row.stage]}</td><td className="p-3">{crmNextStages(row.stage).map(stage=><button key={stage} type="button" disabled={busy||!!pending} onClick={()=>{setPending({id:row.visit.id,draft:{operation_id:crypto.randomUUID(),expected_revision:row.revision,stage,confirmed_update:true}});setError("");setMessage("");}} className="mr-2 mb-2 rounded border px-3 py-2 disabled:opacity-50">{labels[stage]}</button>)}</td></tr>)}</tbody></table></div>}
    {pending&&!invalid&&<div role="group" aria-label="Confirm CRM stage" className="mt-4 rounded border p-4"><p className="break-all">Set {pending.id} to {labels[pending.draft.stage]}?</p><button type="button" disabled={busy} onClick={()=>void run(pending)} className="mr-3 rounded bg-sky-700 px-4 py-2 text-white">Confirm internal update</button><button type="button" onClick={()=>setPending(null)} className="rounded border px-4 py-2">Cancel</button></div>}
  </section>;
}
export default function VisitCRMPage(){const {session}=useAuth();return <ProtectedRoute allowedRoles={["admin","super_owner"]}>{session&&<CRMQueue key={`${session.userId}:${session.role}:${session.accessToken}`} session={session}/>}</ProtectedRoute>;}
