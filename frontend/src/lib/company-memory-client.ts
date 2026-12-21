export type Filters=Record<string,Record<string,string|number|string[]|number[]>>;
const raw=(process.env.NEXT_PUBLIC_API_URL||"http://localhost:8001/api/v1").replace(/\/+$/,"");
const base=(raw.endsWith("/api/v1")?raw:`${raw}/api/v1`)+"/company-search-memory";
export class MemoryError extends Error {status:number;constructor(status:number,message:string){super(message);this.status=status;}}
async function request(token:string,path:string,body?:object,signal?:AbortSignal){
 if(!token)throw new MemoryError(401,"Sign in again.");
 const r=await fetch(base+path,{method:body?"POST":"GET",headers:{Authorization:`Bearer ${token}`,Accept:"application/json",...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined,cache:"no-store",credentials:"omit",redirect:"error",signal});
 if(!r.ok)throw new MemoryError(r.status,r.status===404?"No current saved preferences.":r.status===401||r.status===403?"Current verified company access required.":r.status===409?"Memory unavailable, expired catalogue or dry-run conflict. Refresh before retrying.":"Preference request could not be completed.");
 const data:unknown=await r.json();if(!data||typeof data!=="object"||Array.isArray(data))throw Error("Invalid memory response.");return data as Record<string,unknown>;
}
// Constructor preserves Unicode validation with the existing ES5 TypeScript target.
const PLAIN_PREFERENCE = new RegExp("^[\\p{L}\\p{N}_ .,&()/+-]+$", "u");
export function buildFilters(rows:{field:string;op:string;value:string}[],approved:string[]):Filters{
 if(rows.length<1||rows.length>8)throw Error("Enter one to eight preferences.");
 const result:Filters=Object.create(null);
 for(const {field,op,value} of rows){
  if(!approved.includes(field)||!["==","contains",">=","<="].includes(op)||!value.trim()||value!==value.trim()||value.length>80)throw Error("Use an approved field and valid value.");
  const numeric=op===">="||op==="<=";const v=numeric?Number(value):value;
  if(numeric&&(!/^\d+(?:\.\d+)?$/.test(value)||!Number.isFinite(v)||Number(v)>1e12))throw Error("Enter a valid nonnegative number.");
  if(!numeric&&!PLAIN_PREFERENCE.test(value))throw Error("Enter a plain preference, not contact information or instructions.");
  const conditions=result[field]??Object.create(null);
  if(Object.hasOwn(conditions,op)||Object.keys(conditions).length>=2)throw Error("Duplicate or excessive conditions.");
  conditions[op]=v;result[field]=conditions;
 }
 return result;
}
export async function memoryFields(token:string,signal?:AbortSignal){const data=await request(token,"/fields",undefined,signal);if(!Array.isArray(data.fields)||data.fields.length>64||data.fields.some(x=>typeof x!=="string"||!x||x.length>255)||new Set(data.fields).size!==data.fields.length)throw Error("Invalid approved fields.");return data.fields as string[];}
export async function loadMemory(token:string,signal?:AbortSignal){const data=await request(token,"",undefined,signal);if(!data.filters||typeof data.filters!=="object"||Array.isArray(data.filters)||typeof data.expires_at!=="number"||!Number.isSafeInteger(data.expires_at)||data.automatically_applied!==false)throw Error("Invalid saved preferences.");return {filters:data.filters,expires_at:data.expires_at};}
export async function saveMemory(token:string,filters:Filters,confirmed:boolean,signal?:AbortSignal){if(confirmed!==true)throw Error("Explicit storage consent required.");const data=await request(token,"",{filters,confirmed_save:true},signal);if(data.saved!==true||data.automatically_applied!==false)throw Error("Storage not confirmed.");}
export async function deleteMemory(token:string,confirmed:boolean,signal?:AbortSignal){if(confirmed!==true)throw Error("Explicit deletion required.");const data=await request(token,"/delete",{confirmed_delete:true},signal);if(data.deleted!==true)throw Error("Deletion not confirmed.");}
export async function purgeExpired(token:string,confirmed:boolean,signal?:AbortSignal){if(confirmed!==true)throw Error("Explicit deletion required.");const data=await request(token,"/purge-expired",{confirmed_delete:true},signal);if(typeof data.purged!=="boolean")throw Error("Expiry deletion not confirmed.");return data.purged;}
export async function recallMemory(token:string,confirmed:boolean,signal?:AbortSignal){if(confirmed!==true)throw Error("Explicit recall required.");const data=await request(token,"/recall",{confirmed_recall:true},signal);if(data.saved_search_used!==true||data.booking_confirmed!==false||!Array.isArray(data.records)||data.records.length>4||typeof data.total_matches!=="number"||!Number.isSafeInteger(data.total_matches)||Number(data.total_matches)<data.records.length)throw Error("Invalid recall result.");return {records:data.records,total_matches:Number(data.total_matches)};}
