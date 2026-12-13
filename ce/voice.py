"""AI voice questions for the curiosity loop: speak short questions over the clip with ElevenLabs,
dipping the original audio while the voice talks."""
import subprocess
from pathlib import Path

import requests

from .config import CFG, OUT, env

API = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"


def tts(text: str, name: str) -> Path:
    vc = CFG.get("voice", {})
    out = OUT / f"{name}.mp3"
    r = requests.post(API.format(voice=vc.get("elevenlabs_voice_id", "nPczCjzI2devNBz1zQrb")),
                      headers={"xi-api-key": env("ELEVENLABS_API_KEY"), "accept": "audio/mpeg"},
                      json={"text": text, "model_id": vc.get("elevenlabs_model", "eleven_multilingual_v2"),
                            "voice_settings": vc.get("elevenlabs_settings")}, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"ElevenLabs error {r.status_code}: {r.text[:300]}")
    out.write_bytes(r.content)
    return out


def duration(path: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(p.stdout.strip() or 0)


def make_lines(lines: list[dict], name: str, clip_len: float) -> list[dict]:
    """lines: [{"at": sec, "text": "..."}] -> adds "mp3" and "end"; drops lines that would run past the clip."""
    out = []
    for i, ln in enumerate(lines):
        mp3 = tts(ln["text"], f"{name}_v{i}")
        end = ln["at"] + duration(mp3)
        if end <= clip_len + 0.2 and (not out or ln["at"] >= out[-1]["end"]):
            out.append({**ln, "mp3": mp3, "end": end})
    return out


def caption_words(lines: list[dict]) -> list[dict]:
    """Word timings for the spoken questions, spread evenly across each line, for the subtitles."""
    words = []
    for ln in lines:
        ws = ln["text"].split()
        step = (ln["end"] - ln["at"]) / max(len(ws), 1)
        words += [{"start": ln["at"] + i * step, "end": ln["at"] + (i + 1) * step, "word": w} for i, w in enumerate(ws)]
    return words


def mix(video: Path, lines: list[dict], name: str) -> Path:
    """Overlay the voice lines; original audio drops to 20% while the voice speaks."""
    if not lines:
        return video
    out = OUT / f"{name}_voiced.mp4"
    duck = "+".join(f"between(t,{ln['at']:.2f},{ln['end']:.2f})" for ln in lines)
    inputs, chains, labels = ["-i", str(video)], [f"[0:a]volume='if({duck},0.2,1)':eval=frame[bg]"], ["[bg]"]
    for i, ln in enumerate(lines, start=1):
        inputs += ["-i", str(ln["mp3"])]
        ms = int(ln["at"] * 1000)
        chains.append(f"[{i}:a]adelay={ms}|{ms},volume=1.6[v{i}]")
        labels.append(f"[v{i}]")
    fc = ";".join(chains) + f";{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=first[a]"
    p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", fc,
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", str(out)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"voice mix failed: {p.stderr[-500:]}")
    return out
