import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {getTransferDetails,reassignAdvisor} from '../src/lib/company-advisor-transfer-client.ts';
const ticket='COMPANY-HANDOFF-'+'A'.repeat(32),owner='12345678-1234-1234-1234-123456789abc',target='22345678-1234-1234-1234-123456789abc';
const details={ticket_id:ticket,assignee_id:owner,revision:0,closed:false,eligible_staff_ids:[target],notification_sent:false};
const result={...details,assignee_id:target,revision:1,eligible_staff_ids:[owner]};
const saved=globalThis.fetch;let calls=[];let n=0;
function reply(x,status=200){calls=[];globalThis.fetch=async (url,opts)=>{calls.push({url,opts});return new Response(JSON.stringify(x),{status});};}
async function test(name,fn){await fn();n++;console.log('[PASS] '+name);}
try {
 await test('Exact read and authorization',async()=>{reply({...details,private:'hidden'});assert.deepEqual(await getTransferDetails('token',ticket),details);assert.ok(calls[0].url.endsWith('/admin/company-advisor-transfer/'+ticket));assert.equal(calls[0].opts.method,'GET');assert.equal(calls[0].opts.redirect,'error');assert.equal(calls[0].opts.credentials,'omit');assert.equal(calls[0].opts.cache,'no-store');});
 await test('Explicit confirmed transfer with current revision',async()=>{reply(result);const c=new AbortController();assert.deepEqual(await reassignAdvisor('token',details,target,true,c.signal),result);assert.deepEqual(JSON.parse(calls[0].opts.body),{target_staff_id:target,expected_revision:0,confirmed_transfer:true});assert.equal(calls[0].opts.signal,c.signal);assert.equal(calls[0].opts.headers.Authorization,'Bearer token');});
 for(const invalid of [{...details,eligible_staff_ids:[owner]},{...details,eligible_staff_ids:[target,target]},{...details,revision:1.5},{...details,notification_sent:true},{...details,ticket_id:'other'},{...details,eligible_staff_ids:['not-uuid']}])await test('Malformed response rejected',async()=>{reply(invalid);await assert.rejects(getTransferDetails('token',ticket));});
 for(const [d,t,c] of [[details,target,false],[details,owner,true],[{...details,closed:true},target,true],[{...details,revision:16},target,true]])await test('No mutation without eligible confirmation',async()=>{reply(result);await assert.rejects(reassignAdvisor('token',d,t,c));assert.equal(calls.length,0);});
 for(const invalid of [{...result,revision:2},{...result,assignee_id:owner,eligible_staff_ids:[target]},{...result,closed:true}])await test('Unconfirmed mutation not reported successful',async()=>{reply(invalid);await assert.rejects(reassignAdvisor('token',details,target,true));assert.equal(calls.length,1);});
 await test('Conflict is not retried',async()=>{reply({detail:'private'},409);await assert.rejects(reassignAdvisor('token',details,target,true),e=>!e.message.includes('private'));assert.equal(calls.length,1);});
 await test('Supervisor UI guard, session check and explicit confirmation',async()=>{const s=readFileSync(new URL('../src/app/admin/advisor-requests/page.tsx',import.meta.url),'utf8');assert.ok(s.includes('session.role==="super_owner"'));assert.ok(s.includes('Confirm reassignment'));assert.ok(s.includes('sameSession()'));assert.ok(s.includes('await reassignAdvisor'));assert.ok(s.includes('const fresh = await listAdvisorRequests'));});
 console.log(`Advisor transfer: ${n}/${n} checks passed`);
} finally {globalThis.fetch=saved;}
