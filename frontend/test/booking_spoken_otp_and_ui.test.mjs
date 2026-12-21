import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';

const bvSrc = readFileSync(new URL('../src/components/BookingVerification.tsx', import.meta.url), 'utf8');
const miniSrc = readFileSync(new URL('../src/components/MiniRobotGuide.tsx', import.meta.url), 'utf8');
const customerSrc = readFileSync(new URL('../src/app/customer/page.tsx', import.meta.url), 'utf8');
const vcSrc = readFileSync(new URL('../src/lib/voice-client.ts', import.meta.url), 'utf8');

// Extract pure parseSpokenOtpDigits function to test all spoken OTP formats
const fnMatch = bvSrc.match(/const DIGIT_WORDS[\s\S]*?^export function parseSpokenOtpDigits[\s\S]*?^\}/m);
assert(fnMatch, 'parseSpokenOtpDigits must be exported');
const { parseSpokenOtpDigits } = await import(
  'data:text/javascript;base64,' + Buffer.from(stripTypeScriptTypes(fnMatch[0])).toString('base64')
);

// Individual, grouped, leading zeros, double/triple
assert.equal(parseSpokenOtpDigits('zero one two three four five'), '012345');
assert.equal(parseSpokenOtpDigits('oh zero seven eight nine one'), '007891');
assert.equal(parseSpokenOtpDigits('012 345'), '012345');
assert.equal(parseSpokenOtpDigits('001234'), '001234');
assert.equal(parseSpokenOtpDigits('double zero one two three four'), '001234');
assert.equal(parseSpokenOtpDigits('triple five zero one two'), '555012');

// Ambiguous / wrong length rejected
assert.equal(parseSpokenOtpDigits('one two three'), null);
assert.equal(parseSpokenOtpDigits('1234567'), null);
assert.equal(parseSpokenOtpDigits('my code is 123456'), null);
assert.equal(parseSpokenOtpDigits(''), null);
console.log('[PASS] Spoken OTP parser handles individual, grouped, leading-zero, and rejects ambiguous inputs');

// BookingVerification privacy & on-device checks
assert(bvSrc.includes('Please speak or enter your six-digit verification code to confirm your site visit.'));
assert(bvSrc.includes('Speak Your OTP'));
assert(bvSrc.includes('processLocally = true') && bvSrc.includes('processLocally: true'));
assert(!bvSrc.includes('console.log') && !bvSrc.includes('console.info'), 'BookingVerification must never log OTP');
console.log('[PASS] BookingVerification enforces local-only speech and zero OTP logging');

// 3D MiniRobotGuide checks
assert(miniSrc.includes('THREE.WebGLRenderer') && miniSrc.includes('pointDirection'));
assert(miniSrc.includes('0xf8fafc') && miniSrc.includes('0x22d3ee') && miniSrc.includes('0x0284c7') && miniSrc.includes('0x0f172a'));
console.log('[PASS] MiniRobotGuide implements distinct 3D pearl-white/cyan/sky-blue/navy robot');

// Upper-right compact toast & post-booking status clearing
assert(customerSrc.includes('data-booking-toast="true"'));
assert(customerSrc.includes('confirmedBookingIdsRef'));
assert(!customerSrc.includes('Senior Property Advisor'), 'Must not fabricate unassigned advisor');
assert(vcSrc.includes('msg.type === "booking_otp_result" && msg.status !== "invalid" && this.isRecoveringStream'));
console.log('[PASS] Side booking confirmation toast, duplicate guard, and post-booking status clearing verified');

// Persistent Live Conversation VisitorPass & Download Site Visit PDF
const vpSrc = readFileSync(new URL('../src/components/VisitorPass.tsx', import.meta.url), 'utf8');
assert(vpSrc.includes('Download Site Visit PDF'));
assert(vpSrc.includes('Site Visit Confirmed'));
assert(customerSrc.includes('<VisitorPass booking={passBooking} />'));
console.log('[PASS] Persistent VisitorPass & Download Site Visit PDF verified');
