import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {stripTypeScriptTypes} from "node:module";

const ts = readFileSync(
    new URL("../src/lib/voice-client.ts", import.meta.url),
    "utf8"
);

const js = stripTypeScriptTypes(
    ts.replace(
        /import \{ AudioLipSyncEngine, type LipSyncFrame \} from "\.\/audio-lip-sync";/,
        "class AudioLipSyncEngine {}"
    ),
    {mode:"strip"}
);

const {VoiceClient} = await import(
    "data:text/javascript;base64," + Buffer.from(js).toString("base64")
);

globalThis.WebSocket = {OPEN:1};

const c = Object.create(VoiceClient.prototype);
const sent = [], notices = [], languages = [];
let stopped = 0;

Object.assign(c,{
    ws:{readyState:1,send:s=>sent.push(JSON.parse(s))},
    isConnected:true,
    state:"listening",
    language:"en-US",
    voiceId:"matthew",
    startEpoch:1,
    languageRequestSequence:0,
    languagePlaybackGeneration:0,
    isPlaying:false,
    bookingVerificationPending:false,
    onSessionNotice:v=>notices.push(v),
    onLanguageChange:v=>languages.push(v),
    stopAudioPlayback:()=>{},
    stop:()=>{
        stopped++;
        c.clearLanguageRequest();
        c.isConnected=false;
    },
});

try {
    c.setLanguage("hi-IN","kiara");

    const id = sent[0].request_id;

    assert.ok(id);
    assert.equal(c.language,"en-US");

    c.setLanguage("en-US","matthew");
    c.sendTextMessage("blocked");
    c.sendKeepaliveSilenceFrame();
    c.selectProperty("blocked");
    c.interrupt();

    assert.equal(c.sendBookingVerification("test","123456"),false);
    assert.equal(c.cancelBookingVerification("test"),false);
    assert.equal(sent.length,1);

    c.handleControlMessage({
        type:"language_changed",
        language:"hi-IN",
        voice_id:"kiara",
        request_id:id
    });

    assert.equal(c.pendingLanguageRequest,null);
    assert.equal(c.language,"hi-IN");
    assert.equal(c.languagePlaybackGeneration,1);
    assert.deepEqual(languages,["hi-IN"]);

    c.setLanguage("en-US","matthew");

    const id2 = sent.at(-1).request_id;

    assert.notEqual(id2,id);

    c.handleControlMessage({
        type:"language_change_rejected",
        request_id:id2,
        message:"busy"
    });

    assert.equal(c.language,"hi-IN");
    assert.equal(c.pendingLanguageRequest,null);

    c.sendTextMessage("allowed");

    assert.equal(sent.at(-1).content,"allowed");

    c.setLanguage("en-US","matthew");

    c.handleControlMessage({
        type:"language_changed",
        language:"en-US",
        request_id:"wrong-id"
    });

    assert.equal(stopped,1);
    assert.equal(c.language,"hi-IN");
    assert.equal(c.pendingLanguageRequest,null);

    console.log("H02B2WS FRONTEND ACK + INPUT GATING: PASS");

} finally {
    c.clearLanguageRequest();
}
