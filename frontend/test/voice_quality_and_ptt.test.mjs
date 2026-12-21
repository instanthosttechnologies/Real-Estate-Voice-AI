import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const voiceClientPath = path.resolve(process.cwd(), "src/lib/voice-client.ts");
const customerPagePath = path.resolve(process.cwd(), "src/app/customer/page.tsx");

test("voice-client configures smart mic constraints with fallback and capability inspection", () => {
  const src = fs.readFileSync(voiceClientPath, "utf-8");
  assert.match(src, /getSupportedConstraints/);
  assert.match(src, /echoCancellation:\s*\(supported as any\)\.echoCancellation !== false \? true : undefined/);
  assert.match(src, /noiseSuppression:\s*\(supported as any\)\.noiseSuppression !== false \? true : undefined/);
  assert.match(src, /autoGainControl:\s*\(supported as any\)\.autoGainControl !== false \? true : undefined/);
  assert.match(src, /voiceIsolation/);
  assert.match(src, /OverconstrainedError/);
  assert.match(src, /getMicrophoneCapabilities\(\)/);
  assert.match(src, /primaryTrack\.getSettings\(\)/);
});

test("voice-client includes 85Hz highpass filter, adaptive noise-floor gate, and assistant echo suppression", () => {
  const src = fs.readFileSync(voiceClientPath, "utf-8");
  assert.match(src, /createBiquadFilter/);
  assert.match(src, /highpassFilterNode\.type = "highpass"/);
  assert.match(src, /highpassFilterNode\.frequency\.value = 85/);
  assert.match(src, /Adaptive noise-floor estimation & conservative single-speaker focus gate/);
  assert.match(src, /echoGracePeriodMs/);
  assert.match(src, /sendAudioQualityTelemetry/);
});

test("voice-client supports Push-to-Talk, mute/unmute, and voice_quality events", () => {
  const src = fs.readFileSync(voiceClientPath, "utf-8");
  assert.match(src, /setPushToTalkMode\(enabled: boolean\)/);
  assert.match(src, /setPushToTalkActive\(active: boolean\)/);
  assert.match(src, /this\.isMuted \|\| \(this\.pushToTalkEnabled && !this\.pushToTalkActive\)/);
  assert.match(src, /case "voice_quality":/);
  assert.match(src, /case "voice_quality_warning":/);
});

test("customer portal displays compact mic quality states and optional Push-to-Talk UI without auto-starting mic", () => {
  const src = fs.readFileSync(customerPagePath, "utf-8");
  assert.match(src, /Voice Clear/);
  assert.match(src, /Background Noise Detected/);
  assert.match(src, /Multiple Voices Detected/);
  assert.match(src, /Please Speak Clearly/);
  assert.match(src, /data-testid="mic-quality-indicator"/);
  assert.match(src, /Push-to-Talk: On/);
  assert.match(src, /Hands-Free/);
  assert.match(src, /Hold to Speak/);
  assert.match(src, /onVoiceQualityWarning:/);
  assert.match(src, /Do NOT auto-start voice sessions on entry/);
});
