"""Turn a downloaded segment into a 9:16 clip: blurred background, hook title, word-by-word captions."""
import subprocess
from pathlib import Path

from .config import CFG, FONTS, OUT

MAX_BYTES = 19 * 1024 * 1024  # Telegram bots can only download files under 20 MB


def words_whisper(video: Path) -> list[dict]:
    from faster_whisper import WhisperModel

    model = WhisperModel(CFG["render"].get("whisper_model", "small"), device="cpu", compute_type="int8")
    segs, _ = model.transcribe(str(video), language="en", word_timestamps=True, vad_filter=True)
    return [{"start": w.start, "end": w.end, "word": w.word.strip()}
            for s in segs for w in (s.words or []) if w.word.strip()]


def words_from_cues(cues: list[dict], start: float, end: float) -> list[dict]:
    """Fallback: spread each subtitle cue's words evenly across its time span."""
    out = []
    for c in cues:
        if c["end"] <= start or c["start"] >= end:
            continue
        ws = c["text"].split()
        if not ws:
            continue
        span = (c["end"] - c["start"]) / len(ws)
        for i, w in enumerate(ws):
            t = c["start"] + i * span - start
            if 0 <= t < end - start:
                out.append({"start": t, "end": t + span, "word": w})
    return out


BRAND_FIXES = {"boxable": "BOXABL", "box able": "BOXABL", "boxabl": "BOXABL", "boxables": "BOXABL's",
               "boxable's": "BOXABL's", "boxabl's": "BOXABL's"}


def fix_brand(words: list[dict]) -> list[dict]:
    """Auto-captions must spell BOXABL correctly (campaign rule). Also merges 'box' + 'able'."""
    out = []
    for w in words:
        key = w["word"].lower().strip(".,!?")
        if out and key in ("able", "abl") and out[-1]["word"].lower().strip(".,!?") == "box":
            out[-1] = {**out[-1], "word": "BOXABL", "end": w["end"]}
            continue
        if key in BRAND_FIXES:
            tail = w["word"][len(w["word"].rstrip(".,!?")):]
            w = {**w, "word": BRAND_FIXES[key] + tail}
        out.append(w)
    return out


def _ts(t: float) -> str:
    t = max(t, 0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(words: list[dict], hook, duration: float) -> str:
    """hook: a single title shown the whole clip, or a list of {"at", "text"} beats shown one after another."""
    r = CFG["render"]
    W, H, per = r["width"], r["height"], r.get("caption_words_per_line", 3)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,DejaVu Sans,74,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,230,1
Style: Cap,DejaVu Sans,92,&H00FFFFFF,&H0000E5FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,520,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if isinstance(hook, list):
        for i, b in enumerate(hook):
            end = hook[i + 1]["at"] if i + 1 < len(hook) else duration
            if end > b["at"]:
                ev.append(f"Dialogue: 1,{_ts(b['at'])},{_ts(min(end, duration))},Hook,,0,0,0,,{_esc(b['text'].upper())}")
    elif hook:
        ev.append(f"Dialogue: 1,{_ts(0)},{_ts(duration)},Hook,,0,0,0,,{_esc(hook.upper())}")
    for i in range(0, len(words), per):
        group = words[i:i + per]
        g_end = words[i + per]["start"] if i + per < len(words) else group[-1]["end"] + 0.3
        for j, w in enumerate(group):
            s = w["start"]
            e = group[j + 1]["start"] if j + 1 < len(group) else g_end
            if e <= s:
                continue
            text = " ".join(
                ("{\\c&H0000E5FF&}" + _esc(x["word"]).upper() + "{\\c&H00FFFFFF&}") if k == j else _esc(x["word"]).upper()
                for k, x in enumerate(group))
            ev.append(f"Dialogue: 0,{_ts(s)},{_ts(min(e, duration))},Cap,,0,0,0,,{text}")
    return head + "\n".join(ev) + "\n"


def probe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def render(src: Path, words: list[dict], hook, name: str) -> Path:
    r = CFG["render"]
    W, H, fps = r["width"], r["height"], r["fps"]
    dur = probe_duration(src)
    ass = OUT / f"{name}.ass"
    ass.write_text(build_ass(fix_brand(words), hook, dur), encoding="utf-8")
    out = OUT / f"{name}.mp4"
    # bundled fonts if present, else the system DejaVu fonts (installed by the workflows)
    fontsdir = f":fontsdir='{FONTS.as_posix()}'" if any(FONTS.glob("*.ttf")) else ""
    vf = (f"[0:v]split=2[a][b];"
          f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=28:2,eq=brightness=-0.12[bg];"
          f"[b]scale={W}:-2[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={fps},"
          f"subtitles='{ass.as_posix()}'{fontsdir}[v]")
    for rate in ("2400k", "1600k"):
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex", vf,
               "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
               "-maxrate", rate, "-bufsize", "4800k", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-t", f"{dur:.2f}", str(out)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {proc.stderr[-800:]}")
        if out.stat().st_size <= MAX_BYTES:
            break
    return out
