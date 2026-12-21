/** Authenticated company gallery. Never accepts server-provided URLs or tenant overrides. */
export const categories = ["exterior", "interior", "floor_plan", "amenity", "other"] as const;
export type GalleryCategory = typeof categories[number];
export interface GalleryItem { id:string; property_identifier:string; category:GalleryCategory; created_at:string; withdrawn_at:string|null }
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const raw=(process.env.NEXT_PUBLIC_API_URL||"http://localhost:8001/api/v1").replace(/\/+$/, "");
const base=(raw.endsWith("/api/v1")?raw:`${raw}/api/v1`)+"/company-gallery";
export function validProperty(value:string){return typeof value==="string"&&value.length>0&&Array.from(value).length<=255&&value.trim()===value&&!new RegExp("[\\p{C}\\p{Zl}\\p{Zp}]", "u").test(value);}
export function validCategory(value:unknown):value is GalleryCategory{return categories.some(x=>x===value);}
function item(value:unknown):GalleryItem{
 if(!value||typeof value!=="object")throw Error("Invalid gallery response.");
 const v=value as Record<string,unknown>;
 if(typeof v.id!=="string"||!uuid.test(v.id)||typeof v.property_identifier!=="string"||!validProperty(v.property_identifier)||!validCategory(v.category)||typeof v.created_at!=="string"||!Number.isFinite(Date.parse(v.created_at))||(v.withdrawn_at!==null&&(typeof v.withdrawn_at!=="string"||!Number.isFinite(Date.parse(v.withdrawn_at)))))throw Error("Invalid gallery response.");
 return {id:v.id,property_identifier:v.property_identifier,category:v.category,created_at:v.created_at,withdrawn_at:v.withdrawn_at as string|null};
}
async function request(token:string,path:string,method:"GET"|"POST",signal?:AbortSignal,body?:Blob){
 if(!token)throw Error("Sign in again.");
 const response=await fetch(base+path,{method,headers:{Authorization:`Bearer ${token}`,Accept:"application/json, image/png",...(body?{"Content-Type":"image/png"}:{})},body,signal,cache:"no-store",credentials:"omit",redirect:"error"});
 if(response.status===401||response.status===403)throw Error("Current company access required. Sign in again if needed.");
 if(response.status===404)throw Error("Property or image no longer available. Refresh the gallery.");
 if(response.status===409)throw Error("Gallery conflict, limit or dry-run restriction. Refresh before retrying.");
 if(response.status===413||response.status===415||response.status===422)throw Error("Invalid property or image. Use an approved PNG within the stated limits.");
 if(!response.ok)throw Error("Gallery service unavailable. Refresh to check the current state.");
 return response;
}
function propertyQuery(prop:string){if(!validProperty(prop))throw Error("Enter the exact published property identifier.");return new URLSearchParams({property_identifier:prop});}
export async function listGallery(token:string,staff:boolean,prop:string,signal?:AbortSignal){
 const data:unknown=await (await request(token,`${staff?"/staff":""}?${propertyQuery(prop)}`,"GET",signal)).json();
 if(!Array.isArray(data)||data.length>8)throw Error("Invalid gallery list.");
 const rows=data.map(item);
 if(new Set(rows.map(x=>x.id)).size!==rows.length||rows.some(x=>x.property_identifier!==prop||(!staff&&x.withdrawn_at!==null)))throw Error("Invalid gallery scope or publication state.");
 return rows;
}
export async function publishGallery(token:string,prop:string,category:GalleryCategory,file:Blob,confirmed:boolean,signal?:AbortSignal){
 const query=propertyQuery(prop);
 if(confirmed!==true||!validCategory(category)||!(file instanceof Blob)||file.type!=="image/png"||file.size<8||file.size>2*1024*1024)throw Error("Confirm publication of a PNG up to 2 MiB.");
 query.set("category",category);query.set("confirmed_publication","true");
 const row=item(await (await request(token,`/staff?${query}`,"POST",signal,file)).json());
 if(row.property_identifier!==prop||row.category!==category||row.withdrawn_at!==null)throw Error("Publication not confirmed. Refresh the gallery.");return row;
}
export async function withdrawGallery(token:string,id:string,prop:string,confirmed:boolean,signal?:AbortSignal){
 if(!uuid.test(id)||!validProperty(prop)||confirmed!==true)throw Error("Confirm withdrawal of a valid image.");
 const row=item(await (await request(token,`/staff/${id}/withdraw?confirmed_withdrawal=true`,"POST",signal)).json());
 if(row.id!==id||row.property_identifier!==prop||row.withdrawn_at===null)throw Error("Withdrawal not confirmed. Refresh the gallery.");return row;
}
export async function readGalleryImage(token:string,staff:boolean,id:string,signal?:AbortSignal){
 if(!uuid.test(id))throw Error("Invalid image identifier.");
 const response=await request(token,`${staff?"/staff":""}/${id}/image`,"GET",signal);
 if(response.headers.get("content-type")?.toLowerCase()!=="image/png"||!response.body)throw Error("Invalid image response.");
 const reader=response.body.getReader();const chunks:ArrayBuffer[]=[];let total=0;
 try{while(true){const {done,value}=await reader.read();if(done)break;total+=value.byteLength;if(total>2*1024*1024)throw Error("Image exceeds allowed size.");chunks.push(new Uint8Array(value).buffer);}}
 finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
 const blob=new Blob(chunks,{type:"image/png"});
 const signature=new Uint8Array(await blob.slice(0,8).arrayBuffer());
 if(signature.length!==8||!signature.every((v,i)=>v===[137,80,78,71,13,10,26,10][i]))throw Error("Invalid PNG response.");
 return blob;
}
