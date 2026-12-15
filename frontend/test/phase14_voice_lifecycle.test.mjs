import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
// Load the actual VoiceClient, resolving its extensionless application import
// only in this isolated test. No browser, AWS or real microphone is used.
const url = new URL('../src/lib/voice-client.ts', import.meta.url);
const lip = new URL('../src/lib/audio-lip-sync.ts', import.meta.url).href;
const source = readFileSync(url, 'utf8').replace('"./audio-lip-sync"', JSON.stringify(lip));
const {VoiceClient} = await import('data:text/javascript;base64,' + Buffer.from(stripTypeScriptTypes(source)).toString('base64'));
class FakeSocket {
  static OPEN=1; static CONNECTING=0; static CLOSED=3;
  static instances=[];
  readyState=0;
  constructor(){FakeSocket.instances.push(this);}
  sent=[];
  send(data){this.sent.push(data);}
  close(){this.readyState=3;}
}
globalThis.WebSocket=FakeSocket;
const opts = {sessionId:'synthetic',accessToken:'synthetic',wsUrl:'ws://localhost:8001/api/v1/ws/voice'};
const errors=[];
const client=new VoiceClient({...opts,onError:e=>errors.push(e)});
await client.start();
let socket=FakeSocket.instances.at(-1);
socket.readyState=1;
socket.onopen();
// Model a successfully established connection without browser audio.
client.isConnected=true; client.wasEverConnected=true;
client.setState('listening');
// Late Blob audio must not escape the stopped session.
let release;
class DeferredBlob extends Blob {arrayBuffer(){return new Promise(r=>{release=r;});}}
let plays=0;client.playAudioChunk=()=>{plays++};
const pending=socket.onmessage({data:new DeferredBlob([])});
client.stop(); release(new ArrayBuffer(2)); await pending;
assert.equal(plays,0);
assert.equal(client.getState(),'completed');
console.log('[PASS] Actual VoiceClient drops delayed Blob audio after stop');
const second=new VoiceClient({...opts,onError:e=>errors.push(e)});
await second.start(); socket=FakeSocket.instances.at(-1);
second.isConnected=true; second.wasEverConnected=true; second.setState('listening');
socket.readyState=3;socket.onclose({code:1006,reason:'',wasClean:false});
assert.equal(second.getState(),'error');
assert.match(errors.at(-1),/start a new conversation/);
assert.equal(second.reconnectTimer,null);
console.log('[PASS] Actual VoiceClient surfaces interrupted session without unsafe replay');
second.stop();
const third=new VoiceClient({...opts,onError:e=>errors.push(e)});
globalThis.WebSocket=class extends FakeSocket {constructor(){throw new Error('invalid URL')}};
await third.start();
assert.equal(third.getState(),'error');
assert.match(errors.at(-1),/could not be opened/);
assert.equal(third.initTimeoutTimer,null);
console.log('[PASS] Actual VoiceClient handles synchronous WebSocket constructor failure');
third.stop();
// Simulate pending getUserMedia and end the conversation before permission resolves.
globalThis.WebSocket=FakeSocket;
const fourth=new VoiceClient(opts);
await fourth.start();
fourth.isConnected=true;
let resolveMic, stops=0, calls=0;
Object.defineProperty(globalThis,'navigator',{configurable:true,value:{mediaDevices:{getUserMedia(){calls++;return new Promise(r=>{resolveMic=r;})}}}});
const mic=fourth.initializeMicrophone();
await fourth.initializeMicrophone(); assert.equal(calls,1);
fourth.stop(); resolveMic({getTracks(){return [{stop(){stops++}}]}}); await mic;
assert.equal(stops,1); assert.equal(fourth.mediaStream,null);
console.log('[PASS] Actual VoiceClient releases late microphone permission and suppresses duplicate request');

// A negotiated read-recovery retries only authentication, not previously sent commands.
const verification=[];
const recover=new VoiceClient({...opts,onError:e=>errors.push(e),onBookingVerification:e=>verification.push(e)});
await recover.start();
let originalSocket=FakeSocket.instances.at(-1);
originalSocket.readyState=1; originalSocket.onopen();
recover.handleControlMessage({type:'session_started',provider:'mock',read_recovery_supported:true,read_context_restored:false});
recover.setState('listening');
recover.handleControlMessage({type:'booking_otp_required',challenge_id:'retired'});
originalSocket.send(JSON.stringify({type:'booking_otp',challenge_id:'retired',code:'123456'}));
const errorCount=errors.length;
originalSocket.onerror();
assert.equal(errors.length,errorCount);
originalSocket.readyState=3; originalSocket.onclose({code:1006,reason:'',wasClean:false});
assert.equal(recover.getState(),'connecting');
assert.equal(verification.at(-1).status,'expired');
await new Promise(r=>setTimeout(r,1600));
const replacement=FakeSocket.instances.at(-1);
assert.notEqual(replacement,originalSocket);
replacement.readyState=1;replacement.onopen();
assert.equal(replacement.sent.length,1);
assert.equal(JSON.parse(replacement.sent[0]).resume_read_context,true);
assert.equal(JSON.parse(replacement.sent[0]).type,'auth');
recover.handleControlMessage({type:'session_started',provider:'mock',read_recovery_supported:false,read_context_restored:true});
assert.equal(recover.isConnected,true);
recover.setState('listening');
replacement.readyState=3;replacement.onclose({code:1006,reason:'',wasClean:false});
assert.equal(recover.getState(),'error');assert.equal(recover.reconnectTimer,null);
recover.stop();
console.log('[PASS] Negotiated read-only recovery uses one new auth handshake, expires OTP, and does not replay commands');

const cancel=new VoiceClient(opts);
await cancel.start();
const cancelSocket=FakeSocket.instances.at(-1);
cancelSocket.readyState=1;cancelSocket.onopen();
cancel.handleControlMessage({type:'session_started',provider:'mock',read_recovery_supported:true});
cancel.setState('listening');
cancelSocket.readyState=3;cancelSocket.onclose({code:1006,reason:'',wasClean:false});
const socketCount=FakeSocket.instances.length;
assert.notEqual(cancel.reconnectTimer,null);
cancel.stop();
await new Promise(r=>setTimeout(r,1600));
assert.equal(FakeSocket.instances.length,socketCount);
assert.equal(cancel.getState(),'completed');
console.log('[PASS] Explicit stop cancels pending read-only reconnect');

const refused=new VoiceClient({...opts,onError:e=>errors.push(e)});
await refused.start();
refused.resumeReadContext=true;
refused.handleControlMessage({type:'session_started',provider:'mock',read_context_restored:false});
assert.equal(refused.getState(),'error');assert.equal(refused.isConnected,false);
assert.match(errors.at(-1),/did not confirm/);
refused.stop();
console.log('[PASS] Browser rejects a fresh session masquerading as restored context');
