"""Independent audio quality & format verification for genuine EN/HI/HL TTS clips."""
from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path
from typing import Dict, List

ROOT = Path(r"D:\Brain Magic\RealEstate_Voice_AI_English_Hindi_Development")
AUDIO_DIR = ROOT / "V4_Verification" / "Automated_Regression" / "Audio_Evidence" / "Genuine_TTS"

SCENARIOS: List[Dict[str, str]] = [
    {"id": "E01", "lang": "en", "voice": "en-IN-NeerjaNeural", "text": "Hello, can you hear me?"},
    {"id": "E02", "lang": "en", "voice": "en-IN-NeerjaNeural", "text": "I am looking for a two-bedroom apartment in Chennai."},
    {"id": "E03", "lang": "en", "voice": "en-IN-NeerjaNeural", "text": "My budget is 80 lakh rupees."},
    {"id": "E04", "lang": "en", "voice": "en-IN-NeerjaNeural", "text": "Does this property have covered car parking?"},
    {"id": "E05", "lang": "en", "voice": "en-IN-NeerjaNeural", "text": "Tell me more about the first property."},
    {"id": "H01", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "नमस्ते, क्या आप हिंदी में बात कर सकते हैं?"},
    {"id": "H02", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "मुझे चेन्नई में दो बेडरूम का फ्लैट चाहिए।"},
    {"id": "H03", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "मेरा बजट अस्सी लाख रुपये है।"},
    {"id": "H04", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "क्या इस प्रॉपर्टी में कार पार्किंग है?"},
    {"id": "H05", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "पहली प्रॉपर्टी के बारे में और बताइए।"},
    {"id": "HL01", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "मुझे Chennai में 2 BHK apartment चाहिए।"},
    {"id": "HL02", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "मेरा budget 80 lakhs है।"},
    {"id": "HL03", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "इस property में covered car parking available है?"},
    {"id": "HL04", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "First property के बारे में और details बताइए।"},
    {"id": "HL05", "lang": "hi", "voice": "hi-IN-SwaraNeural", "text": "कल morning 10 बजे appointment book करना है।"},
]


def analyze_pcm_and_wav(wav_path: Path, pcm_path: Path) -> Dict[str, object]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        frames = wf.getnframes()
    raw = pcm_path.read_bytes()
    n_samples = len(raw) // 2
    samples = struct.unpack(f"<{n_samples}h", raw) if n_samples else ()
    peak = max((abs(x) for x in samples), default=0)
    rms = math.sqrt(sum(x * x for x in samples) / n_samples) if n_samples else 0.0
    clipped = sum(1 for x in samples if abs(x) >= 32760)
    duration_s = round(n_samples / float(sr or 24000), 3)
    return {
        "sample_rate": sr,
        "channels": ch,
        "sample_width_bytes": sw,
        "wav_frames": frames,
        "pcm_bytes": len(raw),
        "full_8192_chunks": len(raw) // 8192,
        "duration_s": duration_s,
        "rms": round(rms, 1),
        "peak": peak,
        "clipped_samples": clipped,
        "format_ok": (sr == 24000 and ch == 1 and sw == 2 and len(raw) % 2 == 0),
        "non_silent": rms > 200.0,
        "not_clipped": clipped <= max(5, int(n_samples * 0.005)),
        "duration_ok": 0.5 <= duration_s <= 15.0,
    }


def main() -> int:
    results = []
    for item in SCENARIOS:
        sid = item["id"]
        wav_p = AUDIO_DIR / f"{sid}.wav"
        pcm_p = AUDIO_DIR / f"{sid}.pcm"
        if not wav_p.exists() or not pcm_p.exists():
            results.append({**item, "status": "MISSING"})
            continue
        metrics = analyze_pcm_and_wav(wav_p, pcm_p)
        ok = bool(metrics["format_ok"] and metrics["non_silent"] and metrics["not_clipped"] and metrics["duration_ok"])
        results.append({**item, **metrics, "status": "PASS" if ok else "FAIL"})

    out_p = AUDIO_DIR / "audio_quality_report.json"
    out_p.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(1 for r in results if r.get("status") == "PASS")
    print(f"AUDIO_QUALITY_CHECK: {passed}/{len(results)} PASS")
    for r in results:
        print(f"  {r['id']:4s} status={r['status']} dur={r.get('duration_s')}s rms={r.get('rms')} peak={r.get('peak')} clip={r.get('clipped_samples')} chunks={r.get('full_8192_chunks')}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
