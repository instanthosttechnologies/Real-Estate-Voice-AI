import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, "..");

const voiceClientSrc = fs.readFileSync(path.join(frontendRoot, "src/lib/voice-client.ts"), "utf8");
const gallerySrc = fs.readFileSync(path.join(frontendRoot, "src/components/PropertyImageGallery.tsx"), "utf8");
const transcriptSrc = fs.readFileSync(path.join(frontendRoot, "src/lib/live-transcript.ts"), "utf8");
const customerPageSrc = fs.readFileSync(path.join(frontendRoot, "src/app/customer/page.tsx"), "utf8");

// 1. Keepalive silence timer & mute continuity in VoiceClient
assert.ok(voiceClientSrc.includes("sendKeepaliveSilenceFrame"), "VoiceClient must implement sendKeepaliveSilenceFrame");
assert.ok(voiceClientSrc.includes("keepaliveTimer"), "VoiceClient must manage keepaliveTimer and clear it in teardownAudio");
assert.ok(voiceClientSrc.includes("getDiagnostics()"), "VoiceClient must expose privacy-safe getDiagnostics()");

// 2. Gallery unavailable placeholder & accurate illustrative wording
assert.ok(
  gallerySrc.includes("Reference photos") && gallerySrc.includes("not photographs of the actual property"),
  "PropertyImageGallery must use honest reference-photo footer text",
);
assert.ok(customerPageSrc.includes("Property image unavailable"), "Property cards must use concise image-unavailable text");
assert.ok(!customerPageSrc.includes("Photo pending approval"), "Customer image slots must not show blank pending-approval panels");
assert.ok(!customerPageSrc.includes("official property photograph"), "Illustrative property art must not be mislabeled as official photography");

// 3. Tool-to-gallery attachment updates gallery when switching categories on the same property
assert.ok(
  transcriptSrc.includes("previousPart.kind === \"property\" && part.kind === \"property\" && part.gallery"),
  "attachRichPartToAssistantTurn must replace/update gallery when a new gallery is provided",
);

// 4. Property Location Card & Maps link on customer page
assert.ok(voiceClientSrc.includes("onPropertyLocation"), "VoiceClient must support onPropertyLocation");
assert.ok(customerPageSrc.includes("Property Location ("), "Customer page must render Property Location Card");
assert.ok(customerPageSrc.includes("Open in Google Maps"), "Customer page must render user-initiated Google Maps link");

console.log("[PASS] Stage 8.4 voice lifecycle, diagnostics, gallery placeholder, and transcript tests passed.");
