import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { listAdvisorRequests, acknowledgeAdvisorRequest } from "../src/lib/company-advisor-client.ts";

const id = "COMPANY-HANDOFF-" + "A".repeat(32);
const other = "COMPANY-HANDOFF-" + "B".repeat(32);
const ticket = {ticket_id:id, recorded_at:"2026-12-15T12:00:00Z", requester_user_id:"12345678-1234-1234-1234-123456789abc", status:"recorded", notification_sent:false};
const ack = {...ticket,status:"acknowledged"};
let calls = [];
const originalFetch = globalThis.fetch;
function reply(value, status=200) {
  calls=[];
  globalThis.fetch=async (url, options) => {calls.push({url, options}); return new Response(JSON.stringify(value),{status});};
}
let count=0;
async function test(name, fn) {await fn(); count++; console.log(`[PASS] ${name}`);}
try {
  await test("Scoped GET uses explicit bearer, no tenant override or cache", async()=>{
    reply([{...ticket, unapproved_private_field:"hidden"}]);
    const controller = new AbortController();
    assert.deepEqual(await listAdvisorRequests("synthetic-token",controller.signal),[ticket]);
    assert.equal(calls.length,1); const {url,options}=calls[0];
    assert.ok(url.endsWith("/admin/company-advisor-requests?limit=100"));
    assert.equal(options.headers.Authorization,"Bearer synthetic-token");
    assert.equal(options.method,"GET"); assert.equal(options.cache,"no-store");
    assert.equal(options.credentials,"omit"); assert.equal(options.redirect,"error");
    assert.equal(options.signal,controller.signal);
  });
  await test("Empty queue is valid",async()=>{reply([]);assert.deepEqual(await listAdvisorRequests("token"),[]);});
  await test("Acknowledgement calls only exact ticket endpoint with no payload",async()=>{
    reply(ack); assert.deepEqual(await acknowledgeAdvisorRequest("token",id),ack);
    assert.equal(calls.length,1); assert.ok(calls[0].url.endsWith(`/${id}/acknowledge`));
    assert.equal(calls[0].options.method,"POST");assert.equal(calls[0].options.body,undefined);
  });
  await test("Malformed ticket or absent token makes no network call",async()=>{
    reply(ack);await assert.rejects(acknowledgeAdvisorRequest("token","../other"),/Invalid advisor ticket/);
    await assert.rejects(listAdvisorRequests(""),/Sign in/);assert.equal(calls.length,0);
  });
  for(const status of [401,403,404,409,503]) await test(`HTTP ${status} rejects without retry`,async()=>{
    reply({detail:"untrusted server detail"},status);await assert.rejects(acknowledgeAdvisorRequest("token",id),err=>!err.message.includes("untrusted server detail"));assert.equal(calls.length,1);
  });
  for(const invalid of [[{...ticket,notification_sent:true}],[{...ticket,status:"sent"}],[{...ticket,recorded_at:"bad"}],[{...ticket,requester_user_id:"bad"}],[ticket,ticket],Array(101).fill(ticket),{}]){
    await test("Invalid queue payload rejected",async()=>{reply(invalid);await assert.rejects(listAdvisorRequests("token"));});
  }
  await test("Wrong ticket and unconfirmed status never report successful acknowledgement",async()=>{
    reply({...ack,ticket_id:other});await assert.rejects(acknowledgeAdvisorRequest("token",id),/not confirmed/);
    reply(ticket);await assert.rejects(acknowledgeAdvisorRequest("token",id),/not confirmed/);
  });
  await test("Network failure never retries mutation",async()=>{
    calls=[];globalThis.fetch=async()=>{calls.push(1);throw new TypeError("network");};
    await assert.rejects(acknowledgeAdvisorRequest("token",id));assert.equal(calls.length,1);
  });
  await test("Page has staff guard, explicit confirmation, session invalidation and no optimistic update",async()=>{
    const page=readFileSync(new URL("../src/app/admin/advisor-requests/page.tsx",import.meta.url),"utf8");
    assert.ok(page.includes('allowedRoles={["admin", "super_owner"]}'));
    assert.ok(page.includes("Confirm acknowledgement"));assert.ok(page.includes("sameSession()"));
    assert.ok(page.includes('addEventListener("storage"'));assert.ok(page.includes("active.current?.abort()"));
    assert.ok(page.includes("const fresh = await listAdvisorRequests"));assert.ok(page.includes("setRows(fresh)"));
    assert.ok(page.includes("No external notification was sent"));
    const nav=readFileSync(new URL("../src/components/Navbar.tsx",import.meta.url),"utf8");
    assert.ok(nav.includes('href="/admin/advisor-requests"'));
  });
  console.log(`Advisor queue: ${count}/${count} checks passed`);
} finally {globalThis.fetch=originalFetch;}
