import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {stripTypeScriptTypes} from "node:module";

const src = readFileSync(
    new URL("../src/lib/voice-client.ts", import.meta.url),
    "utf8"
);

const js = stripTypeScriptTypes(
    src.replace(
        /import \{ AudioLipSyncEngine, type LipSyncFrame \} from "\.\/audio-lip-sync";/,
        "class AudioLipSyncEngine {}"
    ),
    {mode:"strip"}
);

const {VoiceClient} = await import(
    "data:text/javascript;base64," +
    Buffer.from(js).toString("base64")
);

globalThis.WebSocket = {OPEN:1};

const c = Object.create(VoiceClient.prototype);
const sent = [], notices = [];

Object.assign(c, {
    ws:{readyState:1,send:s=>sent.push(JSON.parse(s))},
    isConnected:true,
    state:"offline_preview",
    language:"en-US",
    voiceId:"matthew",
    isPlaying:false,
    bookingVerificationPending:false,
    onSessionNotice:v=>notices.push(v),
    stopAudioPlayback:()=>{}
});

c.startEpoch = 1;
c.languageRequestSequence = 0;
c.languagePlaybackGeneration = 0;
c.setLanguage("hi-IN","kiara");
assert.equal(sent.length,1);
assert.equal(c.language,"en-US");

c.handleControlMessage({
    type:"language_change_rejected", request_id: sent[0].request_id,
    message:"unsupported"
});

assert.equal(c.language,"en-US");
assert.equal(notices.at(-1),"unsupported");

c.handleControlMessage({
    type:"language_changed",
    language:"hi-IN",
    voice_id:"kiara"
});

assert.equal(c.language,"hi-IN");

c.bookingVerificationPending=true;
c.setLanguage("en-US","matthew");
assert.equal(sent.length,1);

console.log("H02A FRONTEND CONTROL: PASS");
