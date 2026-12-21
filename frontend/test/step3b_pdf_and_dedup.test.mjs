import assert from "node:assert/strict";
import { buildConversationPdf } from "../src/lib/conversation-pdf.ts";
import { attachRichPartToAssistantTurn, richPartIdentityKey } from "../src/lib/live-transcript.ts";

// 1. PDF handles null profile, invalid startedAt, unicode INR, and malformed richParts cleanly
const doc = buildConversationPdf({
  entries: [
    { id: "1", role: "user", speaker: "Customer", text: "Show me villas in Chennai", timestamp: "11:05:52", isFinal: true },
    {
      id: "2",
      role: "assistant",
      speaker: "Robot",
      text: "Here are 4 villas starting at ₹1.28 crore.",
      timestamp: "11:06:05",
      isFinal: true,
      turnId: "turn:1",
      richParts: [
        {
          kind: "catalogue",
          showAll: true,
          properties: [
            { project_id: "BM-0101", project_name: "Pearl Villa Enclave", city: "Chennai", indicative_demo_price_label: "₹1.285 crore" },
            { project_id: "BM-0101", project_name: "Pearl Villa Enclave", city: "Chennai", indicative_demo_price_label: "₹1.285 crore" },
            { project_id: "BM-0116", project_name: "Olive Villas", city: "Chennai" },
          ],
        },
        {
          kind: "property",
          property: { project_id: "BM-0013", project_name: "Southpoint Court", indicative_price_display: "₹95 lakh" },
          gallery: { images: [{ label: "Front Elevation" }, { label: "Exterior View 1" }] },
        },
      ],
    },
  ],
  sessionId: "customer_session_1797226545184",
  startedAt: new Date("invalid-date"),
  profile: null,
  fallbackName: "Shyam",
});
const pdfOut = doc.output();
assert.ok(pdfOut.includes("customer_session_1797226545184"));
assert.ok(pdfOut.includes("INR 1.28 crore"));
assert.ok(pdfOut.includes("Front Elevation, Exterior View 1"));

// 2. Duplicate property card suppression across same & adjacent assistant turns without intervening search
let msgs = [
  { id: "u1", role: "user", speaker: "Customer", text: "Show villas", timestamp: "11:06", isFinal: true, turnId: "t1" },
  { id: "a1", role: "assistant", speaker: "Robot", text: "Found 4 villas", timestamp: "11:06", isFinal: true, turnId: "t1" },
  { id: "a2", role: "assistant", speaker: "Robot", text: "Which one?", timestamp: "11:06", isFinal: true, turnId: "t2" },
];
const catPart = { kind: "catalogue", showAll: true, properties: [{ project_id: "BM-0101" }, { project_id: "BM-0116" }] };
msgs = attachRichPartToAssistantTurn(msgs, catPart, "a1", "t1");
assert.equal(msgs[1].richParts.length, 1);
// Adjacent assistant turn without intervening user turn must not duplicate identical catalogue
msgs = attachRichPartToAssistantTurn(msgs, catPart, "a2", "t2");
assert.equal(msgs[2].richParts ?? undefined, undefined);
// Genuinely new search after a user turn IS allowed to display the same property again
msgs.push({ id: "u2", role: "user", speaker: "Customer", text: "Show Chennai villas again", timestamp: "11:09", isFinal: true, turnId: "t3" });
msgs.push({ id: "a3", role: "assistant", speaker: "Robot", text: "Here they are again", timestamp: "11:09", isFinal: true, turnId: "t3" });
msgs = attachRichPartToAssistantTurn(msgs, catPart, "a3", "t3");
assert.equal(msgs[4].richParts.length, 1);
assert.equal(richPartIdentityKey(catPart), "catalogue:BM-0101,BM-0116");

console.log("PASS: Step 3B PDF null-safety, sanitization, and idempotent property card deduplication verified.");
