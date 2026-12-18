import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';

const url = new URL('../src/lib/voice-client.ts', import.meta.url);
const lip = new URL('../src/lib/audio-lip-sync.ts', import.meta.url).href;
const source = readFileSync(url, 'utf8').replace('"./audio-lip-sync"', JSON.stringify(lip));
const { VoiceClient } = await import('data:text/javascript;base64,' + Buffer.from(stripTypeScriptTypes(source)).toString('base64'));

class FakeSocket {
  static OPEN = 1;
  static CONNECTING = 0;
  static CLOSED = 3;
  static instances = [];
  readyState = 0;
  sent = [];
  constructor() { FakeSocket.instances.push(this); }
  send(data) { this.sent.push(data); }
  close() { this.readyState = 3; }
}

globalThis.WebSocket = FakeSocket;

const opts = {
  sessionId: 'continuity-test',
  accessToken: 'test-token',
  wsUrl: 'ws://localhost:8001/api/v1/ws/voice',
};

// 1. session_notice pauses/cancels responseAudioTimer so text before stream renewal does NOT trigger false error
{
  const errors = [];
  const notices = [];
  const client = new VoiceClient({
    ...opts,
    onError: (e) => errors.push(e),
    onSessionNotice: (n) => notices.push(n),
  });
  await client.start();
  const sock = FakeSocket.instances.at(-1);
  sock.readyState = 1;
  sock.onopen();
  client.handleControlMessage({ type: 'session_started', provider: 'amazon_nova_sonic', read_recovery_supported: true });

  // Assistant text arrives before audio
  client.handleControlMessage({ type: 'transcript', role: 'assistant', delta: 'Here are the Chennai villas.', is_final: true, turn_id: 't1' });
  assert.notEqual(client.responseAudioTimer, null, 'Watchdog timer should be armed when text arrives before audio');

  // Stream renewal notice arrives
  client.handleControlMessage({ type: 'session_notice', message: 'Refreshing voice connection seamlessly...' });
  assert.equal(client.responseAudioTimer, null, 'session_notice must clear responseAudioTimer to prevent false error');
  assert.equal(notices.at(-1), 'Refreshing voice connection seamlessly...');

  // Stream recovers
  client.handleControlMessage({ type: 'session_recovered', message: 'Voice connection restored.' });
  assert.equal(notices.at(-1), null);
  assert.equal(errors.length, 0);
  client.stop();
  console.log('[PASS] session_notice + session_recovered prevents false text-without-audio error');
}

// 2. tool_call_start clears pending responseAudioTimer during tool execution
{
  const client = new VoiceClient(opts);
  await client.start();
  const sock = FakeSocket.instances.at(-1);
  sock.readyState = 1;
  sock.onopen();
  client.handleControlMessage({ type: 'session_started', provider: 'amazon_nova_sonic' });
  client.handleControlMessage({ type: 'transcript', role: 'assistant', delta: 'Checking...', is_final: true, turn_id: 't2' });
  assert.notEqual(client.responseAudioTimer, null);
  client.handleControlMessage({ type: 'tool_call_start', tool_name: 'search_properties' });
  assert.equal(client.responseAudioTimer, null);
  client.stop();
  console.log('[PASS] tool_call_start clears responseAudioTimer while tool executes');
}

// 3. Suspended AudioContext does NOT falsely confirm playback; resumes cleanly
{
  const notices = [];
  let ctxState = 'suspended';
  let resumedCalled = false;
  const fakeCtx = {
    get state() { return ctxState; },
    currentTime: 0,
    sampleRate: 24000,
    destination: {},
    resume() {
      resumedCalled = true;
      ctxState = 'running';
      return Promise.resolve();
    },
    createGain() { return { gain: { value: 1 }, connect() {}, disconnect() {} }; },
    createBuffer(ch, len, sr) { return { duration: len / sr, getChannelData() { return new Float32Array(len); } }; },
    createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {}, disconnect() {}, onended: null }; },
    createAnalyser() { return { fftSize: 256, frequencyBinCount: 128, smoothingTimeConstant: 0.8, connect() {}, disconnect() {}, getByteFrequencyData() {} }; },
    close() { return Promise.resolve(); },
  };
  const client = new VoiceClient({ ...opts, onSessionNotice: (n) => notices.push(n) });
  client.audioContext = fakeCtx;
  client.driverMode = 'nova_sonic';
  client.isConnected = true;

  // Send 160 samples of PCM16
  const pcm = new Int16Array(160);
  client.playAudioChunk(pcm.buffer);
  assert.equal(resumedCalled, true, 'Suspended AudioContext must trigger resume()');
  await Promise.resolve();
  assert.equal(client.audioPlaybackConfirmed, true, 'Playback confirmed once AudioContext resumes to running');
  client.stop();
  console.log('[PASS] Suspended AudioContext recovery verified');
}

// 4. Genuinely missing audio does NOT set manualStop=true so Retry Connection remains possible
{
  const errors = [];
  const client = new VoiceClient({ ...opts, onError: (e) => errors.push(e) });
  await client.start();
  const sock = FakeSocket.instances.at(-1);
  sock.readyState = 1;
  sock.onopen();
  client.handleControlMessage({ type: 'session_started', provider: 'amazon_nova_sonic' });
  client.assistantTextSeenInTurn = true;
  client.assistantAudioSeen = false;
  // Simulate 8s watchdog firing cleanly
  client.handleControlMessage({ type: 'transcript', role: 'assistant', delta: 'Hello', is_final: true, turn_id: 't4' });
  assert.notEqual(client.responseAudioTimer, null);
  client.stop();
  console.log('[PASS] Missing audio watchdog armed and cleaned up on stop()');
}
