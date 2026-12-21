"use client";
import {useEffect,useRef,useState} from "react";
import {getStoredSession,type UserSession} from "@/lib/api";
import {buildFilters,deleteMemory,loadMemory,memoryFields,purgeExpired,recallMemory,saveMemory,MemoryError} from "@/lib/company-memory-client";
type Row={field:string;op:string;value:string};
type Action="load"|"save"|"delete"|"purge"|"recall";
export function SearchMemory({session}:{session:UserSession}){
 const [fields,setFields]=useState<string[]>([]);const [rows,setRows]=useState<Row[]>([]);const [saved,setSaved]=useState<{filters:object;expires_at:number}|null>(null);
 const [result,setResult]=useState<{records:unknown[];total_matches:number}|null>(null);const [pending,setPending]=useState<Action|null>(null);const [busy,setBusy]=useState(false);const [loaded,setLoaded]=useState(false);const [error,setError]=useState("");const [message,setMessage]=useState("");const [invalid,setInvalid]=useState(false);
 const active=useRef<AbortController|null>(null);const mounted=useRef(true);
 const current=()=>{const s=getStoredSession();return mounted.current&&s?.userId===session.userId&&s.customerId===session.customerId&&s.role==="customer"&&s.accessToken===session.accessToken;};
 useEffect(()=>{mounted.current=true;const check=()=>{if(!current()){active.current?.abort();setInvalid(true);setSaved(null);setResult(null);setRows([]);setPending(null);setFields([]);}};window.addEventListener("storage",check);window.addEventListener("focus",check);return()=>{mounted.current=false;active.current?.abort();window.removeEventListener("storage",check);window.removeEventListener("focus",check);};},[session]);
 async function run(action:Action){
  if(active.current||invalid||!current()||(action!=="load"&&pending!==action))return;
  const controller=new AbortController();active.current=controller;setBusy(true);setPending(null);setError("");setMessage("");setResult(null);
  const valid=()=>current()&&!controller.signal.aborted&&active.current===controller;
  try{
   if(action==="save")await saveMemory(session.accessToken,buildFilters(rows,fields),true,controller.signal);
   if(action==="delete")await deleteMemory(session.accessToken,true,controller.signal);
   if(action==="purge"){const removed=await purgeExpired(session.accessToken,true,controller.signal);if(valid())setMessage(removed?"Expired snapshot removed.":"No expired snapshot removed.");}
   if(action==="recall"){const r=await recallMemory(session.accessToken,true,controller.signal);if(valid())setResult(r);return;}
   if(!valid())return;setSaved(null);setLoaded(false);
   const allowed=await memoryFields(session.accessToken,controller.signal);if(!valid())return;setFields(allowed);setRows(allowed.length?[{field:allowed[0],op:"==",value:""}]:[]);
   try{const data=await loadMemory(session.accessToken,controller.signal);if(valid())setSaved(data);}catch(e){if(!(e instanceof MemoryError)||e.status!==404)throw e;}
   if(valid()){setLoaded(true);if(action==="save")setMessage("Preferences saved with consent.");if(action==="delete")setMessage("Saved preferences deleted.");}
  }catch(e){if(valid()){setSaved(null);setLoaded(false);setError(e instanceof Error?e.message:"Request failed. Refresh before retrying.");}}
  finally{if(active.current===controller){active.current=null;if(mounted.current){setBusy(false);if(!current()){setInvalid(true);setSaved(null);setResult(null);setRows([]);setFields([]);}}}}
 }
 function edit(i:number,patch:Partial<Row>){setRows(old=>old.map((r,j)=>i===j?{...r,...patch}:r));}
 const disabled=busy||invalid||!!pending;
 return <section className="mx-auto max-w-4xl p-6" aria-label="Saved search preferences"><h1 className="text-2xl font-bold">Saved search preferences</h1><p className="my-3">Store only approved property preferences for up to 30 days. They are not applied automatically. You can explicitly recall or delete them. Do not enter personal contact information.</p><a href="/customer" className="underline">Return to customer portal</a> · <a href="/customer/catalogue" className="underline">Browse property catalogue</a><div className="my-4"><button type="button" className="rounded border px-4 py-2" disabled={disabled} onClick={()=>void run("load")}>Load / refresh preferences</button></div>
 {invalid&&<p role="alert">Session changed. Sign in again.</p>}{error&&<p role="alert" className="text-red-700">{error}</p>}{message&&<p role="status">{message}</p>}
 {!invalid&&saved&&<div className="rounded border p-4"><h2 className="font-semibold">Current snapshot</h2><p>Valid until {new Date(saved.expires_at*1000).toLocaleString()}</p><pre className="whitespace-pre-wrap break-all">{JSON.stringify(saved.filters,null,2)}</pre><button disabled={disabled} onClick={()=>setPending("recall")} className="mr-2 rounded border p-2">Recall current matches</button></div>}
 {!invalid&&loaded&&!saved&&fields.length>0&&<div className="rounded border p-4"><h2 className="font-semibold">Create preferences</h2>{rows.map((row,i)=><div key={i} className="my-2 flex flex-wrap gap-2"><select aria-label={`Field ${i+1}`} value={row.field} disabled={disabled} onChange={e=>edit(i,{field:e.target.value})}>{fields.map(f=><option key={f}>{f}</option>)}</select><select aria-label={`Operator ${i+1}`} value={row.op} disabled={disabled} onChange={e=>edit(i,{op:e.target.value})}>{["==","contains",">=","<="].map(o=><option key={o}>{o}</option>)}</select><input aria-label={`Value ${i+1}`} maxLength={80} className="rounded border p-2" value={row.value} disabled={disabled} onChange={e=>edit(i,{value:e.target.value})}/><button disabled={disabled||rows.length===1} onClick={()=>setRows(old=>old.filter((_,j)=>j!==i))}>Remove</button></div>)}<button disabled={disabled||rows.length>=8} onClick={()=>setRows(old=>[...old,{field:fields[0],op:"==",value:""}])} className="mr-2 rounded border p-2">Add preference</button><button disabled={disabled} className="rounded border p-2" onClick={()=>{try{buildFilters(rows,fields);setPending("save");setError("");}catch(e){setError(e instanceof Error?e.message:"Invalid preferences.");}}}>Review storage consent</button></div>}
 {!invalid&&<div className="my-4 flex gap-2"><button disabled={disabled} className="rounded border p-2" onClick={()=>setPending("delete")}>Delete my saved preferences</button><button disabled={disabled} className="rounded border p-2" onClick={()=>setPending("purge")}>Remove expired snapshot</button></div>}
 {pending&&<div role="group" aria-label="Confirm preference operation" className="rounded border p-4"><p>{pending==="save"?"I consent to storing these approved preferences for up to 30 days.":pending==="recall"?"Search the current catalogue using my saved preferences?":pending==="purge"?"Remove only my expired snapshot?":"Delete my stored preference snapshot?"}</p>{pending==="save"&&<pre className="whitespace-pre-wrap">{JSON.stringify(buildFilters(rows,fields),null,2)}</pre>}<button className="mr-2 rounded border p-2" disabled={busy} onClick={()=>void run(pending)}>Confirm</button><button className="rounded border p-2" disabled={busy} onClick={()=>setPending(null)}>Cancel</button></div>}
 {result&&<div className="my-4 rounded border p-4"><h2 className="font-semibold">{result.total_matches} matching records</h2><p>Showing up to four approved records. No booking was created.</p><pre className="whitespace-pre-wrap break-all">{JSON.stringify(result.records,null,2)}</pre></div>}</section>;
}
