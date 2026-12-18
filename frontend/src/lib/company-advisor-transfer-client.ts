/** Revision-bound internal supervisor transfers. No tenant selection or external notification. */
const ticketPattern = /^COMPANY-HANDOFF-[0-9A-F]{32}$/;
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const raw = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1").replace(/\/+$/, "");
const base = (raw.endsWith("/api/v1") ? raw : `${raw}/api/v1`) + "/admin/company-advisor-transfer";
export interface TransferDetails {
  ticket_id: string;
  assignee_id: string | null;
  revision: number;
  closed: boolean;
  eligible_staff_ids: string[];
  notification_sent: false;
}
function validUuid(x: unknown): x is string { return typeof x === "string" && uuidPattern.test(x); }
function parse(x: unknown, ticket: string): TransferDetails {
  if (!x || typeof x !== "object") throw Error("Invalid transfer details.");
  const v = x as Record<string, unknown>;
  if (v.ticket_id !== ticket || !(v.assignee_id === null || validUuid(v.assignee_id)) ||
      typeof v.revision !== "number" || !Number.isInteger(v.revision) || v.revision < 0 || v.revision > 16 ||
      typeof v.closed !== "boolean" || v.notification_sent !== false ||
      !Array.isArray(v.eligible_staff_ids) || v.eligible_staff_ids.length > 100 ||
      !v.eligible_staff_ids.every(validUuid) || new Set(v.eligible_staff_ids).size !== v.eligible_staff_ids.length ||
      (v.assignee_id !== null && v.eligible_staff_ids.includes(v.assignee_id)) || ((v.closed || v.revision > 0) && v.assignee_id === null)) {
    throw Error("Invalid transfer details.");
  }
  return {ticket_id:ticket,assignee_id:v.assignee_id,revision:v.revision,closed:v.closed,eligible_staff_ids:v.eligible_staff_ids,notification_sent:false};
}
async function request(token: string, ticket: string, body?: object, signal?: AbortSignal) {
  if (!token || !ticketPattern.test(ticket)) throw Error("Invalid transfer request.");
  const response = await fetch(`${base}/${ticket}`, {method:body ? "POST" : "GET", headers:{Authorization:`Bearer ${token}`,Accept:"application/json",...(body ? {"Content-Type":"application/json"} : {})},body:body ? JSON.stringify(body) : undefined,signal,cache:"no-store",credentials:"omit",redirect:"error"});
  if (!response.ok) throw Error("Advisor transfer unavailable. Refresh the queue before retrying.");
  return parse(await response.json(),ticket);
}
export async function getTransferDetails(token: string,ticket: string,signal?: AbortSignal) { return request(token,ticket,undefined,signal); }
export async function reassignAdvisor(token: string, details: TransferDetails, target: string, confirmed: boolean, signal?: AbortSignal) {
  if (!details || !ticketPattern.test(details.ticket_id)) throw Error("Invalid transfer request.");
  const d = parse(details, details.ticket_id);
  if (confirmed !== true || d.closed || !d.assignee_id || d.revision >= 16 || !validUuid(target) || !d.eligible_staff_ids.includes(target)) throw Error("Explicit eligible transfer confirmation required.");
  const result = await request(token,d.ticket_id,{target_staff_id:target,expected_revision:d.revision,confirmed_transfer:true},signal);
  if (result.assignee_id !== target || result.revision !== d.revision + 1 || result.closed) throw Error("Transfer not confirmed. Refresh the queue.");
  return result;
}
