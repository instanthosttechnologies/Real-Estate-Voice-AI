"use client";

import React, { useRef, useState } from "react";
import { getValidAccessToken } from "@/lib/api";

interface TurnWavRecord {
  turn: number;
  metrics: {
    chunks: number;
    bytes: number;
    sample_rate: number;
    format: string;
    samples: number;
    nonzero_pct: number;
    rms: number;
    peak: number;
    duration_sec: number;
  };
  wavUrl: string;
}

interface DiagTranscript {
  id: number;
  role: string;
  text: string;
  isFinal: boolean;
}

export default function VoiceDiagnosticPage() {
  const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8001/api/v1";
  const wsBase = (process.env.NEXT_PUBLIC_WS_URL || "ws://127.0.0.1:8001/api/v1/ws/voice")
    .replace(/\/ws\/voice\/?$/, "/ws/voice-diag");

  const [toneStatus, setToneStatus] = useState<string>("Not tested yet");
  const [status, setStatus] = useState<string>("idle");
  const [error, setError] = useState<string | null>(null);
  const [providerInfo, setProviderInfo] = useState<string>("—");
  const [micInfo, setMicInfo] = useState<string>("—");
  const [micRms, setMicRms] = useState<number>(0);
  const [framesSent, setFramesSent] = useState<number>(0);
  const [audioDiag, setAudioDiag] = useState({
    chunksRx: 0,
    bytesRx: 0,
    scheduled: 0,
    completed: 0,
    ctxState: "uninitialized",
    ctxTime: 0,
  });
  const [turnWavs, setTurnWavs] = useState<TurnWavRecord[]>([]);
  const [transcripts, setTranscripts] = useState<DiagTranscript[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const scheduledEndRef = useRef<number>(0);
  const nextIdRef = useRef<number>(1);

  const playOfflineTone = async () => {
    try {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = ctxRef.current && ctxRef.current.state !== "closed" ? ctxRef.current : new AudioCtx({ sampleRate: 24000 });
      ctxRef.current = ctx;
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
      const startClock = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 440;
      gain.gain.value = 0.3;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(startClock + 0.02);
      osc.stop(startClock + 0.82);
      setToneStatus(`Playing 440Hz tone (state=${ctx.state}, rate=${ctx.sampleRate}, clock=${startClock.toFixed(3)}s)`);
      osc.onended = () => {
        setToneStatus(`Completed 440Hz tone (state=${ctx.state}, rate=${ctx.sampleRate}, clock=${ctx.currentTime.toFixed(3)}s)`);
      };
    } catch (err: unknown) {
      setToneStatus(`Tone failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const playPcmChunk = async (buf: ArrayBuffer) => {
    const ctx = ctxRef.current;
    if (!ctx) return;
    if (ctx.state === "suspended") {
      await ctx.resume();
    }
    const int16 = new Int16Array(buf);
    if (int16.length === 0) return;
    const f32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      f32[i] = int16[i] / 32768.0;
    }
    const audioBuf = ctx.createBuffer(1, f32.length, 24000);
    audioBuf.getChannelData(0).set(f32);

    const now = ctx.currentTime;
    let startAt = scheduledEndRef.current;
    if (startAt < now + 0.02) {
      startAt = now + 0.04;
    }
    const src = ctx.createBufferSource();
    src.buffer = audioBuf;
    src.connect(ctx.destination);
    src.start(startAt);
    scheduledEndRef.current = startAt + audioBuf.duration;

    setAudioDiag((prev) => ({
      ...prev,
      chunksRx: prev.chunksRx + 1,
      bytesRx: prev.bytesRx + buf.byteLength,
      scheduled: prev.scheduled + 1,
      ctxState: ctx.state,
      ctxTime: Number(ctx.currentTime.toFixed(3)),
    }));
    src.onended = () => {
      setAudioDiag((prev) => ({
        ...prev,
        completed: prev.completed + 1,
        ctxState: ctx.state,
        ctxTime: Number(ctx.currentTime.toFixed(3)),
      }));
    };
  };

  const stopDiag = () => {
    if (procRef.current) {
      procRef.current.disconnect();
      procRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (wsRef.current) {
      try {
        if (wsRef.current.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: "stop" }));
        }
        wsRef.current.close(1000, "Diagnostic stopped");
      } catch {
        // ignore
      }
      wsRef.current = null;
    }
    scheduledEndRef.current = 0;
    setStatus("stopped");
  };

  const startDirectNova = async () => {
    stopDiag();
    setError(null);
    setTurnWavs([]);
    setTranscripts([]);
    setFramesSent(0);
    setAudioDiag({ chunksRx: 0, bytesRx: 0, scheduled: 0, completed: 0, ctxState: "initializing", ctxTime: 0 });

    const token = await getValidAccessToken();
    if (!token) {
      setError("Not authenticated. Please sign in at /login first, then return to /voice-diag.");
      return;
    }

    try {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = ctxRef.current && ctxRef.current.state !== "closed" ? ctxRef.current : new AudioCtx({ sampleRate: 24000 });
      ctxRef.current = ctx;
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
      scheduledEndRef.current = 0;

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
          sampleRate: 24000,
        },
      });
      streamRef.current = stream;
      const track = stream.getAudioTracks()[0];
      const settings = track ? track.getSettings() : {};
      setMicInfo(
        `label=${track?.label || "default"} enabled=${track?.enabled} muted=${track?.muted} ` +
        `ready=${track?.readyState} rate=${settings.sampleRate || ctx.sampleRate}`
      );

      const sessionId = `diag_session_${Date.now()}`;
      const ws = new WebSocket(`${wsBase}/${sessionId}`);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;
      setStatus("connecting");

      ws.onopen = () => {
        ws.send(JSON.stringify({ type: "auth", token }));
      };

      ws.onmessage = async (event) => {
        if (event.data instanceof ArrayBuffer) {
          await playPcmChunk(event.data);
          return;
        }
        if (typeof Blob !== "undefined" && event.data instanceof Blob) {
          await playPcmChunk(await event.data.arrayBuffer());
          return;
        }
        const msg = JSON.parse(event.data);
        if (msg.type === "session_started") {
          setStatus("live");
          setProviderInfo(`${msg.provider} | ${msg.model} | voice=${msg.voice_id} | out=${msg.output_sample_rate}Hz`);
          const src = ctx.createMediaStreamSource(stream);
          const proc = ctx.createScriptProcessor(4096, 1, 1);
          procRef.current = proc;
          proc.onaudioprocess = (ev) => {
            if (ws.readyState !== WebSocket.OPEN) return;
            const input = ev.inputBuffer.getChannelData(0);
            const inRate = ev.inputBuffer.sampleRate || ctx.sampleRate || 24000;
            let data = input;
            if (inRate !== 24000 && inRate > 0) {
              const ratio = 24000 / inRate;
              const targetLen = Math.round(input.length * ratio);
              const resampled = new Float32Array(targetLen);
              for (let i = 0; i < targetLen; i++) {
                const idx = Math.min(input.length - 1, Math.floor(i / ratio));
                resampled[i] = input[idx];
              }
              data = resampled;
            }
            let sq = 0;
            const pcm16 = new Int16Array(data.length);
            for (let i = 0; i < data.length; i++) {
              const s = Math.max(-1, Math.min(1, data[i]));
              sq += s * s;
              pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
            }
            setMicRms(Number(Math.sqrt(sq / data.length).toFixed(4)));
            ws.send(pcm16.buffer);
            setFramesSent((n) => n + 1);
          };
          const muteGain = ctx.createGain();
          muteGain.gain.value = 0;
          src.connect(proc);
          proc.connect(muteGain);
          muteGain.connect(ctx.destination);
        } else if (msg.type === "transcript") {
          setTranscripts((prev) => [
            ...prev,
            { id: nextIdRef.current++, role: msg.role, text: msg.delta || "", isFinal: Boolean(msg.is_final) },
          ]);
        } else if (msg.type === "turn_wav") {
          const byteStr = atob(msg.wav_base64);
          const bytes = new Uint8Array(byteStr.length);
          for (let i = 0; i < byteStr.length; i++) bytes[i] = byteStr.charCodeAt(i);
          const url = URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
          setTurnWavs((prev) => [...prev, { turn: msg.turn, metrics: msg.metrics, wavUrl: url }]);
        } else if (msg.type === "error") {
          setError(msg.message);
          setStatus("error");
        }
      };

      ws.onerror = () => {
        setError("WebSocket diagnostic error");
        setStatus("error");
      };
      ws.onclose = () => {
        setStatus((s) => (s === "error" ? "error" : "closed"));
      };
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err));
      setStatus("error");
    }
  };

  return (
    <main className="max-w-4xl mx-auto p-6 space-y-6 font-sans">
      <h1 className="text-2xl font-bold">Isolated AWS Nova Sonic Audio Diagnostic</h1>

      <section className="p-4 border rounded-lg space-y-3 bg-white">
        <h2 className="text-lg font-semibold">Phase 2: Offline Audio Output Verification (Zero AWS)</h2>
        <div className="flex flex-wrap gap-3 items-center">
          <button
            type="button"
            onClick={playOfflineTone}
            className="px-4 py-2 rounded bg-blue-600 text-white font-medium hover:bg-blue-700"
          >
            Play Web Audio 440Hz Tone
          </button>
          <span className="text-sm text-gray-700">{toneStatus}</span>
        </div>
        <div className="space-y-1">
          <div className="text-sm font-medium">Standard HTML &lt;audio&gt; WAV Test (/api/v1/voice-diag/test-wav):</div>
          <audio controls src={`${apiBase}/voice-diag/test-wav`} />
        </div>
      </section>

      <section className="p-4 border rounded-lg space-y-3 bg-white">
        <h2 className="text-lg font-semibold">Phase 3 &amp; 4: Direct AWS Nova Sonic Bidirectional Stream</h2>
        <div className="flex gap-3">
          <button
            type="button"
            onClick={startDirectNova}
            className="px-4 py-2 rounded bg-emerald-600 text-white font-medium hover:bg-emerald-700"
          >
            Start Direct Nova Sonic
          </button>
          <button
            type="button"
            onClick={stopDiag}
            className="px-4 py-2 rounded bg-gray-600 text-white font-medium hover:bg-gray-700"
          >
            Stop
          </button>
          <span className="self-center text-sm font-semibold">Status: {status}</span>
        </div>
        {error && <div className="p-2 bg-red-50 text-red-700 border border-red-200 rounded text-sm">{error}</div>}
        <div className="text-xs font-mono space-y-1 bg-gray-50 p-3 rounded">
          <div>Provider: {providerInfo}</div>
          <div>Mic: {micInfo}</div>
          <div>Mic Frames Sent: {framesSent} | Live Mic RMS: {micRms}</div>
          <div>
            Browser Audio: chunksRx={audioDiag.chunksRx} bytesRx={audioDiag.bytesRx} scheduled={audioDiag.scheduled} completed={audioDiag.completed} ctxState={audioDiag.ctxState} ctxTime={audioDiag.ctxTime}s
          </div>
        </div>
      </section>

      <section className="p-4 border rounded-lg space-y-3 bg-white">
        <h2 className="text-lg font-semibold">Captured Provider Turn WAVs &amp; Signal Metrics</h2>
        {turnWavs.length === 0 ? (
          <div className="text-sm text-gray-500">No turns captured yet.</div>
        ) : (
          turnWavs.map((item) => (
            <div key={item.turn} className="p-3 border rounded space-y-2">
              <div className="text-xs font-mono">
                Turn {item.turn}: chunks={item.metrics.chunks} bytes={item.metrics.bytes} duration={item.metrics.duration_sec}s nonzero={item.metrics.nonzero_pct}% rms={item.metrics.rms} peak={item.metrics.peak}
              </div>
              <audio controls src={item.wavUrl} />
            </div>
          ))
        )}
      </section>

      <section className="p-4 border rounded-lg space-y-2 bg-white">
        <h2 className="text-lg font-semibold">Live Transcripts</h2>
        <div className="space-y-1 max-h-64 overflow-y-auto text-sm">
          {transcripts.map((t) => (
            <div key={t.id}>
              <strong>{t.role}:</strong> {t.text} {!t.isFinal && <span className="text-gray-400">(partial)</span>}
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}
