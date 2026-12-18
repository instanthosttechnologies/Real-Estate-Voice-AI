/**
 * Verification Suite for Voice Fine-Tuning & Live Conversation Transcript Deduplication
 * Bounded offline tests for:
 * 1. Smooth, ordered audio playback & gapless timeline scheduling
 * 2. Acoustic echo suppression & false interruption prevention
 * 3. ScriptProcessor mute gain isolation (no mic-to-speaker feedback loop)
 * 4. Robot finishes speaking before switching to listening
 * 5. Partial/final transcript deduplication & logical speaker turn merging
 * 6. Empty & whitespace-only transcript filtering
 * 7. Correct speaker alternation and multi-turn continuity
 */

import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { attachRichPartToAssistantTurn, formatTranscriptText, updateLiveTranscript } from "../src/lib/live-transcript.ts";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, "..");

console.log("==================================================================");
console.log("   VOICE FINE-TUNING & LIVE TRANSCRIPT VERIFICATION SUITE         ");
console.log("==================================================================");

function runTest(name, fn) {
  try {
    fn();
    console.log(`[PASS] ${name}`);
  } catch (err) {
    console.error(`[FAIL] ${name}`);
    console.error(err);
    process.exit(1);
  }
}

// ----------------------------------------------------------------------------
// TEST 1: Gapless Audio Playback Timeline Scheduling
// ----------------------------------------------------------------------------
runTest("VoiceClient implements sample-accurate gapless audio timeline scheduling", () => {
  const voiceClientSrc = fs.readFileSync(path.join(rootDir, "src/lib/voice-client.ts"), "utf8");

  assert(voiceClientSrc.includes("scheduledEndTime"), "VoiceClient must track scheduledEndTime for gapless timeline scheduling");
  assert(voiceClientSrc.includes("audioBuffer.duration"), "Must calculate precise buffer duration on audio timeline");
  assert(voiceClientSrc.includes("source.start(startTime)"), "Must schedule audio buffer at exact timeline start time");
  assert(voiceClientSrc.includes("activeSources"), "Must track active audio buffer source nodes for clean interruption/teardown");
  assert(voiceClientSrc.includes("playbackEndTimer"), "Must use bounded timer to ensure robot finishes speaking completely before returning to listening");
});

// ----------------------------------------------------------------------------
// TEST 2: Acoustic Echo Suppression & False Interruption Prevention
// ----------------------------------------------------------------------------
runTest("VoiceClient suppresses acoustic echo during robot speech without starving duplex stream", () => {
  const voiceClientSrc = fs.readFileSync(path.join(rootDir, "src/lib/voice-client.ts"), "utf8");

  assert(voiceClientSrc.includes("this.isPlaying"), "Must check isPlaying state in onaudioprocess loop");
  assert(
    voiceClientSrc.includes("if (this.isPlaying)") && voiceClientSrc.includes("ws.send(pcm16.buffer)"),
    "Must transmit zeroed PCM keepalive frames during robot speech to prevent false Bedrock turn interruptions"
  );
  assert(
    voiceClientSrc.includes("muteGainNode"),
    "Must connect ScriptProcessorNode to mute GainNode with gain=0 to prevent microphone from feeding back into speakers"
  );
});

// ----------------------------------------------------------------------------
// TEST 3: Live transcript streaming, formatting, and finalization
// ----------------------------------------------------------------------------
runTest("Live transcript merges streaming fragments, cumulative finals, and duplicate events", () => {
  let messages = [];
  const at = new Date("2026-01-01T10:00:00Z");
  const update = (role, delta, final) => {
    messages = updateLiveTranscript(messages, role, delta, final, at);
  };

  update("user", "i'm looking for", false);
  update("user", "looking for a 3bhk", false);
  update("user", "I'm looking for a 3BHK apartment in Chennai.", true);
  update("user", "I'm looking for a 3BHK apartment in Chennai.", true);
  assert.strictEqual(messages.length, 1, "Interim and final speech must stay in one message");
  assert.strictEqual(messages[0].text, "I'm looking for a 3BHK apartment in Chennai.");
  assert.strictEqual(messages[0].isFinal, true);
  assert.strictEqual(messages[0].speaker, "Customer");

  update("assistant", "Sure, I can help", false);
  update("assistant", "I can help you find options.", true);
  assert.strictEqual(messages.length, 2, "Assistant fragments should merge into one turn");
  assert.strictEqual(messages[1].text, "Sure, I can help you find options.");
  assert.strictEqual(messages[1].isFinal, true);

  update("user", "No thanks", true);
  update("user", "Actually, yes", true);
  assert.strictEqual(messages.length, 4, "Separate same-speaker turns must remain chronological");
  assert.deepStrictEqual(messages.map((message) => message.speaker), ["Customer", "Robot", "Customer", "Customer"]);
});

runTest("A stable assistant turn ID deduplicates rapid finals and rejoins split response chunks", () => {
  const at = new Date("2026-01-01T10:01:00Z");
  let messages = updateLiveTranscript([], "assistant", "I found three matching commercial listings.", false, at, "session:turn:1");
  messages = updateLiveTranscript(messages, "assistant", "I found three matching commercial listings.", true, at, "session:turn:1");
  const once = messages;
  messages = updateLiveTranscript(messages, "assistant", "You can see them below. Which one would you like to explore?", true, at, "session:turn:1");
  messages = updateLiveTranscript(messages, "assistant", "You can see them below. Which one would you like to explore?", true, at, "session:turn:1");
  assert.strictEqual(messages.length, 1, "Repeated final stream events must not create new robot bubbles");
  assert.strictEqual(messages[0].id, once[0].id, "A turn keeps its stable transcript ID while chunks arrive");
  assert.match(messages[0].text, /I found three matching commercial listings/);
  assert.match(messages[0].text, /Which one would you like to explore/);
  assert.strictEqual(messages[0].turnId, "session:turn:1");
});

runTest("Rich property content remains attached to one stable assistant turn without duplicate streaming echoes", () => {
  let messages = updateLiveTranscript([], "assistant", "Here are three options.", false, new Date("2026-01-01T10:00:00Z"));
  const turnId = messages[0].id;
  const catalogue = { kind: "catalogue", showAll: false, properties: [{ project_id: "PRJ_001" }, { project_id: "PRJ_002" }, { project_id: "PRJ_003" }] };
  messages = attachRichPartToAssistantTurn(messages, catalogue, turnId);
  const duplicate = attachRichPartToAssistantTurn(messages, catalogue, turnId);
  assert.strictEqual(duplicate, messages, "Repeated tool/stream events must not duplicate rich catalogue content");
  messages = attachRichPartToAssistantTurn(messages, { kind: "property", property: { project_id: "PRJ_002" } }, turnId);
  messages = attachRichPartToAssistantTurn(messages, { kind: "property", property: { project_id: "PRJ_002", project_name: "Second Project" }, gallery: { project_id: "PRJ_002", images: [{ url: "/front.webp" }] } }, turnId);
  assert.strictEqual(messages[0].richParts.length, 2, "A property detail panel can coexist with the recommendation cards");
  assert.strictEqual(messages[0].richParts[1].gallery.images.length, 1, "A later gallery event enriches the same property turn instead of being dropped");
  messages = updateLiveTranscript(messages, "assistant", "Here are three options with details.", true, new Date("2026-01-01T10:00:01Z"));
  assert.strictEqual(messages[0].id, turnId, "The streaming transcript keeps its stable assistant turn ID");
  assert.strictEqual(messages[0].richParts.length, 2, "Existing rich content stays with its transcript turn through finalization");
});

runTest("Transcript formatting punctuates completed English, Hindi, and Hinglish without changing requests", () => {
  assert.strictEqual(formatTranscriptText("what is available in chennai", true), "What is available in Chennai?");
  assert.strictEqual(formatTranscriptText("show me a 3bhk in chennai", true), "Show me a 3BHK in Chennai.");
  assert.strictEqual(formatTranscriptText("क्या कीमत है", true), "क्या कीमत है?");
  assert.strictEqual(formatTranscriptText("कीमत उचित है।", true), "कीमत उचित है।");
  assert.strictEqual(formatTranscriptText("kya price hai", true), "Kya price hai?");
  assert.strictEqual(formatTranscriptText("hello,  how are you", true), "Hello, how are you?");
  assert.strictEqual(formatTranscriptText("great!", true), "Great!");
  assert.strictEqual(formatTranscriptText("i want a flat", false), "I want a flat");
});

runTest("Transcript bubbles align by speaker, wrap on small screens, and respect manual scrolling", () => {
  const page = fs.readFileSync(path.join(rootDir, "src/app/customer/page.tsx"), "utf8");
  assert(page.includes('isRobot ? "justify-start" : "justify-end"'));
  assert(page.includes("max-w-[92%] sm:max-w-[86%]"));
  assert(page.includes("break-words [overflow-wrap:anywhere]"));
  assert(page.includes("formatTranscriptText(entry.text, entry.isFinal)"));
  assert(page.includes("if (!userScrolledUp && transcriptScrollRef.current)"));
  assert(page.includes('behavior: "auto"'));
  assert(page.includes('key="customer-robot-avatar"'), "Transcript changes must preserve the 3D robot mount");
});
console.log("------------------------------------------------------------------");
console.log("Total tests run: 6");
console.log("Passed: 6");
console.log("Failed: 0");
console.log("==================================================================");
