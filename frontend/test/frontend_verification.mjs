import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, "..");

console.log("==================================================================");
console.log("   PHASE 5 FRONTEND ARCHITECTURE & SECURITY VERIFICATION SUITE   ");
console.log("==================================================================");

let testsPassed = 0;
let testsFailed = 0;

function runTest(name, fn) {
  try {
    fn();
    console.log(`[PASS] ${name}`);
    testsPassed++;
  } catch (err) {
    console.error(`[FAIL] ${name}`);
    console.error(`       Error: ${err.message}`);
    testsFailed++;
  }
}

// ----------------------------------------------------------------------------
// TEST 1: Customer Onboarding & Disabled Public Registration
// ----------------------------------------------------------------------------
runTest("Customer onboarding replaces public registration with New and Existing Customer flows", () => {
  const registerSrc = fs.readFileSync(path.join(rootDir, "src/app/register/page.tsx"), "utf8");
  const pageSrc = fs.readFileSync(path.join(rootDir, "src/app/page.tsx"), "utf8");

  assert(registerSrc.includes('redirect("/")') && !registerSrc.includes("password"), "Public /register must redirect to / without password form");
  assert(pageSrc.includes("Customer Onboarding"), "Homepage must host Customer Onboarding");
  assert(pageSrc.includes("New Customer") && pageSrc.includes("Existing Customer"), "Both New Customer and Existing Customer options must exist");
  assert(pageSrc.includes("data-valid-tick") && (pageSrc.includes("Send OTP") || pageSrc.includes("Start Conversation")), "Blue validation ticks and primary submit button must exist");
  assert(!/<input[^>]*type="password"/i.test(pageSrc), "Customer onboarding must not require a password");
});

// ----------------------------------------------------------------------------
// TEST 2: WebSocket Initial Authentication Handshake (Zero Query-String Tokens)
// ----------------------------------------------------------------------------
runTest("WebSocket client uses explicit JSON auth handshake and no query-string token", () => {
  const voiceClientSrc = fs.readFileSync(path.join(rootDir, "src/lib/voice-client.ts"), "utf8");

  // Verify that the WebSocket connection URL does NOT contain query params with token
  assert(!voiceClientSrc.includes("?token="), "WebSocket connection URL must not use ?token= query parameter");
  assert(!voiceClientSrc.includes("&token="), "WebSocket connection URL must not use &token= query parameter");

  // Verify that onopen sends the initial json auth message
  assert(voiceClientSrc.includes('type: "auth"'), "VoiceClient must send initial auth message with type 'auth'");
  assert(voiceClientSrc.includes("token: this.accessToken"), "VoiceClient must send accessToken in auth payload");
});

// ----------------------------------------------------------------------------
// TEST 3: Customer Portal Live Conversation Panel & Voice-Driven Architecture
// ----------------------------------------------------------------------------
runTest("Customer portal displays live two-sided conversation transcript with zero manual text inputs", () => {
  const customerSrc = fs.readFileSync(path.join(rootDir, "src/app/customer/page.tsx"), "utf8");

  // Verify live conversation transcript panel & speaker labels
  assert(customerSrc.includes("Voice Session"), "Customer portal must display the voice session panel");
  assert(customerSrc.includes("Robot"), "Customer portal must label Robot speaker");
  assert(customerSrc.includes("Customer"), "Customer portal must label Customer speaker");
  assert(customerSrc.includes("onTranscript"), "Customer portal must wire onTranscript handler");
  assert(customerSrc.includes("Browser voice preview (offline)"), "Mock sessions must be labelled as offline browser voice preview");
  assert(customerSrc.includes("Nova Sonic voice session"), "Live sessions must identify Nova Sonic");
  assert(!customerSrc.includes("Explore by Property Category"), "The static property category catalogue must not appear on the customer page");
  assert(!customerSrc.includes("handleSelectCategory"), "Removing the static category UI must not leave a second search path");
  assert(!customerSrc.includes("bm-language-switch"), "Active customer voice UI must not expose multilingual selection controls");
  assert(!customerSrc.includes("handleLanguageChange"), "Customer sessions must not switch language from the UI");
  assert(!/[\u00c3\u00c2\u00e2\ufffd]/u.test(customerSrc), "Customer page source must not contain common UTF-8 mojibake or replacement characters");
  assert(customerSrc.includes('driverMode === "mock" ? "Offline Preview"'), "Mock mode must not claim microphone activity");
  assert(customerSrc.includes("Offline microphone recognition is unavailable"), "Offline preview must disclose recognition availability");
  assert(customerSrc.includes('"Connection Error"') && customerSrc.includes('"Session Ended"') && customerSrc.includes('"Ready to Start"'), "Ready, error, and ended states must use one consistent inactive label");
  assert(customerSrc.includes("React Strict Mode replays effect cleanup in Development"), "Unmount cleanup must release resources without forcing a false ended state");
  assert(customerSrc.includes('driverMode === "mock" ? "Simulated Speaking" : "Speaking"'), "Mock speaking status must be visibly identified as simulated");
  assert(customerSrc.includes("Select Start Conversation when you are ready to speak"), "The idle voice panel must explain how listening begins");
  assert(customerSrc.includes('driverMode === "nova_sonic" && ["listening", "thinking", "speaking"].includes(voiceState)'), "Microphone activity must be shown only after live voice is ready");
  assert(customerSrc.includes('isSessionActive && robotState === "DISCONNECTED" ? "Session Active"'), "A disconnected robot status must not claim a session ended while its voice session is active");
  assert(customerSrc.includes('grid grid-cols-1 gap-5'), "Inline cards must use a single-column vertical catalogue layout");
  assert(customerSrc.includes("min-w-0 whitespace-normal break-words"), "Long property names must wrap without causing mobile horizontal overflow");

  // Layout architecture: Initial centered presentation vs active 2-column layout
  assert(customerSrc.includes("conversationStarted &&"), "Transcript panel must only be rendered when conversation has started");
  assert(customerSrc.includes("lg:col-span-7 order-2 lg:order-1"), "Transcript panel must be left column on desktop and underneath on mobile");
  assert(customerSrc.includes("lg:col-span-5 order-1 lg:order-2"), "Robot avatar must be right column on desktop and on top on mobile");
  assert(customerSrc.includes('key="customer-robot-avatar"'), "Robot avatar must retain persistent key to avoid Three.js remounting");

  // Automatic greeting & session start wiring
  assert(customerSrc.includes("onSessionStarted"), "Must handle onSessionStarted for automatic personalized greeting");
  assert(customerSrc.includes("onDriverModeChange"), "Must wait for the backend to identify the active voice driver");

  // Ensure speech-first interaction: NO manual text typing inputs
  assert(!/<input[^>]*type="(text|email|search|password)"/i.test(customerSrc), "Customer portal must not have text-entry input fields");
  assert(!customerSrc.includes("<textarea"), "Customer portal must not have textarea input fields");

  // Must have microphone & voice controls
  assert(customerSrc.includes("RobotAvatar3D"), "Customer portal must feature RobotAvatar3D 3D robot");
  assert(!customerSrc.includes("OrbVisualizer"), "Customer portal must not include OrbVisualizer");
  assert(customerSrc.includes("handleStartSession"), "Customer portal must provide conversation start trigger");
  assert(customerSrc.includes("handleStopSession"), "Customer portal must provide conversation stop trigger");
  assert(customerSrc.includes("handleInterrupt"), "Customer portal must provide voice interruption control");
  assert(customerSrc.includes("Site Visit Confirmed"), "Customer portal must support dynamic site visit confirmation card");
});

runTest("Welcome and advisor pages use clean photographic art with React-owned UI", () => {
  const page = fs.readFileSync(path.join(rootDir, "src/app/page.tsx"), "utf8");
  const styles = fs.readFileSync(path.join(rootDir, "src/app/globals.css"), "utf8");
  const photo = fs.readFileSync(path.join(rootDir, "public/design/estate-scenery-background.webp"));

  assert(page.includes('/design/robot-reference-art.png'), "Welcome illustration must use the standalone robot artwork");
  assert(page.includes("Hello! I'm your property assistant. How can I help you today?"), "Welcome screen must render the approved greeting as real React text");
  assert(styles.includes(".bm-greeting-bubble::after") && styles.includes("@media (max-width: 950px)"), "Greeting bubble must have a CSS tail and responsive layout");
  assert(!page.includes('/design/welcome-robot-scene.png'), "Do not use an illustration with baked-in text and card fragments");
  assert(styles.includes("url('/design/estate-scenery-background.webp')"), "Welcome and advisor backgrounds must use the supplied clean estate photograph");
  assert(styles.includes("background-size:cover, cover") && styles.includes("background-position: center center, center center"), "Photographic background must cover and stay centered responsively");
  assert(!styles.includes("/design/estate-scenery.webp"), "Do not use the screenshot-derived scenery image as a full-page background");
  assert(photo.subarray(0, 4).toString("ascii") === "RIFF" && photo.subarray(8, 12).toString("ascii") === "WEBP", "Supplied scenery must be a valid WebP image");
  assert(page.includes("bm-entry-card-customer") && !page.includes("bm-entry-card-admin"), "Demo homepage must keep Customer card and hide Admin Login card");
});

// ----------------------------------------------------------------------------
// TEST 4: Admin Dashboard Zero-Leakage (Zero Transcript & Zero Audio Access)
// ----------------------------------------------------------------------------
runTest("Admin Dashboard interface contains strictly NO transcript or audio access", () => {
  const adminSrc = fs.readFileSync(path.join(rootDir, "src/app/admin/page.tsx"), "utf8");

  assert(!adminSrc.includes("encrypted_transcript"), "Admin dashboard must not reference encrypted_transcript");
  assert(!adminSrc.includes("decrypted_transcript"), "Admin dashboard must not reference decrypted_transcript");
  assert(!adminSrc.includes("audio_storage_path"), "Admin dashboard must not reference audio_storage_path");
  assert(!adminSrc.includes("audio_stream_url"), "Admin dashboard must not reference audio_stream_url");
  assert(!adminSrc.includes("<audio"), "Admin dashboard must not include audio elements");

  // Verify lead priority ordering
  assert(adminSrc.includes("Urgent → High → Medium → Low"), "Admin UI must display priority order Urgent → High → Medium → Low");
});

// ----------------------------------------------------------------------------
// TEST 5: Super Owner Audited Access & Dynamic Ingestion Suite
// ----------------------------------------------------------------------------
runTest("Super Owner console implements audited transcript/audio access and dynamic ingestion", () => {
  const superOwnerSrc = fs.readFileSync(path.join(rootDir, "src/app/super-owner/page.tsx"), "utf8");

  // Ingestion suite
  assert(superOwnerSrc.includes("previewIngestion"), "Super Owner must support previewIngestion");
  assert(superOwnerSrc.includes("executeIngestion"), "Super Owner must support executeIngestion");
  assert(superOwnerSrc.includes("rollbackIngestion"), "Super Owner must support rollbackIngestion");
  assert(superOwnerSrc.includes("conflictStrategy"), "Super Owner must support conflict strategy selection");
  assert(superOwnerSrc.includes("CANONICAL_TARGET_FIELDS"), "Super Owner must support canonical field mapping proposals");

  // Audited access controls
  assert(superOwnerSrc.includes("confirmAuditModal"), "Super Owner must require explicit modal confirmation before accessing transcript/audio");
  assert(superOwnerSrc.includes("Mandatory Audited Security Perimeter"), "Super Owner must show prominent security audit warning");
  assert(superOwnerSrc.includes("api.superOwner.getAuditLogs"), "Super Owner must provide system audit log inspection");
});

// ----------------------------------------------------------------------------
// TEST 6: Centralized API Client Token Rotation & Security Headers
// ----------------------------------------------------------------------------
runTest("API client implements JWT storage, automatic refresh rotation, and Bearer authorization", () => {
  const apiSrc = fs.readFileSync(path.join(rootDir, "src/lib/api.ts"), "utf8");

  assert(apiSrc.includes("Bearer"), "API client must send Bearer authorization header");
  assert(apiSrc.includes("/auth/refresh"), "API client must rotate tokens via /auth/refresh on 401");
  assert(apiSrc.includes("clearStoredSession"), "API client must clear credentials on logout or refresh expiration");
});

runTest("Administrator login is isolated and site-visit booking requires secure OTP", () => {
  const loginSrc = fs.readFileSync(path.join(rootDir, "src/app/login/page.tsx"), "utf8");
  const bookingSrc = fs.readFileSync(path.join(rootDir, "src/components/BookingVerification.tsx"), "utf8");
  const voiceClientSrc = fs.readFileSync(path.join(rootDir, "src/lib/voice-client.ts"), "utf8");

  assert(loginSrc.includes("Administrator Sign In") && loginSrc.includes("login(email,password,true)"), "Login page must be restricted to Administrator Sign In");
  assert(!loginSrc.includes("handleCustomerVerifyOtp"), "Customer OTP login must not exist on /login");
  assert(bookingSrc.includes("Verify your site visit") && bookingSrc.includes('pattern="[0-9]{6}"'), "BookingVerification must enforce 6-digit booking OTP");
  assert(bookingSrc.includes("never sent to the voice model"), "Booking OTP must never be sent to the voice model");
  assert(voiceClientSrc.includes('type: "booking_otp"') && voiceClientSrc.includes('type: "booking_otp_cancel"'), "VoiceClient must send dedicated booking OTP control frames");
});

console.log("------------------------------------------------------------------");
console.log(`Total tests run: ${testsPassed + testsFailed}`);
console.log(`Passed: ${testsPassed}`);
console.log(`Failed: ${testsFailed}`);
console.log("==================================================================");

if (testsFailed > 0) {
  process.exit(1);
} else {
  process.exit(0);
}
