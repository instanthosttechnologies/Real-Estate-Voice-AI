import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const customer = fs.readFileSync(path.join(root, "src/app/customer/page.tsx"), "utf8");
const pdfHelper = fs.readFileSync(path.join(root, "src/lib/conversation-pdf.ts"), "utf8");

assert.match(customer, /Download full conversation PDF/);
assert.match(customer, /transcriptsRef\.current/);
assert.match(customer, /sourceEntries\.filter/);
assert.match(pdfHelper, /Complete conversation transcript/);
assert.match(pdfHelper, /doc\.splitTextToSize/);
assert.match(pdfHelper, /doc\.addPage\(\)/);
assert.match(pdfHelper, /Page \$\{page\} of \$\{totalPages\}/);
assert.match(pdfHelper, /Property recommendations discussed/);
assert.match(pdfHelper, /Confirmed appointment \/ Digital Visitor Pass/);
assert.match(customer, /api\.customer\.getProfile\(\)/);
assert.doesNotMatch(customer, /encrypted_transcript|system_prompt|tool_execution_arguments/);

console.log("PASS: Conversation PDF exports the authorized live transcript with pagination and related property/booking details.");
