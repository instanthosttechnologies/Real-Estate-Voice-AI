"""Independent local multilingual STT verification using faster-whisper (Python 3.11).

Run with system Python 3.11 (which has faster-whisper 1.2.1 installed) without
modifying .venv_nova_sdk:
  python tools/v4_regression/verify_audio_whisper.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
AUDIO_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Audio_Evidence" / "Genuine_TTS"

CLIPS = [
    ("E01", "en", "Hello, can you hear me?"),
    ("E02", "en", "I am looking for a two-bedroom apartment in Chennai."),
    ("E03", "en", "My budget is 80 lakh rupees."),
    ("E04", "en", "Does this property have covered car parking?"),
    ("E05", "en", "Tell me more about the first property."),
    ("H01", "hi", "नमस्ते, क्या आप हिंदी में बात कर सकते हैं?"),
    ("H02", "hi", "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"),
    ("H03", "hi", "मेरा बजट अस्सी लाख रुपये है।"),
    ("H04", "hi", "क्या इस प्रॉपर्टी में कार पार्किंग है?"),
    ("H05", "hi", "पहली प्रॉपर्टी के बारे में और बताइए।"),
    ("HL01", "hi", "मुझे Chennai में 2 BHK apartment चाहिए।"),
    ("HL02", "hi", "मेरा budget 80 lakhs है।"),
    ("HL03", "hi", "इस property में covered car parking available है?"),
    ("HL04", "hi", "First property के बारे में और details बताइए।"),
    ("HL05", "hi", "कल morning 10 बजे appointment book करना है।"),
]


def main() -> int:
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        print(f"WHISPER_IMPORT_ERROR: {exc}", file=sys.stderr)
        return 2

    model_name = sys.argv[1] if len(sys.argv) > 1 else "small"
    print(f"Loading faster-whisper model='{model_name}' (cpu, int8)...")
    model = WhisperModel(model_name, device="cpu", compute_type="int8")

    rows = []
    for cid, lang, expected in CLIPS:
        wav_p = AUDIO_DIR / f"{cid}.wav"
        if not wav_p.exists():
            rows.append({"id": cid, "lang": lang, "expected": expected, "transcript": "", "status": "MISSING"})
            continue
        segments, info = model.transcribe(str(wav_p), language=lang, beam_size=1)
        transcript = " ".join(seg.text.strip() for seg in segments).strip()
        ok = len(transcript) > 0
        rows.append({
            "id": cid,
            "lang": lang,
            "expected": expected,
            "transcript": transcript,
            "detected_lang": info.language,
            "lang_prob": round(float(info.language_probability), 3),
            "status": "PASS" if ok else "FAIL",
        })
        print(f"  {cid:4s} [{info.language}:{info.language_probability:.2f}] -> {transcript}")

    out_p = AUDIO_DIR / "whisper_transcript_verification.json"
    out_p.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(1 for r in rows if r["status"] == "PASS")
    print(f"WHISPER_VERIFICATION: {passed}/{len(rows)} transcribed")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
