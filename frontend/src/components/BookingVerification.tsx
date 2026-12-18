"use client";
import React, { useEffect, useRef, useState } from "react";
import { ShieldCheck, Mic, MicOff } from "lucide-react";

export type BookingChallengeInfo = {
  challenge_id: string;
  expires_in: number;
  property_name: string;
  visit_date: string;
  visit_time: string;
  email_masked: string;
  phone_masked?: string;
};

const DIGIT_WORDS: Record<string, string> = {
  zero: "0",
  oh: "0",
  one: "1",
  two: "2",
  three: "3",
  four: "4",
  five: "5",
  six: "6",
  seven: "7",
  eight: "8",
  nine: "9",
};

const MULTIPLIER_WORDS: Record<string, number> = {
  double: 2,
  triple: 3,
};

export function parseSpokenOtpDigits(text: string): string | null {
  const parts = String(text || "")
    .toLowerCase()
    .replace(/[.,\-_/]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!parts.length) return null;

  const digits: string[] = [];
  let i = 0;
  while (i < parts.length) {
    const token = parts[i];
    if (token in MULTIPLIER_WORDS) {
      const mult = MULTIPLIER_WORDS[token];
      const next = parts[i + 1];
      if (!next) return null;
      const mapped = DIGIT_WORDS[next] ?? (/^\d$/.test(next) ? next : null);
      if (!mapped) return null;
      digits.push(mapped.repeat(mult));
      i += 2;
      continue;
    }
    if (token in DIGIT_WORDS) {
      digits.push(DIGIT_WORDS[token]);
      i += 1;
      continue;
    }
    if (/^\d+$/.test(token)) {
      digits.push(token);
      i += 1;
      continue;
    }
    return null;
  }

  const joined = digits.join("");
  return /^\d{6}$/.test(joined) ? joined : null;
}

export default function BookingVerification({
  challenge,
  status,
  busy,
  onSubmit,
  onCancel,
}: {
  challenge: BookingChallengeInfo;
  status: string;
  busy: boolean;
  onSubmit: (code: string) => void;
  onCancel: () => void;
}) {
  const [code, setCode] = useState("");
  const [remaining, setRemaining] = useState(challenge.expires_in);
  const [speechStatus, setSpeechStatus] = useState("");
  const [listeningOtp, setListeningOtp] = useState(false);
  const [onDeviceSupported, setOnDeviceSupported] = useState<boolean | null>(null);
  const recognition = useRef<any>(null);
  const active = useRef(true);
  const challengeIdRef = useRef(challenge.challenge_id);
  const deadline = useRef(Date.now() + challenge.expires_in * 1000);

  const stopOtpRecognition = () => {
    try {
      recognition.current?.abort();
    } catch {
      // ignore abort errors
    }
    recognition.current = null;
    if (active.current) {
      setListeningOtp(false);
    }
  };

  useEffect(() => {
    active.current = true;
    challengeIdRef.current = challenge.challenge_id;
    deadline.current = Date.now() + challenge.expires_in * 1000;
    setRemaining(challenge.expires_in);

    // Check genuinely on-device speech recognition without remote fallback.
    const checkLocalSpeech = async () => {
      try {
        const SR = (window as any).SpeechRecognition;
        if (!SR || typeof SR.available !== "function") {
          if (active.current) setOnDeviceSupported(false);
          return;
        }
        const probe = new SR();
        if (!("processLocally" in probe)) {
          if (active.current) setOnDeviceSupported(false);
          return;
        }
        const avail = await SR.available({ langs: ["en-US"], processLocally: true });
        if (active.current) setOnDeviceSupported(avail === "available");
      } catch {
        if (active.current) setOnDeviceSupported(false);
      }
    };
    void checkLocalSpeech();

    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.ceil((deadline.current - Date.now()) / 1000));
      setRemaining(seconds);
      if (seconds === 0) {
        clearInterval(timer);
        stopOtpRecognition();
      }
    }, 500);

    return () => {
      active.current = false;
      clearInterval(timer);
      try {
        recognition.current?.abort();
      } catch {
        // ignore
      }
      recognition.current = null;
    };
  }, [challenge.challenge_id, challenge.expires_in]);

  const speakOtp = async () => {
    if (busy || remaining <= 0) return;
    if (listeningOtp) {
      stopOtpRecognition();
      setSpeechStatus("Voice OTP capture stopped. You can retry or enter the code manually.");
      return;
    }
    try {
      const SR = (window as any).SpeechRecognition;
      if (!SR || typeof SR.available !== "function") {
        setOnDeviceSupported(false);
        setSpeechStatus("On-device speech recognition is unavailable in this browser. Please enter your six-digit code manually.");
        return;
      }
      const rec = new SR();
      if (!("processLocally" in rec)) {
        setOnDeviceSupported(false);
        setSpeechStatus("On-device speech recognition is unavailable in this browser. Please enter your six-digit code manually.");
        return;
      }
      const avail = await SR.available({ langs: ["en-US"], processLocally: true });
      if (avail !== "available" || !active.current) {
        if (active.current) {
          setOnDeviceSupported(false);
          setSpeechStatus("Private on-device speech recognition is not installed. Please enter your six-digit code manually.");
        }
        return;
      }

      stopOtpRecognition();
      const targetChallengeId = challenge.challenge_id;
      recognition.current = rec;
      rec.processLocally = true;
      rec.lang = "en-US";
      rec.continuous = false;
      rec.interimResults = false;
      rec.maxAlternatives = 1;

      rec.onresult = (e: any) => {
        if (!active.current || challengeIdRef.current !== targetChallengeId) return;
        setListeningOtp(false);
        const transcript = String(e?.results?.[0]?.[0]?.transcript || "");
        const parsed = parseSpokenOtpDigits(transcript);
        if (parsed) {
          setCode(parsed);
          setSpeechStatus("Six-digit code captured privately on this device. Submitting for verification...");
          stopOtpRecognition();
          onSubmit(parsed);
          setCode("");
        } else {
          setSpeechStatus("Could not identify an unambiguous six-digit code. Please speak clearly or enter it manually.");
        }
      };

      rec.onerror = () => {
        if (!active.current) return;
        setListeningOtp(false);
        setSpeechStatus("Private voice capture failed. Please try again or enter the six-digit code manually.");
      };

      rec.onend = () => {
        if (active.current) setListeningOtp(false);
      };

      setListeningOtp(true);
      setSpeechStatus("Listening on this device only. Speak your six digits clearly.");
      rec.start();
    } catch {
      if (active.current) {
        setListeningOtp(false);
        setSpeechStatus("Private on-device speech entry is unavailable. Please enter your code manually.");
      }
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!busy && remaining > 0 && /^\d{6}$/.test(code)) {
      stopOtpRecognition();
      onSubmit(code);
      setCode("");
    }
  };

  const handleCancel = () => {
    stopOtpRecognition();
    onCancel();
  };

  return (
    <div
      className="fixed inset-0 z-[100] bg-slate-900/50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="booking-verification-title"
    >
      <form
        className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 space-y-4 max-h-[95dvh] overflow-y-auto"
        onSubmit={handleSubmit}
      >
        <ShieldCheck className="text-sky-700" size={36} aria-hidden="true" />
        <h2 id="booking-verification-title" className="text-2xl font-bold text-slate-900">
          Verify your site visit
        </h2>
        <p className="text-sm text-slate-700 font-medium">
          Please speak or enter your six-digit verification code to confirm your site visit.
        </p>
        <p className="text-xs text-slate-600">
          Your appointment is not confirmed yet. A code was sent to {challenge.email_masked}.
        </p>

        <div className="rounded-xl bg-slate-50 p-4 text-sm space-y-1">
          <strong>{challenge.property_name}</strong>
          <p>
            {challenge.visit_date} · {challenge.visit_time} IST
          </p>
          {challenge.phone_masked && <p>Contact: {challenge.phone_masked}</p>}
          <p className="text-sky-700 font-medium">
            Code expires in {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")}
          </p>
        </div>

        <label className="block text-sm font-semibold">
          Verification code
          <input
            autoFocus
            autoComplete="one-time-code"
            inputMode="numeric"
            pattern="[0-9]{6}"
            maxLength={6}
            required
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
            className="block w-full border rounded-xl text-center text-2xl tracking-[0.4em] p-3 mt-2"
          />
        </label>

        <button
          type="button"
          disabled={busy || remaining <= 0 || onDeviceSupported === false}
          onClick={() => void speakOtp()}
          className={`w-full flex items-center justify-center gap-2 rounded-xl px-4 py-3 text-sm font-bold border-2 transition ${
            listeningOtp
              ? "bg-rose-50 border-rose-400 text-rose-800 hover:bg-rose-100"
              : onDeviceSupported === false
              ? "bg-slate-100 border-slate-200 text-slate-400 cursor-not-allowed"
              : "bg-sky-50 border-sky-300 text-sky-800 hover:bg-sky-100"
          }`}
        >
          {listeningOtp ? <MicOff size={18} aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}
          <span>
            {listeningOtp
              ? "Stop Private OTP Mic"
              : onDeviceSupported === false
              ? "Speak Your OTP (On-Device Unavailable)"
              : "Speak Your OTP"}
          </span>
        </button>

        {speechStatus && (
          <p role="status" className="text-xs text-slate-700">
            {speechStatus}
          </p>
        )}
        {status && (
          <p role="status" className="text-sm text-rose-700">
            {status}
          </p>
        )}

        <button
          disabled={busy || code.length !== 6 || remaining <= 0}
          className="w-full rounded-xl p-3 bg-sky-700 text-white font-semibold disabled:opacity-50"
        >
          {busy ? "Verifying…" : "Verify & Confirm Visit"}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={handleCancel}
          className="w-full text-slate-600 p-2"
        >
          Cancel verification
        </button>
        <p className="text-xs text-slate-500">
          The conversation microphone is paused during verification. Your code is processed locally and never sent to the voice model or transcripts.
        </p>
      </form>
    </div>
  );
}
