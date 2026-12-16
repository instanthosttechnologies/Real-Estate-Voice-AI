/** Tenant-scoped visit requests and staff-confirmed reservations. */
export interface VisitRequest {
  id: string;
  requester_user_id: string;
  property_identifier: string;
  preferred_date: string;
  status: "requested" | "confirmed" | "cancelled";
  created_at: string;
  cancelled_at: string | null;
  booking_confirmed: boolean;
  scheduled_start: string | null;
  reservation_revision: number | null;
  notification_sent: false;
}
export interface VisitDraft {
  client_request_id: string;
  property_identifier: string;
  preferred_date: string;
  confirmed_request: true;
}
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const base = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1").replace(/\/+$/, "");
const endpoint = `${base.endsWith("/api/v1") ? base : `${base}/api/v1`}/company-visits`;
export function validDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0,10) === value;
}
export function validIdentifier(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && Array.from(value).length <= 255 && value.trim() === value && !new RegExp("[\\p{C}\\p{Zl}\\p{Zp}]", "u").test(value);
}
export function visitDateBounds(now = new Date()): { min: string; max: string } {
  return {min: now.toISOString().slice(0,10), max: new Date(now.getTime() + 180*86400000).toISOString().slice(0,10)};
}
function timestamp(value: unknown): value is string {
  return typeof value === "string" && Number.isFinite(Date.parse(value));
}
function parseVisit(value: unknown): VisitRequest {
  if (!value || typeof value !== "object") throw new Error("Invalid visit response.");
  const v = value as Record<string, unknown>;
  if (typeof v.id !== "string" || !uuid.test(v.id) || typeof v.requester_user_id !== "string" || !uuid.test(v.requester_user_id) ||
      !validIdentifier(v.property_identifier) || !validDate(v.preferred_date) || !timestamp(v.created_at) ||
      (v.status !== "requested" && v.status !== "confirmed" && v.status !== "cancelled") ||
      (v.status !== "cancelled" ? v.cancelled_at !== null : !timestamp(v.cancelled_at)) ||
      v.booking_confirmed !== (v.status === "confirmed") || v.notification_sent !== false ||
      (v.status === "confirmed" ? (typeof v.reservation_revision !== "number" || !Number.isInteger(v.reservation_revision) || v.reservation_revision < 0 || v.reservation_revision > 2147483647) : v.reservation_revision !== null) ||
      (v.status === "confirmed" ? (!timestamp(v.scheduled_start) || !/^\d{4}-\d{2}-\d{2}T\d{2}:(?:00|30):00(?:Z|\+00:00)$/.test(v.scheduled_start)) : v.scheduled_start !== null)) throw new Error("Invalid visit response.");
  return {id: v.id, requester_user_id: v.requester_user_id, property_identifier: v.property_identifier,
    preferred_date: v.preferred_date, status: v.status, created_at: v.created_at,
    cancelled_at: v.cancelled_at as string | null, booking_confirmed: v.booking_confirmed as boolean, scheduled_start: v.scheduled_start as string | null, reservation_revision: v.reservation_revision as number | null, notification_sent: false};
}
export class VisitHttpError extends Error {
  readonly status: number;
  constructor(status: number, message: string) { super(message); Object.setPrototypeOf(this, VisitHttpError.prototype); this.status = status; this.name = "VisitHttpError"; }
}
async function request(token: string, path: string, method: "GET" | "POST", signal?: AbortSignal, body?: VisitDraft | {slot_minute:number; confirmed_appointment:true} | RescheduleDraft | CRMDraft): Promise<unknown> {
  if (!token) throw new Error("Sign in again to access visit requests.");
  const response = await fetch(`${endpoint}${path}`, {
    method, headers: {Authorization: `Bearer ${token}`, Accept: "application/json", ...(body ? {"Content-Type":"application/json"} : {})},
    cache: "no-store", credentials: "omit", redirect: "error", signal,
    ...(body ? {body: JSON.stringify(body)} : {}),
  });
  if (!response.ok) {
    const messages: Record<number,string> = {401:"Session expired. Sign in again.",403:"A verified company customer or company staff account is required for this operation.",404:"Published property or request not found. Check the exact identifier and refresh.",409:"Visit operation unavailable or conflicting. Review current requests and catalogue before retrying.",422:"Request details or confirmation were rejected. Check the exact property identifier and preferred date."};
    throw new VisitHttpError(response.status, messages[response.status] || "Visit service unavailable. Refresh to check current status.");
  }
  return response.json();
}
export async function listVisitRequests(token: string, staff: boolean, signal?: AbortSignal): Promise<VisitRequest[]> {
  const value = await request(token, `${staff ? "/staff" : ""}?limit=100`, "GET", signal);
  if (!Array.isArray(value) || value.length > 100) throw new Error("Invalid visit list.");
  const rows = value.map(parseVisit);
  if (new Set(rows.map(v => v.id)).size !== rows.length) throw new Error("Duplicate visit requests in response.");
  return rows;
}
export function makeVisitDraft(identifier: string, date: string, id: string): VisitDraft {
  const bounds = visitDateBounds();
  if (!uuid.test(id) || !validIdentifier(identifier) || !validDate(date) || date < bounds.min || date > bounds.max) throw new Error("Enter an exact property identifier and a preferred date within 180 days (UTC calendar).");
  return {client_request_id:id, property_identifier:identifier, preferred_date:date, confirmed_request:true};
}
export async function createVisitRequest(token: string, draft: VisitDraft, signal?: AbortSignal): Promise<VisitRequest> {
  // Retry an already submitted draft using the same id, even if its date has since passed.
  if (!uuid.test(draft.client_request_id) || !validIdentifier(draft.property_identifier) || !validDate(draft.preferred_date) || draft.confirmed_request !== true) throw new Error("Invalid visit request.");
  // Rebuild the body so no caller-supplied tenant or identity is forwarded.
  const body: VisitDraft = {client_request_id:draft.client_request_id, property_identifier:draft.property_identifier, preferred_date:draft.preferred_date, confirmed_request:true};
  const row = parseVisit(await request(token,"","POST",signal,body));
  if (row.property_identifier !== body.property_identifier || row.preferred_date !== body.preferred_date) throw new Error("Visit response does not match the request. Refresh before retrying.");
  return row;
}
export async function cancelVisitRequest(token: string, id: string, signal?: AbortSignal): Promise<VisitRequest> {
  if (!uuid.test(id)) throw new Error("Invalid visit request ID.");
  const row = parseVisit(await request(token,`/${encodeURIComponent(id)}/cancel`,"POST",signal));
  if (row.id !== id || row.status !== "cancelled") throw new Error("Cancellation not confirmed. Refresh to check current status.");
  return row;
}

export async function confirmVisitReservation(token: string, id: string, date: string, minute: number, signal?: AbortSignal): Promise<VisitRequest> {
  if (!uuid.test(id) || !validDate(date) || !Number.isInteger(minute) || minute < 0 || minute > 1410 || minute % 30 !== 0) throw new Error("Invalid reservation slot.");
  const row = parseVisit(await request(token, `/staff/${encodeURIComponent(id)}/confirm`, "POST", signal, {slot_minute:minute, confirmed_appointment:true}));
  const expected = Date.parse(`${date}T00:00:00Z`) + minute * 60000;
  if (row.id !== id || row.preferred_date !== date || row.status !== "confirmed" || !row.scheduled_start || Date.parse(row.scheduled_start) !== expected) throw new Error("Reservation not confirmed. Refresh to check current status.");
  return row;
}


export interface RescheduleDraft {
  operation_id: string;
  expected_revision: number;
  slot_date: string;
  slot_minute: number;
  confirmed_reschedule: true;
}
export async function rescheduleVisitReservation(token: string, id: string, draft: RescheduleDraft, signal?: AbortSignal): Promise<VisitRequest> {
  if (!uuid.test(id) || !uuid.test(draft.operation_id) || !Number.isInteger(draft.expected_revision) || draft.expected_revision < 0 || draft.expected_revision > 2147483646 || !validDate(draft.slot_date) || !Number.isInteger(draft.slot_minute) || draft.slot_minute < 0 || draft.slot_minute > 1410 || draft.slot_minute % 30 !== 0 || draft.confirmed_reschedule !== true) throw new Error("Invalid rescheduling details.");
  const body: RescheduleDraft = {operation_id:draft.operation_id, expected_revision:draft.expected_revision, slot_date:draft.slot_date, slot_minute:draft.slot_minute, confirmed_reschedule:true};
  const row = parseVisit(await request(token, `/staff/${encodeURIComponent(id)}/reschedule`, "POST", signal, body));
  const expected = Date.parse(`${body.slot_date}T00:00:00Z`) + body.slot_minute * 60000;
  if (row.id !== id || row.status !== "confirmed" || row.reservation_revision !== body.expected_revision + 1 || !row.scheduled_start || Date.parse(row.scheduled_start) !== expected) throw new Error("Rescheduling not confirmed. Refresh to check current status.");
  return row;
}

/** Staff-only internal CRM workflow; never a booking or contact action. */
export type CRMStage = "new" | "reviewed" | "follow_up" | "closed";
export type CRMNextStage = Exclude<CRMStage,"new">;
export interface CRMItem {visit: VisitRequest; stage: CRMStage; revision: number; updated_at: string | null;}
export interface CRMDraft {operation_id: string; expected_revision: number; stage: CRMNextStage; confirmed_update: true;}
export function crmNextStages(stage: CRMStage): CRMNextStage[] {
  switch(stage) {case "new":return ["reviewed"];case "reviewed":return ["follow_up","closed"];case "follow_up":return ["reviewed","closed"];default:return [];}
}
function parseCRM(value: unknown): CRMItem {
  if (!value || typeof value !== "object") throw new Error("Invalid CRM response.");
  const v = value as Record<string,unknown>;
  if (v.stage !== "new" && v.stage !== "reviewed" && v.stage !== "follow_up" && v.stage !== "closed") throw new Error("Invalid CRM stage.");
  if (typeof v.revision !== "number" || !Number.isInteger(v.revision) || v.revision < 0 || v.revision > 2147483647 || (v.stage === "new" ? v.revision !== 0 || v.updated_at !== null : v.revision < 1 || !timestamp(v.updated_at))) throw new Error("Invalid CRM revision.");
  return {visit:parseVisit(v.visit),stage:v.stage,revision:v.revision,updated_at:v.updated_at as string|null};
}
export async function listVisitCRM(token:string, signal?:AbortSignal):Promise<CRMItem[]> {
  const value = await request(token,"/staff/crm?limit=100","GET",signal);
  if (!Array.isArray(value) || value.length>100) throw new Error("Invalid CRM queue.");
  const rows=value.map(parseCRM);
  if (new Set(rows.map(r=>r.visit.id)).size!==rows.length) throw new Error("Duplicate CRM requests.");
  return rows;
}
export async function updateVisitCRM(token:string,id:string,draft:CRMDraft,signal?:AbortSignal):Promise<CRMItem> {
  if (!uuid.test(id)||!uuid.test(draft.operation_id)||!Number.isInteger(draft.expected_revision)||draft.expected_revision<0||draft.expected_revision>2147483646||!["reviewed","follow_up","closed"].includes(draft.stage)||draft.confirmed_update!==true) throw new Error("Invalid CRM update.");
  const body:CRMDraft={operation_id:draft.operation_id,expected_revision:draft.expected_revision,stage:draft.stage,confirmed_update:true};
  const row=parseCRM(await request(token,`/staff/${id}/crm`,"POST",signal,body));
  if(row.visit.id!==id||row.stage!==body.stage||row.revision!==body.expected_revision+1) throw new Error("CRM update response mismatch. Refresh before retrying.");
  return row;
}
