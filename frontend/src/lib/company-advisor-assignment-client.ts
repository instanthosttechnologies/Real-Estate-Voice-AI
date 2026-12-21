/** Internal advisor self-assignment. No tenant override or notification delivery. */
export interface AdvisorAssignment {ticket_id:string;state:"unassigned"|"assigned"|"closed";assigned_to_me:boolean;assignee_active:boolean;notification_sent:false}
const pattern=/^COMPANY-HANDOFF-[0-9A-F]{32}$/;
const raw=(process.env.NEXT_PUBLIC_API_URL||"http://localhost:8001/api/v1").replace(/\/+$/,"");
const base=(raw.endsWith("/api/v1")?raw:`${raw}/api/v1`)+"/admin/company-advisor-assignments";
function item(x:unknown):AdvisorAssignment{
 if(!x||typeof x!=="object")throw Error("Invalid advisor assignment.");const v=x as Record<string,unknown>;
 if(typeof v.ticket_id!=="string"||!pattern.test(v.ticket_id)||(v.state!=="unassigned"&&v.state!=="assigned"&&v.state!=="closed")||typeof v.assigned_to_me!=="boolean"||typeof v.assignee_active!=="boolean"||v.notification_sent!==false||(v.assigned_to_me&&!v.assignee_active)||(v.state==="unassigned"&&(v.assigned_to_me||v.assignee_active)))throw Error("Invalid advisor assignment.");
 return {ticket_id:v.ticket_id,state:v.state,assigned_to_me:v.assigned_to_me,assignee_active:v.assignee_active,notification_sent:false};
}
async function call(token:string,path:string,method:"GET"|"POST",signal?:AbortSignal){
 if(!token)throw Error("Sign in again.");const response=await fetch(base+path,{method,headers:{Authorization:`Bearer ${token}`,Accept:"application/json"},signal,cache:"no-store",credentials:"omit",redirect:"error"});
 if(!response.ok)throw Error("Advisor assignment unavailable. Refresh the queue before retrying.");return response.json();
}
export async function listAssignments(token:string,signal?:AbortSignal){const x:unknown=await call(token,"?limit=100","GET",signal);if(!Array.isArray(x)||x.length>100)throw Error("Invalid assignment list.");const rows=x.map(item);if(new Set(rows.map(r=>r.ticket_id)).size!==rows.length)throw Error("Duplicate advisor assignment.");return rows;}
export async function changeAssignment(token:string,ticket:string,action:"assign-to-me"|"close",confirmed:boolean,signal?:AbortSignal){if(!pattern.test(ticket)||confirmed!==true||!(action==="assign-to-me"||action==="close"))throw Error("Explicit confirmation required.");const row=item(await call(token,`/${ticket}/${action}?confirmed=true`,"POST",signal));if(row.ticket_id!==ticket||!row.assigned_to_me||row.state!==(action==="close"?"closed":"assigned"))throw Error("Advisor change not confirmed. Refresh.");return row;}
