import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const client = fs.readFileSync(path.join(root, "src/lib/voice-client.ts"), "utf8");
const robot = fs.readFileSync(path.join(root, "src/lib/robot-state-machine.ts"), "utf8");

assert.match(client, /case "language_changed"/);
assert.match(client, /this\.language = msg\.language/);
assert.match(client, /this\.onLanguageChange\?\.\(this\.language, this\.voiceId\)/);
assert.match(client, /msg\.data\?\.saved === true/);
assert.doesNotMatch(client, /case "site_visit_booked"/, "Booking confirmation must use the tool result once");
assert.match(robot, /eventData\.data\?\.saved === true/);

console.log("PASS: Voice language updates are consumed and unsaved bookings cannot trigger confirmed UI state.");
