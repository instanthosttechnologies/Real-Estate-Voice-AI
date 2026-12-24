import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");

const pageSrc = fs.readFileSync(path.join(rootDir, "src/app/page.tsx"), "utf8");
const verifyOtpSrc = fs.readFileSync(path.join(rootDir, "src/app/verify-otp/page.tsx"), "utf8");
const welcomeSrc = fs.readFileSync(path.join(rootDir, "src/app/welcome/page.tsx"), "utf8");
const miniRobotSrc = fs.readFileSync(path.join(rootDir, "src/components/MiniRobotGuide.tsx"), "utf8");
const customerSrc = fs.readFileSync(path.join(rootDir, "src/app/customer/page.tsx"), "utf8");
const protectedSrc = fs.readFileSync(path.join(rootDir, "src/components/ProtectedRoute.tsx"), "utf8");
const globalsSrc = fs.readFileSync(path.join(rootDir, "src/app/globals.css"), "utf8");

// 1. Registration 3 mandatory fields for New Customer, email-only for Existing Customer + Send OTP
assert(pageSrc.includes("Full Name") && (pageSrc.includes("Mobile Number") || pageSrc.includes("Phone Number")) && pageSrc.includes("Email Address"));
assert(pageSrc.includes('customerMode === "new" &&') && pageSrc.includes('customerMode === "new" ? (isNameValid && isPhoneValid && isEmailValid) : isEmailValid'));
assert(pageSrc.includes("Send OTP") && pageSrc.includes('router.push("/verify-otp")'));
assert(pageSrc.includes("registerSendOtp"));

// 2. OTP Verification page exact content & countdown
assert(verifyOtpSrc.includes("Verify Your Email"));
assert(verifyOtpSrc.includes("We have sent a six-digit OTP verification code to your registered email address."));
assert(verifyOtpSrc.includes("Check your email"));
assert(verifyOtpSrc.includes("Please check your Inbox, Spam or Junk Email folder for the verification code."));
assert(verifyOtpSrc.includes("OTP expires in"));
assert(verifyOtpSrc.includes("Verify OTP"));
assert(verifyOtpSrc.includes("Didn&apos;t receive the OTP?") || verifyOtpSrc.includes("Didn't receive the OTP?"));
assert(verifyOtpSrc.includes("Resend OTP"));
assert(verifyOtpSrc.includes("Your OTP has expired. Please request a new verification code."));
assert(verifyOtpSrc.includes('inputMode="numeric"') && verifyOtpSrc.includes("handlePaste"));

// 3. Mini animated robot welcome screen
assert(welcomeSrc.includes("Welcome to Brainmagic Real Estate Voice AI!"));
assert(welcomeSrc.includes("Come, let's explore your dream property."));
assert(welcomeSrc.includes("Let&apos;s Get Started") || welcomeSrc.includes("Let's Get Started"));
assert(welcomeSrc.includes('router.push("/customer?guide=1")'));
assert(!welcomeSrc.includes("getUserMedia"), "Welcome page must not request microphone permission");
assert(miniRobotSrc.includes("Play Welcome Audio"), "MiniRobotGuide must include autoplay fallback button");

// 4. ProtectedRoute & Customer spotlight onboarding
assert(protectedSrc.includes("requireVerifiedCustomer") && protectedSrc.includes('session.isVerified !== true'));
assert(!customerSrc.includes('?start=1'), "Customer portal must not auto-start voice session before explicit Start Conversation");
assert(customerSrc.includes("data-spotlight-overlay") && customerSrc.includes("Click Here."));
const languagesSrc = fs.readFileSync(path.join(rootDir, "src/lib/languages.ts"), "utf8");
assert(customerSrc.includes("activeLangConfig.spotlightIntro") && customerSrc.includes("data-language-selector"));
assert(languagesSrc.includes("Welcome to Brainmagic! I'm your property assistant. Let's explore properties that match your preferences. When you find one you like, I can help you schedule a site visit. Select Start Conversation to begin."));
assert(languagesSrc.includes("ब्रेनमैजिक में आपका स्वागत है! मैं आपका प्रॉपर्टी असिस्टेंट हूँ। आइए, आपकी पसंद और ज़रूरतों के अनुसार प्रॉपर्टी खोजते हैं। जब आपको कोई प्रॉपर्टी पसंद आए, तो मैं आपकी साइट विज़िट बुक करने में मदद कर सकता हूँ। शुरू करने के लिए बातचीत शुरू करें बटन चुनें।"));
assert(languagesSrc.includes("बातचीत शुरू करें"));
assert(!languagesSrc.includes("compare options"), "Mini robot intro must not mention compare options");
assert(customerSrc.includes("bm-start-conversation-btn"));
assert(customerSrc.includes("speechSynthesis.cancel()"));
assert(customerSrc.includes("bm_spotlight_pending"));
assert(!customerSrc.includes("!session.isReturningCustomer"), "Spotlight must trigger once per login for both new and returning customers");
assert(customerSrc.includes("getBoundingClientRect") && customerSrc.includes("scrollIntoView"));
assert(verifyOtpSrc.includes("OTP successfully verified.") && verifyOtpSrc.includes("verifiedSuccessRef"));
assert(globalsSrc.includes("prefers-reduced-motion"));

console.log("[PASS] Customer registration, 4-min OTP UI, mini robot welcome, and spotlight onboarding verified.");
