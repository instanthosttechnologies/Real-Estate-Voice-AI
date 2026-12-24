import assert from "node:assert/strict";
import {
  APP_LANGUAGE_REGISTRY,
  DEFAULT_APP_LANGUAGE,
  SUPPORTED_APP_LANGUAGES,
  resolveAppLanguage,
} from "../src/lib/languages.ts";

assert.equal(DEFAULT_APP_LANGUAGE, "en-IN");
assert.equal(SUPPORTED_APP_LANGUAGES.length, 2);
assert.equal(resolveAppLanguage(null).locale, "en-IN");
assert.equal(resolveAppLanguage("unknown").locale, "en-IN");
assert.equal(resolveAppLanguage("hi-IN").locale, "hi-IN");
assert.equal(resolveAppLanguage("hinglish").locale, "hi-IN");

assert.equal(APP_LANGUAGE_REGISTRY["en-IN"].nativeLabel, "English");
assert.equal(APP_LANGUAGE_REGISTRY["hi-IN"].nativeLabel, "हिंदी");
assert.equal(APP_LANGUAGE_REGISTRY["en-IN"].startButtonLabel, "Start Conversation");
assert.equal(APP_LANGUAGE_REGISTRY["hi-IN"].startButtonLabel, "बातचीत शुरू करें");
assert.equal(APP_LANGUAGE_REGISTRY["hi-IN"].defaultVoiceId, "kiara");
assert.equal(APP_LANGUAGE_REGISTRY["en-IN"].defaultVoiceId, "matthew");

console.log("[PASS] V4-H01 frontend language registry verified (en-IN & hi-IN).");
