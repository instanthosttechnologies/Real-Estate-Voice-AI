"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { getStoredSession, type UserSession } from "@/lib/api";
import { listVisitRequests, createVisitRequest, cancelVisitRequest, confirmVisitReservation, rescheduleVisitReservation, type RescheduleDraft, makeVisitDraft, visitDateBounds, type VisitRequest, type VisitDraft, VisitHttpError } from "@/lib/company-visits-client";

type Operation = {kind: "create"; draft: VisitDraft} | {kind: "cancel"; id: string} | {kind:"confirm"; id:string; date:string; minute:number} | {kind:"reschedule"; id:string; draft:RescheduleDraft; oldStart:string};
export function CompanyVisitQueue({session, staff}: {session: UserSession; staff: boolean}) {
  const [rows, setRows] = useState<VisitRequest[]>([]);
  const [busy, setBusy] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [date, setDate] = useState("");
  const [slotMinute, setSlotMinute] = useState("540");
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [pending, setPending] = useState<Operation | null>(null);
  const [attempted, setAttempted] = useState(false);
  const active = useRef<AbortController | null>(null);
  const invalidated = useRef(false);
  const sameSession = useCallback(() => {
    const current = getStoredSession();
    return !invalidated.current && current?.userId === session.userId && current.role === session.role && current.accessToken === session.accessToken && current.customerId === session.customerId;
  }, [session]);
  const invalidate = useCallback(() => {
    invalidated.current = true;
    active.current?.abort(); active.current = null;
    setRows([]); setLoaded(false); setPending(null); setAttempted(false); setIdentifier(""); setDate("");
    setError(""); setMessage(""); setBusy(false); setInvalid(true);
  }, []);
  const run = useCallback(async (operation?: Operation) => {
    if (active.current || (operation && (staff ? (operation.kind !== "confirm" && operation.kind !== "reschedule") : (operation.kind === "confirm" || operation.kind === "reschedule")))) return;
    if (!sameSession()) { invalidate(); return; }
    const controller = new AbortController(); active.current = controller;
    setBusy(true); setRows([]); setLoaded(false); setError(""); setMessage("");
    let savedMessage = "";
    try {
      if (operation) {
        setAttempted(true);
        const row = operation.kind === "create" ? await createVisitRequest(session.accessToken, operation.draft, controller.signal) :
          operation.kind === "cancel" ? await cancelVisitRequest(session.accessToken, operation.id, controller.signal) :
          operation.kind === "confirm" ? await confirmVisitReservation(session.accessToken, operation.id, operation.date, operation.minute, controller.signal) :
          await rescheduleVisitReservation(session.accessToken, operation.id, operation.draft, controller.signal);
        if (controller.signal.aborted || active.current !== controller) return;
        if (!sameSession()) { invalidate(); return; }
        savedMessage = row.status === "cancelled" ? "Request is cancelled." : row.status === "confirmed" ? `Appointment confirmed for ${row.scheduled_start} (UTC), 30 minutes. No notification sent.` : "Visit request recorded. No appointment is confirmed and no notification was sent.";
        setPending(null); setAttempted(false); setMessage(savedMessage); setRescheduleDate("");
        if (operation.kind === "create") {setIdentifier(""); setDate("");}
      }
      const fresh = await listVisitRequests(session.accessToken, staff, controller.signal);
      if (controller.signal.aborted || active.current !== controller) return;
      if (!sameSession()) { invalidate(); return; }
      setRows(fresh); setLoaded(true);
    } catch (err) {
      if (controller.signal.aborted || active.current !== controller) return;
      if (!sameSession()) { invalidate(); return; }
      const detail = err instanceof Error ? err.message : "Visit request operation unavailable.";
      if (err instanceof VisitHttpError && (err.status === 401 || err.status === 403)) {
        invalidate(); setError(detail); return;
      }
      // For ambiguous outcomes, preserve the exact operation; never issue a new ID automatically.
      setError(savedMessage ? "Operation confirmed, but the queue could not be refreshed. Refresh to see current status." : operation ? `${detail} Refresh the request history; retry only the same operation if needed.` : detail);
    } finally {
      if (active.current === controller) {active.current = null; setBusy(false);}
    }
  }, [sameSession, invalidate, session.accessToken, staff]);
  useEffect(() => {
    invalidated.current = false; void run();
    const check = () => { if (!sameSession()) invalidate(); };
    window.addEventListener("storage", check); window.addEventListener("focus", check);
    return () => {active.current?.abort(); active.current = null; window.removeEventListener("storage", check); window.removeEventListener("focus", check);};
  }, [run, sameSession, invalidate]);
  const bounds = visitDateBounds();
  const prepare = () => {
    if (staff || active.current || !loaded || pending) return;
    if (!sameSession()) {invalidate(); return;}
    try {setPending({kind:"create", draft:makeVisitDraft(identifier,date,crypto.randomUUID())}); setAttempted(false); setError(""); setMessage("");}
    catch (err) {setError(err instanceof Error ? err.message : "Could not prepare the request.");}
  };
  return <section className="mx-auto max-w-6xl px-4 py-8" aria-label={staff ? "Company visit queue" : "My company visit requests"}>
    <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
      <div><Link className="text-sm text-sky-800 underline" href={staff ? (session.role === "super_owner" ? "/super-owner" : "/admin") : "/customer"}>Back to portal</Link>
        <h1 className="text-2xl font-bold text-slate-900">{staff ? "Company visit requests" : "My visit requests"}</h1>
        <p className="text-sm text-slate-600">Latest 100 visible requests. Preferred dates are not allocated appointments until staff confirms a slot.</p></div>
      <button type="button" disabled={busy || invalid} onClick={() => void run()} className="rounded bg-sky-700 px-4 py-2 text-white disabled:opacity-50">Refresh requests</button>
    </div>
    <p className="mb-4 rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-slate-700">No time slot is reserved until authorized staff confirms a 30-minute UTC slot. No external notification is sent.</p>
    {invalid && <p role="alert" className="text-red-700">Access unavailable. Sign in with an authorized company account.</p>}
    {error && <p role="alert" className="mb-3 text-red-700">{error}</p>}
    {message && <p role="status" className="mb-3 text-emerald-800">{message}</p>}
    {busy && <p role="status">Loading requests…</p>}
    {!staff && !invalid && loaded && <form className="mb-5 rounded-xl border bg-white p-4" onSubmit={event => {event.preventDefault(); prepare();}}>
      <h2 className="mb-3 font-semibold">Request a site visit</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm">Exact published property identifier<input required maxLength={255} value={identifier} onChange={e=>setIdentifier(e.target.value)} disabled={busy || !!pending} className="mt-1 block w-full rounded border p-2" /></label>
        <label className="text-sm">Preferred date (UTC calendar)<input type="date" required min={bounds.min} max={bounds.max} value={date} onChange={e=>setDate(e.target.value)} disabled={busy || !!pending} className="mt-1 block w-full rounded border p-2" /></label>
      </div>
      <button type="submit" disabled={busy || !!pending} className="mt-3 rounded bg-sky-700 px-4 py-2 text-white disabled:opacity-50">Review request</button>
    </form>}
    {!invalid && pending && <div className="mb-5 rounded-xl border bg-white p-4" role="group" aria-label="Confirm visit operation">
      <h2 className="font-semibold">{attempted ? "Review last operation" : "Confirm visit operation"}</h2>
      <p className="break-all">{pending.kind === "create" ? `Request a site visit for ${pending.draft.property_identifier} on ${pending.draft.preferred_date}?` : pending.kind === "confirm" ? `Reserve ${pending.date} at ${String(Math.floor(pending.minute/60)).padStart(2,"0")}:${String(pending.minute%60).padStart(2,"0")} UTC for request ${pending.id}?` : pending.kind === "reschedule" ? `Change request ${pending.id} from ${pending.oldStart} to ${pending.draft.slot_date} at ${String(Math.floor(pending.draft.slot_minute/60)).padStart(2,"0")}:${String(pending.draft.slot_minute%60).padStart(2,"0")} UTC? The existing reservation is retained if the change fails.` : `Cancel request ${pending.id}?`}</p>
      {attempted && <p className="text-sm text-slate-600">If the previous outcome is uncertain, refresh first. Retrying uses the same request identifier; do not create another request for the same visit. Leaving this page loses the in-memory retry details.</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" disabled={busy || (attempted && !loaded)} onClick={()=>void run(pending)} className="rounded bg-sky-700 px-4 py-2 text-white disabled:opacity-50">{attempted ? "Retry same operation" : pending.kind === "create" ? "Confirm visit request" : pending.kind === "confirm" ? "Confirm appointment" : pending.kind === "reschedule" ? "Confirm rescheduling" : "Confirm cancellation"}</button>
        {!attempted && <button type="button" disabled={busy} onClick={()=>setPending(null)} className="rounded border px-4 py-2">Back</button>}
        {attempted && <button type="button" disabled={busy || !loaded} onClick={()=>{if(window.confirm("Have you checked your request history? Discarding these retry details does not cancel a saved request.")){setPending(null);setAttempted(false);}}} className="rounded border px-4 py-2">Discard retry details</button>}
      </div>
    </div>}
    {!invalid && loaded && !rows.length && <p>No visit requests found.</p>}
    {!invalid && rows.length > 0 && <div className="overflow-x-auto rounded-xl border bg-white"><table className="w-full text-left text-sm">
      <thead className="bg-slate-100"><tr>{["Request ID", ...(staff ? ["Requester ID"] : []), "Property", "Preferred date", "Status", "Action"].map(label=><th key={label} scope="col" className="p-3">{label}</th>)}</tr></thead>
      <tbody>{rows.map(row=><tr key={row.id} className="border-t"><td className="break-all p-3">{row.id}</td>{staff && <td className="break-all p-3">{row.requester_user_id}</td>}
        <td className="break-all p-3">{row.property_identifier}</td><td className="p-3">{row.preferred_date}</td><td className="p-3">{row.status === "requested" ? "Requested (not confirmed)" : row.status === "confirmed" ? `Confirmed: ${row.scheduled_start} (30 min UTC)` : "Cancelled"}</td>
        {!staff && <td className="p-3">{row.status !== "cancelled" && <button type="button" disabled={busy || !!pending} onClick={()=>{setPending({kind:"cancel",id:row.id});setAttempted(false);setMessage("");}} className="rounded border px-3 py-2 disabled:opacity-50">Cancel request</button>}</td>}
        {staff && <td className="p-3">{row.status === "confirmed" && row.scheduled_start && row.reservation_revision !== null && <div className="flex flex-col gap-2"><label>New date (UTC)<input type="date" min={bounds.min} max={bounds.max} value={rescheduleDate} disabled={busy || !!pending} onChange={e=>setRescheduleDate(e.target.value)} className="block rounded border p-1" /></label><label>New UTC start<select disabled={busy || !!pending} value={slotMinute} onChange={e=>setSlotMinute(e.target.value)} className="block rounded border p-1">{Array.from({length:48},(_,i)=>i*30).map(m=><option key={m} value={m}>{String(Math.floor(m/60)).padStart(2,"0")}:{String(m%60).padStart(2,"0")}</option>)}</select></label><button type="button" disabled={busy || !!pending || !rescheduleDate || rescheduleDate < bounds.min || rescheduleDate > bounds.max} onClick={()=>{if(row.reservation_revision===null || !row.scheduled_start) return;setPending({kind:"reschedule",id:row.id,oldStart:row.scheduled_start,draft:{operation_id:crypto.randomUUID(),expected_revision:row.reservation_revision,slot_date:rescheduleDate,slot_minute:Number(slotMinute),confirmed_reschedule:true}});setAttempted(false);setMessage("");}} className="rounded border px-3 py-2 disabled:opacity-50">Review rescheduling</button></div>}{row.status === "requested" && <div className="flex flex-col gap-2"><label>UTC start<select disabled={busy || !!pending} value={slotMinute} onChange={e=>setSlotMinute(e.target.value)} className="block rounded border p-1">{Array.from({length:48},(_,i)=>i*30).map(m=><option key={m} value={m}>{String(Math.floor(m/60)).padStart(2,"0")}:{String(m%60).padStart(2,"0")}</option>)}</select></label><button type="button" disabled={busy || !!pending} onClick={()=>{setPending({kind:"confirm",id:row.id,date:row.preferred_date,minute:Number(slotMinute)});setAttempted(false);setMessage("");}} className="rounded border px-3 py-2 disabled:opacity-50">Review appointment</button></div>}</td>}
      </tr>)}</tbody></table></div>}
  </section>;
}
