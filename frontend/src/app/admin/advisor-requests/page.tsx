"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { useAuth } from "@/lib/auth-context";
import { getStoredSession, type UserSession } from "@/lib/api";
import { listAdvisorRequests, acknowledgeAdvisorRequest, type AdvisorTicket } from "@/lib/company-advisor-client";

import {listAssignments,changeAssignment,type AdvisorAssignment} from "@/lib/company-advisor-assignment-client";

function AdvisorQueue({ session }: { session: UserSession }) {
  const [rows, setRows] = useState<AdvisorTicket[]>([]);
  const [assignments,setAssignments]=useState<AdvisorAssignment[]>([]);
  const [operation,setOperation]=useState<"ack"|"assign-to-me"|"close">("ack");
  const [busy, setBusy] = useState(true);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const active = useRef<AbortController | null>(null);
  const invalidated = useRef(false);

  const sameSession = useCallback(() => {
    const stored = getStoredSession();
    return !invalidated.current && stored?.userId === session.userId &&
      stored.role === session.role && stored.accessToken === session.accessToken;
  }, [session]);

  const invalidate = useCallback(() => {
    invalidated.current = true;
    active.current?.abort();
    active.current = null;
    setRows([]); setAssignments([]); setConfirmId(null); setMessage(""); setLoaded(false);
    setBusy(false); setInvalid(true);
  }, []);

  const run = useCallback(async (id?: string, action: "ack"|"assign-to-me"|"close"="ack") => {
    if (active.current) return;
    if (!sameSession()) { invalidate(); return; }
    const controller = new AbortController();
    active.current = controller;
    setBusy(true); setError(""); setMessage(""); setConfirmId(null);
    // Remove stale rows on every server operation; never optimistically update.
    setRows([]); setAssignments([]); setLoaded(false);
    let acknowledged = false;
    try {
      if (id) {
        if(action==="ack")await acknowledgeAdvisorRequest(session.accessToken, id, controller.signal);
        else await changeAssignment(session.accessToken,id,action,true,controller.signal);
        acknowledged = true;
        if (!sameSession()) { invalidate(); return; }
      }
      const fresh = await listAdvisorRequests(session.accessToken, controller.signal);
      const assigned = await listAssignments(session.accessToken,controller.signal);
      if (controller.signal.aborted || active.current !== controller) return;
      if (!sameSession()) { invalidate(); return; }
      setRows(fresh); setAssignments(assigned); setLoaded(true);
      if (acknowledged) setMessage(action==="ack"?"Acknowledgement recorded internally. No external notification was sent.":"Internal advisor change recorded. No external notification was sent.");
    } catch (err) {
      if (controller.signal.aborted || active.current !== controller) return;
      if (!sameSession()) { invalidate(); return; }
      setError(acknowledged ? "Acknowledgement was confirmed, but the queue could not be refreshed. Refresh to see current status." :
        (err instanceof Error ? err.message : "Request failed. Refresh to verify current status."));
    } finally {
      if (active.current === controller) { active.current = null; setBusy(false); }
    }
  }, [sameSession, invalidate, session.accessToken]);

  useEffect(() => {
    invalidated.current = false;
    void run();
    const check = () => { if (!sameSession()) invalidate(); };
    window.addEventListener("storage", check);
    window.addEventListener("focus", check);
    return () => {
      active.current?.abort(); active.current = null;
      window.removeEventListener("storage", check);
      window.removeEventListener("focus", check);
    };
  }, [run, sameSession, invalidate]);

  return (
    <section className="mx-auto max-w-6xl px-4 py-8" aria-label="Company advisor requests">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-5">
        <div><h1 className="text-2xl font-bold text-slate-900">Advisor requests</h1>
          <p className="text-sm text-slate-600">Latest 100 visible requests for your current company account.</p></div>
        <button type="button" disabled={busy || invalid} onClick={() => void run()}
          className="rounded-lg bg-sky-700 px-4 py-2 text-white disabled:opacity-50">Refresh queue</button>
      </div>
      <p className="mb-4 rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-slate-700">Acknowledgement, self-assignment and closure are internal actions only. They do not send an email, confirm customer contact or guarantee a callback.</p>
      {invalid && <p role="alert" className="text-red-700">Session changed. Sign in again before viewing advisor requests.</p>}
      {error && <p role="alert" className="mb-4 text-red-700">{error}</p>}
      {message && <p role="status" className="mb-4 text-emerald-800">{message}</p>}
      {busy && <p role="status">Loading advisor requests…</p>}
      {!invalid && loaded && !rows.length && <p>No advisor requests found for this company.</p>}
      {!invalid && rows.length > 0 && <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-100"><tr>{["Ticket", "Requested at", "Requester ID", "Status", "Assignment", "Notification", "Action"].map(label => <th scope="col" className="p-3" key={label}>{label}</th>)}</tr></thead>
          <tbody>{rows.map(row => {const assignment=assignments.find(a=>a.ticket_id===row.ticket_id);return <tr className="border-t border-slate-200" key={row.ticket_id}>
            <td className="break-all p-3">{row.ticket_id}</td>
            <td className="p-3"><time dateTime={row.recorded_at}>{new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(row.recorded_at) ? row.recorded_at : `${row.recorded_at}Z`).toLocaleString()}</time></td>
            <td className="break-all p-3">{row.requester_user_id}</td>
            <td className="p-3 font-medium">{row.status === "recorded" ? "Recorded" : "Acknowledged"}</td>
            <td className="p-3">{assignment?.state==="assigned"?(assignment.assignee_active?(assignment.assigned_to_me?"Assigned to me":"Assigned to staff"):"Assigned — staff inactive"):assignment?.state==="closed"?"Closed":assignment?.state==="unassigned"?"Unassigned":"Refresh required"}</td>
            <td className="p-3">Not sent</td>
            <td className="p-3">{row.status === "recorded" && <button type="button" disabled={busy} onClick={() => {setOperation("ack");setConfirmId(row.ticket_id);}} className="rounded border border-sky-600 px-3 py-2 text-sky-800">Acknowledge</button>}{row.status==="acknowledged"&&assignment?.state==="unassigned"&&<button type="button" disabled={busy} onClick={()=>{setOperation("assign-to-me");setConfirmId(row.ticket_id);}} className="rounded border px-3 py-2">Assign to me</button>}{assignment?.state==="assigned"&&assignment.assigned_to_me&&<button type="button" disabled={busy} onClick={()=>{setOperation("close");setConfirmId(row.ticket_id);}} className="rounded border px-3 py-2">Close request</button>}</td>
          </tr>;})}</tbody>
        </table>
      </div>}
      {confirmId && !invalid && <div role="group" aria-label="Confirm internal acknowledgement" className="mt-4 rounded-xl border border-slate-300 bg-white p-4">
        <p className="break-all">Record internal {operation==="ack"?"acknowledgement":operation==="assign-to-me"?"self-assignment":"closure"} for {confirmId}?</p>
        <div className="mt-3 flex gap-3">
          <button type="button" className="rounded bg-sky-700 px-4 py-2 text-white" disabled={busy} onClick={() => void run(confirmId,operation)}>{operation==="ack"?"Confirm acknowledgement":operation==="assign-to-me"?"Confirm assignment":"Confirm closure"}</button>
          <button type="button" className="rounded border px-4 py-2" onClick={() => setConfirmId(null)}>Cancel</button>
        </div>
      </div>}
    </section>
  );
}

export default function AdvisorRequestsPage() {
  const {session} = useAuth();
  return <ProtectedRoute allowedRoles={["admin", "super_owner"]}>
    {session && <AdvisorQueue key={`${session.userId}:${session.role}:${session.accessToken}`} session={session} />}
  </ProtectedRoute>;
}
