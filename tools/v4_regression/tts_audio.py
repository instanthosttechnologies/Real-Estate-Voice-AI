"""Programmatic genuine neural TTS & 24kHz s16le mono PCM generator for V4.

Primary provider: Microsoft Edge Neural TTS via isolated `uvx edge-tts` (zero paid API,
zero system-wide installs):
  - English (en-IN):  en-IN-NeerjaNeural (natural Indian English)
  - Hindi (hi-IN):    hi-IN-SwaraNeural  (natural Hindi Devanagari)
  - Hinglish:         hi-IN-SwaraNeural  with mixed Devanagari + English text

Audio format verified from frontend/src/lib/voice-client.ts & backend/app/services/voice/base.py:
  - Sample rate: 24,000 Hz
  - Encoding:    16-bit signed little-endian linear PCM (s16le)
  - Channels:    1 (mono)
  - Chunk size:  4,096 samples / 8,192 bytes per full WebSocket frame
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Dict

from .config import AUDIO_CHANNELS, AUDIO_CHUNK_BYTES, AUDIO_SAMPLE_RATE, AUDIO_SAMPLE_WIDTH_BYTES

DEFAULT_VOICES = {
    "en-IN": "en-IN-NeerjaNeural",
    "hi-IN": "hi-IN-SwaraNeural",
    "hinglish": "hi-IN-SwaraNeural",
}


def convert_to_app_audio(input_media: Path, wav_path: Path, pcm_path: Path) -> bool:
    """Convert any audio file to exact V4 WAV + s16le mono 24kHz PCM."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    r1 = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(input_media), "-ar", str(AUDIO_SAMPLE_RATE), "-ac", str(AUDIO_CHANNELS), "-c:a", "pcm_s16le", str(wav_path)],
        capture_output=True, text=True, timeout=30,
    )
    r2 = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(input_media), "-ar", str(AUDIO_SAMPLE_RATE), "-ac", str(AUDIO_CHANNELS), "-f", "s16le", str(pcm_path)],
        capture_output=True, text=True, timeout=30,
    )
    return r1.returncode == 0 and r2.returncode == 0 and wav_path.exists() and pcm_path.exists()


def generate_genuine_tts_audio(
    text: str,
    out_dir: Path,
    file_stem: str,
    lang: str = "en-IN",
    voice: str | None = None,
) -> Dict[str, object]:
    """Generate genuine neural speech (never synthetic formant fallback).

    Raises RuntimeError if genuine speech cannot be generated so callers cannot
    silently treat synthetic tones as valid Hindi/English speech.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    chosen_voice = voice or DEFAULT_VOICES.get(lang, "en-IN-NeerjaNeural")
    mp3_path = out_dir / f"{file_stem}.mp3"
    wav_path = out_dir / f"{file_stem}.wav"
    pcm_path = out_dir / f"{file_stem}.pcm"

    proc = subprocess.run(
        ["uvx", "edge-tts", "--voice", chosen_voice, "--text", text, "--write-media", str(mp3_path)],
        capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0 or not mp3_path.exists() or mp3_path.stat().st_size < 1000:
        raise RuntimeError(f"Genuine TTS failed for {file_stem} ({chosen_voice}): {proc.stderr.strip()}")
    if not convert_to_app_audio(mp3_path, wav_path, pcm_path):
        raise RuntimeError(f"ffmpeg conversion failed for {file_stem}")

    pcm_bytes = pcm_path.stat().st_size
    duration_ms = round((pcm_bytes / (AUDIO_SAMPLE_RATE * AUDIO_SAMPLE_WIDTH_BYTES)) * 1000.0, 1)
    return {
        "file_stem": file_stem,
        "language": lang,
        "voice": chosen_voice,
        "text": text,
        "mp3_path": str(mp3_path),
        "wav_path": str(wav_path),
        "pcm_path": str(pcm_path),
        "pcm_bytes": pcm_bytes,
        "full_8192_chunks": pcm_bytes // AUDIO_CHUNK_BYTES,
        "duration_ms": duration_ms,
        "sample_rate": AUDIO_SAMPLE_RATE,
        "channels": AUDIO_CHANNELS,
        "encoding": "s16le",
        "synthesis_method": "edge_tts_neural_ffmpeg_pcm24k",
    }
