/** Company advisor queue: no tenant override, no automatic mutation retry. */
export interface AdvisorTicket {
  ticket_id: string;
  recorded_at: string;
  requester_user_id: string;
  status: "recorded" | "acknowledged";
  notification_sent: false;
}

const ticketPattern = /^COMPANY-HANDOFF-[0-9A-F]{32}$/;
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const rawBase = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1";
const base = rawBase.replace(/\/+$/, "");
const apiBase = base.endsWith("/api/v1") ? base : `${base}/api/v1`;

function ticket(value: unknown): AdvisorTicket {
  if (!value || typeof value !== "object") throw new Error("Invalid advisor response.");
  const v = value as Record<string, unknown>;
  if (typeof v.ticket_id !== "string" || !ticketPattern.test(v.ticket_id) ||
      typeof v.requester_user_id !== "string" || !uuidPattern.test(v.requester_user_id) ||
      typeof v.recorded_at !== "string" || !Number.isFinite(Date.parse(v.recorded_at)) ||
      (v.status !== "recorded" && v.status !== "acknowledged") || v.notification_sent !== false) {
    throw new Error("Invalid advisor response.");
  }
  return {ticket_id: v.ticket_id, recorded_at: v.recorded_at, requester_user_id: v.requester_user_id,
    status: v.status, notification_sent: false};
}

async function request(token: string, path: string, method: "GET" | "POST", signal?: AbortSignal): Promise<unknown> {
  if (!token) throw new Error("Sign in again to access advisor requests.");
  const response = await fetch(`${apiBase}/admin/company-advisor-requests${path}`, {
    method, headers: {Authorization: `Bearer ${token}`, Accept: "application/json"},
    cache: "no-store", credentials: "omit", redirect: "error", signal,
  });
  if (response.status === 401) throw new Error("Session expired. Sign in again.");
  if (response.status === 403) throw new Error("A company-scoped staff account is required.");
  if (response.status === 404) throw new Error("Advisor request is no longer available. Refresh the queue.");
  if (response.status === 409) throw new Error("Acknowledgement unavailable (dry-run or conflict). Refresh before trying again.");
  if (!response.ok) throw new Error("Advisor service unavailable. Refresh to verify current status.");
  return response.json();
}

export async function listAdvisorRequests(token: string, signal?: AbortSignal): Promise<AdvisorTicket[]> {
  const value = await request(token, "?limit=100", "GET", signal);
  if (!Array.isArray(value) || value.length > 100) throw new Error("Invalid advisor list.");
  const rows = value.map(ticket);
  if (new Set(rows.map(row => row.ticket_id)).size !== rows.length) throw new Error("Duplicate advisor tickets in response.");
  return rows;
}

export async function acknowledgeAdvisorRequest(token: string, ticketId: string, signal?: AbortSignal): Promise<AdvisorTicket> {
  if (!ticketPattern.test(ticketId)) throw new Error("Invalid advisor ticket.");
  const row = ticket(await request(token, `/${encodeURIComponent(ticketId)}/acknowledge`, "POST", signal));
  if (row.ticket_id !== ticketId || row.status !== "acknowledged") throw new Error("Acknowledgement not confirmed. Refresh the queue.");
  return row;
}
