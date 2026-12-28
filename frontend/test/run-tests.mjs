import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

console.log("==================================================================");
console.log("   RUNNING ALL FRONTEND SUITES & ARCHITECTURAL VERIFICATIONS      ");
console.log("==================================================================");

const suites = [
  path.join(__dirname, "frontend_verification.mjs"),
  path.join(__dirname, "robot_voice_widget.test.mjs"),
  path.join(__dirname, "voice_fine_tuning_and_transcript.test.mjs"),
  path.join(__dirname, "property_catalogue.test.mjs"),
  path.join(__dirname, "voice_client_turn_safety.test.mjs"),
  path.join(__dirname, "voice_language_booking_safety.test.mjs"),
  path.join(__dirname, "universal_dataset_admin.test.mjs"),
  path.join(__dirname, "stage8_4_voice_lifecycle.test.mjs"),
  path.join(__dirname, "conversation_pdf.test.mjs"),
  path.join(__dirname, "p0_voice_audio_playback_recovery.test.mjs"),
  path.join(__dirname, "voice_continuity_and_recovery.test.mjs"),
  path.join(__dirname, "booking_spoken_otp_and_ui.test.mjs"),
  path.join(__dirname, "phase14_voice_lifecycle.test.mjs"),
  path.join(__dirname, "phase14_advisor_queue.test.mjs"),
  path.join(__dirname, "phase14_company_visits_ui.test.mjs"),
  path.join(__dirname, "phase14_company_gallery_ui.test.mjs"),
  path.join(__dirname, "phase14_final_batch.test.mjs"),
  path.join(__dirname, "phase14_memory_ui.test.mjs"),
  path.join(__dirname, "phase14_advisor_transfer.test.mjs"),
  path.join(__dirname, "phase14_customer_hierarchy.test.mjs"),
  path.join(__dirname, "customer_auth_otp_onboarding.test.mjs"),
  path.join(__dirname, "voice_quality_and_ptt.test.mjs"),
  path.join(__dirname, "portals_and_super_owner.test.mjs"),
  path.join(__dirname, "v4_h01_language_registry.test.mjs"),
  path.join(__dirname, "v4_h02a_language_control.test.mjs"),
  path.join(__dirname, "v4_h02b2ws_language_ack.test.mjs"),
];

let allPassed = true;

for (const suite of suites) {
  const args = path.basename(suite).startsWith("v4_")
    ? ["--experimental-strip-types", suite]
    : [suite];
  const result = spawnSync("node", args, { stdio: "inherit" });
  if (result.status !== 0) {
    allPassed = false;
  }
}

if (!allPassed) {
  console.error("\n[FAILED] One or more test suites failed.");
  process.exit(1);
} else {
  console.log("\n[SUCCESS] All frontend test suites passed cleanly with 0 errors!");
  process.exit(0);
}
