import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {hierarchyOptions,browseHierarchy} from '../src/lib/company-hierarchy-client.ts';
const options={hierarchy_fields:['City','Property_Type'],filter_fields:['Price','City']};
const levels=['City','Property_Type'];const filters={Price:{'<=':4000000}};
const root={levels,path:[],total_matches:3,next_field:'City',groups:[{value:'Bangalore',count:2}],unclassified_count:1,records:[],booking_confirmed:false};
const leaf={levels,path:['Bangalore','Apartment'],total_matches:1,next_field:null,groups:[],unclassified_count:0,records:[{record_id:'A-1',raw_attributes:{City:'Bangalore',Price:3000000}}],booking_confirmed:false};
const old=globalThis.fetch;let calls=[],n=0;
function reply(d,status=200){calls=[];globalThis.fetch=async (url,opts)=>{calls.push({url,opts});return new Response(JSON.stringify(d),{status});};}
async function test(name,fn){await fn();n++;console.log('[PASS] '+name);}
try{
 await test('Approved metadata only, authorized GET',async()=>{reply({...options,private:'ignored'});assert.deepEqual(await hierarchyOptions('token'),options);assert.ok(calls[0].url.endsWith('/catalogue-hierarchy/fields'));assert.equal(calls[0].opts.method,'GET');assert.equal(calls[0].opts.headers.Authorization,'Bearer token');assert.equal(calls[0].opts.redirect,'error');assert.equal(calls[0].opts.cache,'no-store');});
 await test('Root counts and exact filter submission',async()=>{reply(root);const signal=new AbortController().signal;assert.deepEqual(await browseHierarchy('token',levels,[],filters,options,signal),root);assert.deepEqual(JSON.parse(calls[0].opts.body),{levels,path:[],filters,limit:10});assert.equal(calls[0].opts.signal,signal);assert.equal(calls[0].opts.credentials,'omit');});
 await test('Leaf records and same filters',async()=>{reply(leaf);assert.deepEqual(await browseHierarchy('token',levels,leaf.path,filters,options),leaf);assert.deepEqual(JSON.parse(calls[0].opts.body).filters,filters);});
 for(const invalid of [{...options,hierarchy_fields:['City','City']},{...options,filter_fields:[123]}])await test('Reject malformed metadata',async()=>{reply(invalid);await assert.rejects(hierarchyOptions('token'));});
 for(const invalid of [{...root,booking_confirmed:true},{...root,total_matches:5},{...root,next_field:'Secret'},{...root,groups:[{value:'Bangalore',count:1},{value:'Bangalore',count:1}]},{...root,path:['other']},{...root,records:leaf.records},{...root,unclassified_count:-1}])await test('Reject inconsistent root response',async()=>{reply(invalid);await assert.rejects(browseHierarchy('token',levels,[],filters,options));});
 for(const invalid of [{...leaf,records:[]},{...leaf,records:[{record_id:'',raw_attributes:{}}]},{...leaf,next_field:'City'}])await test('Reject malformed leaves',async()=>{reply(invalid);await assert.rejects(browseHierarchy('token',levels,leaf.path,filters,options));});
 for(const [l,p,f] of [[['Secret'],[],{}],[['City','City'],[],{}],[levels,['A','B','C'],{}],[levels,[],{Secret:{'==':'x'}}]])await test('Reject unapproved inputs before fetch',async()=>{reply(root);await assert.rejects(browseHierarchy('token',l,p,f,options));assert.equal(calls.length,0);});
 await test('Reject changed access without exposing detail',async()=>{reply({detail:'private'},403);await assert.rejects(hierarchyOptions('token'),e=>!e.message.includes('private'));});
 await test('Protected route and current-session guard',async()=>{const s=readFileSync(new URL('../src/components/CatalogueHierarchy.tsx',import.meta.url),'utf8');const p=readFileSync(new URL('../src/app/customer/catalogue/page.tsx',import.meta.url),'utf8');assert.ok(p.includes('ProtectedRoute'));assert.ok(s.includes('getStoredSession()'));assert.ok(s.includes('active.current?.abort()'));assert.ok(s.includes('result.path.slice(0,-1),applied'));assert.ok(s.includes('[...result.path,g.value],applied'));});
 console.log(`Catalogue hierarchy UI: ${n}/${n} checks passed`);
}finally{globalThis.fetch=old;}
