import type {Filters} from './company-memory-client';
const raw=(process.env.NEXT_PUBLIC_API_URL||'http://localhost:8001/api/v1').replace(/\/+$/,'');
const base=(raw.endsWith('/api/v1')?raw:`${raw}/api/v1`)+'/company-ai/catalogue-hierarchy';
export type Options={hierarchy_fields:string[];filter_fields:string[]};
export type BrowseResult={levels:string[];path:string[];total_matches:number;next_field:string|null;groups:{value:string;count:number}[];unclassified_count:number;records:{record_id:string;raw_attributes:Record<string,unknown>}[];booking_confirmed:false};
function object(v:unknown):v is Record<string,unknown>{return !!v&&typeof v==='object'&&!Array.isArray(v);}
function plain(v:unknown,max=160):v is string{return typeof v==='string'&&v.length>0&&v.length<=max&&v===v.trim()&&!/[\x00-\x1f\x7f]/.test(v);}
function strings(v:unknown,max:number):v is string[]{return Array.isArray(v)&&v.length<=max&&v.every(x=>plain(x))&&new Set(v).size===v.length;}
function count(v:unknown):v is number{return typeof v==='number'&&Number.isSafeInteger(v)&&v>=0&&v<=5000;}
async function request(token:string,suffix:string,body?:object,signal?:AbortSignal){
 if(!token)throw Error('Sign in again.');
 const r=await fetch(base+suffix,{method:body?'POST':'GET',headers:{Authorization:`Bearer ${token}`,Accept:'application/json',...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,cache:'no-store',credentials:'omit',redirect:'error',signal});
 if(!r.ok)throw Error(r.status===401||r.status===403?'Current verified company access required.':'Catalogue unavailable or changed. Load the approved fields again.');
 const d:unknown=await r.json();if(!object(d))throw Error('Invalid catalogue response.');return d;
}
export async function hierarchyOptions(token:string,signal?:AbortSignal):Promise<Options>{
 const d=await request(token,'/fields',undefined,signal);
 if(!strings(d.hierarchy_fields,64)||!strings(d.filter_fields,64))throw Error('Invalid approved hierarchy fields.');
 return {hierarchy_fields:d.hierarchy_fields,filter_fields:d.filter_fields};
}
export async function browseHierarchy(token:string,levels:string[],path:string[],filters:Filters,options:Options,signal?:AbortSignal):Promise<BrowseResult>{
 if(!strings(levels,3)||levels.length<1||!levels.every(x=>options.hierarchy_fields.includes(x))||!Array.isArray(path)||path.length>levels.length||!path.every(x=>plain(x))||!object(filters)||Object.keys(filters).length>8||!Object.keys(filters).every(x=>options.filter_fields.includes(x)))throw Error('Invalid hierarchy request.');
 const d=await request(token,'',{levels,path,filters,limit:10},signal);
 if(!Array.isArray(d.levels)||!Array.isArray(d.path)||JSON.stringify(d.levels)!==JSON.stringify(levels)||JSON.stringify(d.path)!==JSON.stringify(path)||d.booking_confirmed!==false||!count(d.total_matches)||!count(d.unclassified_count)||!Array.isArray(d.groups)||d.groups.length>100||!Array.isArray(d.records)||d.records.length>10)throw Error('Invalid catalogue result.');
 const total=d.total_matches,unclassified=d.unclassified_count;
 if(path.length<levels.length){
  if(d.next_field!==levels[path.length]||d.records.length||!d.groups.every(g=>object(g)&&plain(g.value)&&count(g.count)&&g.count>0)||new Set(d.groups.map(g=>g.value)).size!==d.groups.length||d.groups.reduce((sum,g)=>sum+g.count,0)+unclassified!==total)throw Error('Invalid category counts.');
 }else if(d.next_field!==null||d.groups.length||unclassified!==0||d.records.length!==Math.min(10,total)||!d.records.every(r=>object(r)&&plain(r.record_id,255)&&object(r.raw_attributes))||new Set(d.records.map(r=>String(r.record_id).toLowerCase())).size!==d.records.length)throw Error('Invalid property records.');
 return {levels:[...levels],path:[...path],total_matches:total,next_field:d.next_field as string|null,groups:d.groups,unclassified_count:unclassified,records:d.records,booking_confirmed:false};
}
