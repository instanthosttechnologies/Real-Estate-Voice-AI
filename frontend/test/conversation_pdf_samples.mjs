import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const artifacts = path.join(root, "test-artifacts");
fs.mkdirSync(artifacts, { recursive: true });
const { buildConversationPdf } = await import("../src/lib/conversation-pdf.ts");

const base = {
  sessionId: "sample-conversation-001",
  startedAt: new Date("2026-12-07T10:00:00Z"),
  profile: {},
};
const short = buildConversationPdf({
  ...base,
  entries: [
    { id: "1", role: "user", speaker: "Customer", text: "Which homes have a clubhouse?", timestamp: "10:00", isFinal: true },
    {
      id: "2", role: "assistant", speaker: "Robot", text: "Southpoint Court has a clubhouse.", timestamp: "10:01", isFinal: true,
      richParts: [
        { kind: "property", property: { project_id: "BM-0013", project_name: "Southpoint Court", city: "Bengaluru" } },
        { kind: "visitor_pass", booking: { booking_status: "confirmed", visiting_id: "VIS-SAMPLE-001", property_name: "Southpoint Court", property_address: "Example Road", visit_date: "2026-12-17", visit_time: "03:00 PM - 04:00 PM" } },
      ],
    },
  ],
});
const shortPdf = short.output();
for (const expected of ["Which homes have a clubhouse?", "Southpoint Court has a clubhouse.", "BM-0013", "VIS-SAMPLE-001", "Example Road", "03:00 PM - 04:00 PM", "Page 1 of 1"]) {
  assert.ok(shortPdf.includes(expected), `short PDF missing ${expected}`);
}
assert.equal(short.getNumberOfPages(), 1);
fs.writeFileSync(path.join(artifacts, "conversation-short.pdf"), Buffer.from(short.output("arraybuffer")));

const longEntries = [];
for (let i = 1; i <= 90; i += 1) {
  longEntries.push({
    id: `customer-${i}`, role: "user", speaker: "Customer", text: `Customer question ${i}: ${"please explain the verified property details, location, price, and available amenities. ".repeat(5)}`,
    timestamp: `Turn ${i}`, isFinal: true,
  });
  longEntries.push({
    id: `robot-${i}`, role: "assistant", speaker: "Robot", text: `Robot answer ${i}: ${"I will use only the verified catalogue details and will not invent unsupported facts. ".repeat(5)}`,
    timestamp: `Turn ${i}`, isFinal: true,
  });
}
const long = buildConversationPdf({ ...base, entries: longEntries });
const longPdf = long.output();
assert.ok(long.getNumberOfPages() >= 4, `expected multiple pages, got ${long.getNumberOfPages()}`);
assert.ok(longPdf.includes("Customer question 90:"));
assert.ok(longPdf.includes("Robot answer 90:"));
assert.ok(longPdf.includes(`Page ${long.getNumberOfPages()} of ${long.getNumberOfPages()}`));
assert.ok(!longPdf.toLowerCase().includes("system prompt"));
fs.writeFileSync(path.join(artifacts, "conversation-long.pdf"), Buffer.from(long.output("arraybuffer")));

console.log(`[PASS] Actual PDF helper generated short (1 page) and long (${long.getNumberOfPages()} pages) sample conversations with complete transcript content.`);
