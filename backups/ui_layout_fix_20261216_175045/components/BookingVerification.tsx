"use client";
import React, {useEffect,useRef,useState} from "react";
import {ShieldCheck,Mic} from "lucide-react";
export type BookingChallengeInfo={challenge_id:string,expires_in:number,property_name:string,visit_date:string,visit_time:string,email_masked:string,phone_masked?:string};
function spokenDigits(text:string):string|null {
 const map:Record<string,string>={zero:"0",oh:"0",one:"1",two:"2",three:"3",four:"4",five:"5",six:"6",seven:"7",eight:"8",nine:"9"};
 const parts=text.toLowerCase().replace(/[.,-]/g," ").trim().split(/\s+/);
 const values=parts.map(p=>map[p]??(/^\d+$/.test(p)?p:"?"));
 const joined=values.join(""); return /^\d{6}$/.test(joined)?joined:null;
}
export default function BookingVerification({challenge,status,busy,onSubmit,onCancel}:{challenge:BookingChallengeInfo,status:string,busy:boolean,onSubmit:(code:string)=>void,onCancel:()=>void}){
 const [code,setCode]=useState(""); const [remaining,setRemaining]=useState(challenge.expires_in); const [speechStatus,setSpeechStatus]=useState(""); const recognition=useRef<any>(null); const active=useRef(true); const deadline=useRef(Date.now()+challenge.expires_in*1000); 
 useEffect(()=>{active.current=true;const timer=window.setInterval(()=>{const seconds=Math.max(0,Math.ceil((deadline.current-Date.now())/1000));setRemaining(seconds);if(seconds===0){clearInterval(timer);recognition.current?.abort();}},500);return()=>{active.current=false;clearInterval(timer);recognition.current?.abort();};},[]);
 const speak=async()=>{try{
  const SR=(window as any).SpeechRecognition;
  if(!SR||typeof SR.available!=="function"){setSpeechStatus("Local speech entry is unavailable. Please type your code.");return;}
  const rec=new SR();if(!("processLocally" in rec)){setSpeechStatus("Local speech entry is unavailable. Please type your code.");return;}
  if(await SR.available({langs:["en-US"],processLocally:true})!=="available"||!active.current){if(active.current)setSpeechStatus("Local English speech recognition is not installed. Please type your code.");return;}
  recognition.current?.abort();recognition.current=rec;rec.processLocally=true;rec.lang="en-US";rec.continuous=false;rec.interimResults=false;
  rec.onresult=(e:any)=>{if(!active.current)return;const value=spokenDigits(String(e.results[0][0].transcript));if(value){setCode(value);setSpeechStatus("Code captured on this device. Check the digits and select Verify & Confirm Visit.");}else setSpeechStatus("Could not identify six digits. Please type or try again.");};
  rec.onerror=()=>{if(active.current)setSpeechStatus("Local speech entry failed. Please type the code.");};
  setSpeechStatus("Speak the six digits now. This uses local recognition only.");rec.start();
 }catch{if(active.current)setSpeechStatus("Local speech entry is unavailable. Please type your code.");}};
 return <div className="fixed inset-0 z-[100] bg-slate-900/50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="booking-verification-title"><form className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 space-y-4 max-h-[95dvh] overflow-y-auto" onSubmit={e=>{e.preventDefault();if(!busy&&remaining>0&&/^\d{6}$/.test(code)){recognition.current?.abort();onSubmit(code);setCode("");}}}>
 <ShieldCheck className="text-sky-700" size={36}/><h2 id="booking-verification-title" className="text-2xl font-bold text-slate-900">Verify your site visit</h2><p className="text-sm text-slate-600">Your appointment is not confirmed yet. A code was sent to {challenge.email_masked}. Confirm this exact visit.</p>
 <div className="rounded-xl bg-slate-50 p-4 text-sm space-y-1"><strong>{challenge.property_name}</strong><p>{challenge.visit_date} · {challenge.visit_time} IST</p>{challenge.phone_masked&&<p>Contact: {challenge.phone_masked}</p>}<p className="text-sky-700 font-medium">Code expires in {Math.floor(remaining/60)}:{String(remaining%60).padStart(2,"0")}</p></div>
 <label className="block text-sm font-semibold">Verification code<input autoFocus autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,"").slice(0,6))} className="block w-full border rounded-xl text-center text-2xl tracking-[0.4em] p-3 mt-2"/></label>
 <button type="button" disabled={busy} onClick={()=>void speak()} className="flex items-center gap-2 text-sky-700 text-sm font-semibold"><Mic size={17}/> Speak code privately (if supported)</button>{speechStatus&&<p role="status" className="text-xs text-slate-600">{speechStatus}</p>}{status&&<p role="status" className="text-sm text-rose-700">{status}</p>}
 <button disabled={busy||code.length!==6||remaining<=0} className="w-full rounded-xl p-3 bg-sky-700 text-white font-semibold disabled:opacity-50">{busy?"Verifying…":"Verify & Confirm Visit"}</button><button type="button" disabled={busy} onClick={onCancel} className="w-full text-slate-600 p-2">Cancel verification</button><p className="text-xs text-slate-500">The conversation microphone is paused during verification. Your code is never sent to the voice model.</p></form></div>;
}
