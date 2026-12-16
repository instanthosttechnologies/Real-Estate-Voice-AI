"use client";
import {useCallback,useEffect,useRef,useState} from "react";
import {getStoredSession,type UserSession} from "@/lib/api";
import {categories,validProperty,listGallery,publishGallery,withdrawGallery,readGalleryImage,type GalleryCategory,type GalleryItem} from "@/lib/company-gallery-client";
const labels:Record<GalleryCategory,string>={exterior:"Exterior",interior:"Interior",floor_plan:"Floor plan",amenity:"Amenity",other:"Other"};
type Action={kind:"publish";file:File;category:GalleryCategory}|{kind:"withdraw";id:string};
export function CompanyGallery({session,staff,initialProperty=""}:{session:UserSession;staff:boolean;initialProperty?:string}){
 const [prop,setProp]=useState(initialProperty);const [loaded,setLoaded]=useState("");const [rows,setRows]=useState<GalleryItem[]>([]);
 const [category,setCategory]=useState<GalleryCategory>("exterior");const [file,setFile]=useState<File|null>(null);
 const [pending,setPending]=useState<Action|null>(null);const [busy,setBusy]=useState(false);const [invalid,setInvalid]=useState(false);
 const [error,setError]=useState("");const [message,setMessage]=useState("");const [preview,setPreview]=useState<{url:string;category:GalleryCategory}|null>(null);
 const active=useRef<AbortController|null>(null);const invalidated=useRef(false);const objectURL=useRef<string|null>(null);const input=useRef<HTMLInputElement>(null);
 const clearPreview=useCallback(()=>{if(objectURL.current)URL.revokeObjectURL(objectURL.current);objectURL.current=null;setPreview(null);},[]);
 const sameSession=useCallback(()=>{const s=getStoredSession();return !invalidated.current&&s?.userId===session.userId&&s.role===session.role&&s.customerId===session.customerId&&s.accessToken===session.accessToken;},[session]);
 const invalidate=useCallback(()=>{invalidated.current=true;active.current?.abort();active.current=null;clearPreview();setRows([]);setLoaded("");setPending(null);setFile(null);if(input.current)input.current.value="";setProp("");setMessage("");setError("");setBusy(false);setInvalid(true);},[clearPreview]);
 useEffect(()=>{invalidated.current=false;const check=()=>{if(!sameSession())invalidate();};check();window.addEventListener("storage",check);window.addEventListener("focus",check);return()=>{active.current?.abort();active.current=null;if(objectURL.current)URL.revokeObjectURL(objectURL.current);objectURL.current=null;window.removeEventListener("storage",check);window.removeEventListener("focus",check);};},[sameSession,invalidate]);
 async function run(action?:Action,view?:GalleryItem){
  if(active.current||invalid)return;if(!sameSession()){invalidate();return;}
  if(!validProperty(prop)||((action||view)&&loaded!==prop))return;
  const controller=new AbortController();active.current=controller;setBusy(true);setError("");setMessage("");setPending(null);clearPreview();
  const current=()=>active.current===controller&&!controller.signal.aborted;
  const allowed=()=>{if(!current())return false;if(!sameSession()){invalidate();return false;}return true;};
  let saved=false;
  try{
   if(view){const blob=await readGalleryImage(session.accessToken,staff,view.id,controller.signal);if(!allowed())return;const url=URL.createObjectURL(blob);objectURL.current=url;setPreview({url,category:view.category});return;}
   setRows([]);setLoaded("");setFile(null);if(input.current)input.current.value="";
   if(action){if(!staff)throw Error("Staff access required.");if(action.kind==="publish")await publishGallery(session.accessToken,prop,action.category,action.file,true,controller.signal);else await withdrawGallery(session.accessToken,action.id,prop,true,controller.signal);saved=true;if(!allowed())return;setFile(null);if(input.current)input.current.value="";}
   const fresh=await listGallery(session.accessToken,staff,prop,controller.signal);if(!allowed())return;
   setRows(fresh);setLoaded(prop);if(saved)setMessage(action?.kind==="publish"?"Image published.":"Image withdrawn. Future downloads are blocked.");
  }catch(err){if(!allowed())return;setRows([]);setLoaded("");clearPreview();setError(saved?"Change recorded, but refresh failed. Refresh before any further action.":action?"Publication state not confirmed. Refresh before retrying. "+(err instanceof Error?err.message:""):err instanceof Error?err.message:"Gallery request failed.");}
  finally{if(current()){active.current=null;setBusy(false);}}
 }
 useEffect(()=>{if(initialProperty && validProperty(initialProperty) && !staff)void run();},[initialProperty,staff]);
 function changeProperty(value:string){clearPreview();setRows([]);setLoaded("");setPending(null);setFile(null);if(input.current)input.current.value="";setError("");setMessage("");setProp(value);}
 const ready=!!loaded&&loaded===prop&&!invalid;
 return <section className="mx-auto max-w-5xl px-4 py-8" aria-label="Company property gallery">
  <h1 className="text-2xl font-bold text-slate-900">{staff?"Manage property gallery":"Property gallery"}</h1>
  <p className="my-3 text-sm text-slate-600">Enter the exact published property identifier. Images are company-scoped and tied to the current catalogue version.</p>
  <a href={staff?"/admin":"/customer"} className="text-sky-700 underline">Return to portal</a>
  <form className="my-4 flex flex-wrap items-end gap-3" onSubmit={e=>{e.preventDefault();void run();}}><label className="flex flex-col gap-1">Property identifier<input className="rounded border px-3 py-2" maxLength={255} value={prop} disabled={busy||invalid||!!pending} onChange={e=>changeProperty(e.target.value)} required/></label><button className="rounded bg-sky-700 px-4 py-2 text-white disabled:opacity-50" disabled={busy||invalid||!!pending||!validProperty(prop)}>Load / refresh gallery</button></form>
  {invalid&&<p role="alert">Session changed. Sign in again.</p>}{error&&<p role="alert" className="text-red-700">{error}</p>}{message&&<p role="status">{message}</p>}{busy&&<p role="status">Loading gallery…</p>}
  {ready&&staff&&<div className="my-4 rounded border bg-white p-4"><h2 className="font-semibold">Publish an image</h2><p className="text-sm">Static RGB/RGBA PNG only, up to 1200 × 1200 and 2 MiB. Eight images per property version including withdrawn images. Publish only images you have permission to use.</p><div className="my-3 flex flex-wrap gap-3"><label>Category <select disabled={busy||!!pending} value={category} onChange={e=>setCategory(e.target.value as GalleryCategory)}>{categories.map(c=><option key={c} value={c}>{labels[c]}</option>)}</select></label><label>PNG file <input ref={input} type="file" accept="image/png,.png" disabled={busy||!!pending} onChange={e=>setFile(e.target.files?.[0]||null)}/></label><button type="button" className="rounded border px-3 py-2" disabled={busy||!!pending||!file||file.type!=="image/png"||file.size<8||file.size>2*1024*1024||rows.length>=8} onClick={()=>{if(file)setPending({kind:"publish",file,category});}}>Review publication</button></div></div>}
  {ready&&rows.length===0&&<p>No images available for this property.</p>}
  {ready&&rows.length>0&&<ul className="grid gap-3 sm:grid-cols-2">{rows.map(row=><li className="rounded border bg-white p-3" key={row.id}><p className="font-semibold">{labels[row.category]}</p><p className="text-sm">{row.withdrawn_at?"Withdrawn":"Published"}</p><p className="break-all text-xs">{row.id}</p>{!row.withdrawn_at&&<div className="mt-2 flex gap-3"><button type="button" disabled={busy||!!pending} onClick={()=>void run(undefined,row)} className="rounded border px-3 py-2">View image</button>{staff&&<button type="button" disabled={busy||!!pending} onClick={()=>setPending({kind:"withdraw",id:row.id})} className="rounded border px-3 py-2">Withdraw</button>}</div>}</li>)}</ul>}
  {pending&&ready&&staff&&<div role="group" aria-label="Confirm gallery action" className="my-4 rounded border p-4"><p className="break-all">{pending.kind==="publish"?`Publish ${pending.file.name} as ${labels[pending.category]} for ${prop}?`: `Withdraw image ${pending.id} from ${prop}? Previously downloaded copies cannot be revoked.`}</p><button type="button" disabled={busy} className="mr-2 rounded bg-sky-700 px-4 py-2 text-white" onClick={()=>void run(pending)}>{pending.kind==="publish"?"Confirm publication":"Confirm withdrawal"}</button><button type="button" className="rounded border px-4 py-2" onClick={()=>setPending(null)}>Cancel</button></div>}
  {preview&&ready&&<figure className="my-4 rounded border p-3"><button type="button" onClick={clearPreview} className="rounded border px-3 py-2">Close preview</button>{/* Private authenticated blob, never a public Next image URL. */}<img src={preview.url} alt={`${labels[preview.category]} for ${prop}`} className="mx-auto max-h-[600px] max-w-full object-contain" onError={()=>{clearPreview();setError("Image could not be displayed.");}}/></figure>}
 </section>;
}
