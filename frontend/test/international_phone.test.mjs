import assert from "node:assert/strict";
import {
  DEFAULT_PHONE_COUNTRY,
  PHONE_COUNTRIES,
  filterPhoneCountries,
  parsePastedPhoneInput,
  validateInternationalPhone,
} from "../src/lib/phone-countries.ts";

// 1. Default country is India (+91) and full dataset exists
assert.equal(DEFAULT_PHONE_COUNTRY.code, "IN");
assert.equal(DEFAULT_PHONE_COUNTRY.dialCode, "+91");
assert.ok(PHONE_COUNTRIES.length >= 220, `Expected >=220 countries, got ${PHONE_COUNTRIES.length}`);

// 2. Shared calling codes supported independently (US/CA +1)
const plusOne = filterPhoneCountries("+1");
assert.ok(plusOne.some((c) => c.code === "US" && c.dialCode === "+1"));
assert.ok(plusOne.some((c) => c.code === "CA" && c.dialCode === "+1"));

// 3. Country-name and calling-code search
assert.ok(filterPhoneCountries("japan").some((c) => c.code === "JP" && c.dialCode === "+81"));
assert.ok(filterPhoneCountries("971").some((c) => c.code === "AE"));
assert.ok(filterPhoneCountries("+44").some((c) => c.code === "GB"));

// 4. Valid Indian mobile number & E.164 normalization
const inOk = validateInternationalPhone(DEFAULT_PHONE_COUNTRY, "98765 43210");
assert.equal(inOk.valid, true);
assert.equal(inOk.e164, "+919876543210");
assert.equal(inOk.error, null);

// 5. Invalid Indian number rejected
const inBad = validateInternationalPhone(DEFAULT_PHONE_COUNTRY, "98765");
assert.equal(inBad.valid, false);
assert.ok(inBad.error && inBad.error.includes("India"));

// 6. Valid international numbers (not restricted to Indian 10-digit rule)
const sg = PHONE_COUNTRIES.find((c) => c.code === "SG");
const ae = PHONE_COUNTRIES.find((c) => c.code === "AE");
const jp = PHONE_COUNTRIES.find((c) => c.code === "JP");
const gb = PHONE_COUNTRIES.find((c) => c.code === "GB");
const us = PHONE_COUNTRIES.find((c) => c.code === "US");

assert.equal(validateInternationalPhone(sg, "8123 4567").e164, "+6581234567");
assert.equal(validateInternationalPhone(ae, "50 123 4567").e164, "+971501234567");
assert.equal(validateInternationalPhone(jp, "90 1234 5678").e164, "+819012345678");
assert.equal(validateInternationalPhone(gb, "07400 123456").e164, "+447400123456");
assert.equal(validateInternationalPhone(us, "415 555 2671").e164, "+14155552671");

// 7. Pasting full international numbers and preventing duplicate country codes
const pastedJp = parsePastedPhoneInput("+81 90-1234-5678", DEFAULT_PHONE_COUNTRY);
assert.equal(pastedJp.country.code, "JP");
assert.equal(pastedJp.nationalDigits, "9012345678");

const dupIn = parsePastedPhoneInput("+91+91 9876543210", DEFAULT_PHONE_COUNTRY);
assert.equal(dupIn.country.code, "IN");
assert.equal(dupIn.nationalDigits, "9876543210");
assert.equal(validateInternationalPhone(dupIn.country, dupIn.nationalDigits).e164, "+919876543210");

const dupGb = parsePastedPhoneInput("0044 7400 123456", DEFAULT_PHONE_COUNTRY);
assert.equal(dupGb.country.code, "GB");
assert.equal(dupGb.nationalDigits, "7400123456");

// 8. Existing Canada selection kept when pasting +1 number
const ca = PHONE_COUNTRIES.find((c) => c.code === "CA");
const pastedCa = parsePastedPhoneInput("+1 416 555 0199", ca);
assert.equal(pastedCa.country.code, "CA");
assert.equal(pastedCa.nationalDigits, "4165550199");

console.log(`[PASS] International phone selector tests passed (${PHONE_COUNTRIES.length} countries/territories).`);
