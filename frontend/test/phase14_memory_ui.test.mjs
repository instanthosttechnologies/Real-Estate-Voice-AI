import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildFilters,loadMemory,saveMemory,deleteMemory,purgeExpired,recallMemory,memoryFields} from '../src/lib/company-memory-client.ts';
let count=0;
const test=async(name,fn)=>{await fn();count++;console.log('[PASS] '+name);};
const original=globalThis.fetch;
try{
 await test('numeric explicit filters',()=>assert.equal(buildFilters([{field:'Price',op:'<=',value:'5000000'}],['Price']).Price['<='],5000000));
 await test('unknown field rejected',()=>assert.throws(()=>buildFilters([{field:'Secret',op:'==',value:'value'}],['Price'])));
 await test('duplicate conditions rejected',()=>assert.throws(()=>buildFilters([{field:'Price',op:'<=',value:'5'},{field:'Price',op:'<=',value:'6'}],['Price'])));
 await test('invalid numeric rejected',()=>assert.throws(()=>buildFilters([{field:'Price',op:'<=',value:'1e9'}],['Price'])));
 await test('contact email rejected',()=>assert.throws(()=>buildFilters([{field:'City',op:'==',value:'a@b.com'}],['City'])));
 await test('Unicode letters and numbers remain supported',()=>assert.equal(buildFilters([{field:'City',op:'==',value:'東京 2'}],['City']).City['=='],'東京 2'));
 await test('unapproved symbols remain rejected',()=>{for(const value of ['City 🚀','City <tag>','City\nOther'])assert.throws(()=>buildFilters([{field:'City',op:'==',value}],['City']));});
 await test('consent required before any request',async()=>{globalThis.fetch=()=>{throw Error('unexpected fetch');};await assert.rejects(saveMemory('test',{},false),/consent/);await assert.rejects(deleteMemory('test',false),/deletion/);await assert.rejects(recallMemory('test',false),/recall/);await assert.rejects(purgeExpired('test',false),/deletion/);});
 const respond=data=>new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
 await test('authenticated approved field request',async()=>{globalThis.fetch=(url,opts)=>{assert.ok(url.endsWith('/fields'));assert.equal(opts.headers.Authorization,'Bearer synthetic');assert.equal(opts.redirect,'error');assert.equal(opts.cache,'no-store');assert.equal(opts.credentials,'omit');return respond({fields:['Price']});};assert.deepEqual(await memoryFields('synthetic'),['Price']);});
 await test('save sends explicit confirmation',async()=>{globalThis.fetch=(url,opts)=>{assert.equal(opts.method,'POST');assert.deepEqual(JSON.parse(opts.body),{filters:{Price:{'<=':5}},confirmed_save:true});return respond({saved:true,automatically_applied:false});};await saveMemory('synthetic',{Price:{'<=':5}},true);});
 await test('load rejects implicit application',async()=>{globalThis.fetch=()=>respond({filters:{Price:{'<=':5}},expires_at:123,automatically_applied:true});await assert.rejects(loadMemory('synthetic'));});
 await test('recall rejects booking result',async()=>{globalThis.fetch=()=>respond({saved_search_used:true,booking_confirmed:true,records:[],total_matches:0});await assert.rejects(recallMemory('synthetic',true));});
 await test('purge only explicit endpoint',async()=>{globalThis.fetch=(url,opts)=>{assert.ok(url.endsWith('/purge-expired'));assert.deepEqual(JSON.parse(opts.body),{confirmed_delete:true});return respond({purged:false});};assert.equal(await purgeExpired('synthetic',true),false);});
 await test('protected page and session cleanup',()=>{const page=readFileSync('src/app/customer/search-memory/page.tsx','utf8');const component=readFileSync('src/components/SearchMemory.tsx','utf8');assert.ok(page.includes('allowedRoles={["customer"]}'));assert.ok(component.includes('active.current?.abort()')&&component.includes('getStoredSession()')&&component.includes('setResult(null)')&&component.includes('Review storage consent'));});
}finally{globalThis.fetch=original;}
console.log(`${count} memory UI checks passed.`);
