import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {listAssignments,changeAssignment} from '../src/lib/company-advisor-assignment-client.ts';
const id='COMPANY-HANDOFF-00000000000000000000000000000001';
const assigned={ticket_id:id,state:'assigned',assigned_to_me:true,assignee_active:true,notification_sent:false};
const original=globalThis.fetch;let calls=[];let checks=0;
const check=async(name,fn)=>{await fn();checks++;console.log('[PASS]',name);};
function reply(data,status=200){calls=[];globalThis.fetch=async(url,opts)=>{calls.push({url,opts});return new Response(JSON.stringify(data),{status});};}
try{
 await check('Assignment list uses current authenticated scope only',async()=>{reply([assigned]);assert.deepEqual(await listAssignments('test'),[assigned]);assert.ok(calls[0].url.endsWith('/admin/company-advisor-assignments?limit=100'));assert.equal(calls[0].opts.headers.Authorization,'Bearer test');assert.equal(calls[0].opts.cache,'no-store');});
 await check('Explicit self-assignment and closure',async()=>{reply(assigned);assert.deepEqual(await changeAssignment('test',id,'assign-to-me',true),assigned);assert.ok(calls[0].url.endsWith(`/${id}/assign-to-me?confirmed=true`));assert.equal(calls[0].opts.body,undefined);reply({...assigned,state:'closed'});assert.equal((await changeAssignment('test',id,'close',true)).state,'closed');});
 await check('Unconfirmed or malformed operation blocked before request',async()=>{reply(assigned);for(const [ticket,action,confirm] of [[id,'close',false],['../invalid','close',true],[id,'send',true]])await assert.rejects(changeAssignment('test',ticket,action,confirm));assert.equal(calls.length,0);});
 for(const value of [[assigned,assigned],[{...assigned,notification_sent:true}],[{...assigned,state:'unassigned'}],[{...assigned,assignee_active:false}]])await check('Invalid assignment response rejected',async()=>{reply(value);await assert.rejects(listAssignments('test'));});
 await check('Assignment conflict is not retried',async()=>{reply({},409);await assert.rejects(changeAssignment('test',id,'assign-to-me',true));assert.equal(calls.length,1);});
 const source=readFileSync(new URL('../src/lib/voice-client.ts',import.meta.url),'utf8').replace('"./audio-lip-sync"',JSON.stringify(new URL('../src/lib/audio-lip-sync.ts',import.meta.url).href));
 const {VoiceClient}=await import('data:text/javascript;base64,'+Buffer.from(stripTypeScriptTypes(source)).toString('base64'));
 const win=new EventTarget();let token='synthetic';win.localStorage={getItem:()=>token};globalThis.window=win;
 const received=[];win.addEventListener('brainmagic-company-gallery',e=>received.push(e.detail));let clears=0;win.addEventListener('brainmagic-company-gallery-clear',()=>clears++);
 const client=new VoiceClient({sessionId:'s',accessToken:'synthetic'});client.isConnected=true;
 const event={type:'tool_call_complete',tool_name:'show_company_property_images',success:true,data:{property_identifier:'Alpha-101'},turn_id:'t1',turn_epoch:1};
 await check('Actual voice client emits only validated property identity',async()=>{client.handleControlMessage(event);assert.deepEqual(received,[{property_identifier:'Alpha-101'}]);});
 await check('Wrong token and malformed identity fail closed',async()=>{token='different';client.handleControlMessage(event);token='synthetic';client.handleControlMessage({...event,data:{property_identifier:'../private'}});assert.equal(received.length,1);});
 await check('Stale epoch and old user turn cannot reopen gallery',async()=>{client.handleControlMessage({type:'transcript',role:'user',delta:'new question',is_final:true,turn_id:'t2',turn_epoch:2});client.handleControlMessage(event);client.handleControlMessage({...event,turn_epoch:2});assert.equal(received.length,1);client.handleControlMessage({...event,turn_epoch:2,turn_id:'t2'});assert.equal(received.length,2);});
 await check('Cancelled turn and terminal state clear or block gallery',async()=>{client.cancelledTurnIds.add('t2');client.handleControlMessage({...event,turn_epoch:2,turn_id:'t2'});assert.equal(received.length,2);const n=clears;client.setState('completed');assert.ok(clears>n);});
 await check('Separate customer layout and authenticated gallery component wired',async()=>{const read=p=>readFileSync(new URL(p,import.meta.url),'utf8');const page=read('../src/components/VoiceCompanyGallery.tsx');assert.ok(page.includes('getStoredSession'));assert.ok(page.includes('selection.token!==session.accessToken'));assert.ok(page.includes('initialProperty={selection.property}'));assert.ok(read('../src/app/customer/layout.tsx').includes('<VoiceCompanyGallery/>'));assert.ok(read('../src/components/CompanyGallery.tsx').includes('void run()'));assert.ok(read('../src/app/admin/advisor-requests/page.tsx').includes('Confirm assignment'));});
 delete globalThis.window;
 console.log(`Final batch frontend: ${checks}/${checks} passed`);
}finally{globalThis.fetch=original;}
