"""Find new source videos and fetch transcripts / media with yt-dlp.

If YouTube blocks GitHub's servers ("Sign in to confirm you're not a bot"), add a
cookies.txt export of a throwaway YouTube login as the YT_COOKIES secret.
"""
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import OUT


def _base_cmd() -> list[str]:
    cmd = ["yt-dlp", "--no-warnings", "--quiet", "--no-progress"]
    cookies = os.environ.get("YT_COOKIES", "")
    if cookies:
        p = Path(tempfile.gettempdir()) / "yt_cookies.txt"
        p.write_text(cookies, encoding="utf-8")
        cmd += ["--cookies", str(p)]
    return cmd


def _run(args: list[str], timeout: int = 900) -> str:
    proc = subprocess.run(_base_cmd() + args, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout)[-600:]
        if "not a bot" in msg or "Sign in to confirm" in msg:
            msg += "\n→ YouTube is blocking this server. Add a YT_COOKIES secret (see README)."
        raise RuntimeError(f"yt-dlp failed: {msg}")
    return proc.stdout


def recent_videos(source_url: str, limit: int = 15) -> list[dict]:
    """Newest uploads from a channel/playlist URL (or a single video URL)."""
    if "watch?v=" in source_url or "youtu.be/" in source_url:
        out = _run(["-J", "--skip-download", source_url])
        items = [json.loads(out)]
    else:
        out = _run(["-J", "--flat-playlist", "--playlist-end", str(limit), source_url])
        items = json.loads(out).get("entries") or []
    vids = []
    for e in items:
        vid = e.get("id")
        if not vid or e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        vids.append({"id": vid, "title": e.get("title", ""),
                     "url": f"https://www.youtube.com/watch?v={vid}",
                     "duration": e.get("duration"), "upload_date": e.get("upload_date")})
    return vids


def details(url: str) -> dict:
    return json.loads(_run(["-J", "--skip-download", url]))


def is_fresh(info: dict, max_age_days: int) -> bool:
    d = info.get("upload_date")
    if not d:
        return True
    when = datetime.strptime(d, "%Y%m%d").replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - when <= timedelta(days=max_age_days)


_TS = re.compile(r"(\d+):(\d+):(\d+)[.,](\d+)\s+-->\s+(\d+):(\d+):(\d+)[.,](\d+)")


def _secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_vtt(text: str) -> list[dict]:
    """VTT -> [{start, end, text}], dropping YouTube's rolling duplicate lines."""
    cues, last = [], ""
    blocks = re.split(r"\n\s*\n", text)
    for b in blocks:
        m = _TS.search(b)
        if not m:
            continue
        lines = [re.sub(r"<[^>]+>", "", l).strip() for l in b[m.end():].strip().splitlines()]
        lines = [l for l in lines if l]
        if not lines:
            continue
        t = lines[-1]
        if t == last:
            continue
        last = t
        cues.append({"start": _secs(*m.groups()[:4]), "end": _secs(*m.groups()[4:]), "text": t})
    return cues


def transcript(url: str) -> list[dict]:
    """Auto/manual English subtitles as timed cues. Empty list if none."""
    with tempfile.TemporaryDirectory() as d:
        try:
            _run(["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "en.*,en",
                  "--sub-format", "vtt", "-o", f"{d}/%(id)s.%(ext)s", url])
        except RuntimeError as e:
            print("subtitle fetch failed:", e)
            return []
        files = sorted(Path(d).glob("*.vtt"))
        return parse_vtt(files[0].read_text(encoding="utf-8")) if files else []


def download_section(url: str, start: float, end: float, name: str) -> Path:
    """Download just [start, end] of a video (≤1080p) as mp4."""
    out = OUT / f"{name}_src.mp4"
    out.unlink(missing_ok=True)
    _run(["-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/b",
          "--download-sections", f"*{start:.2f}-{end:.2f}", "--force-keyframes-at-cuts",
          "--merge-output-format", "mp4", "-o", str(out), url], timeout=1200)
    if not out.exists():
        cands = sorted(OUT.glob(f"{name}_src*"))
        if not cands:
            raise RuntimeError("download produced no file")
        cands[0].rename(out)
    return out


# ---------- Google Drive sources (e.g. BOXABL's approved footage) ----------

def drive_download(file_id: str, name: str) -> Path:
    """Download a public Google Drive video file (handles the large-file confirmation page)."""
    import gdown

    out = OUT / f"{name}_full.mp4"
    if out.exists() and out.stat().st_size > 0:
        return out
    got = gdown.download(id=file_id, output=str(out), quiet=True)
    if not got or not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"Google Drive download failed for {file_id} (file may be private or over quota)")
    return out


def probe_duration(path: Path) -> float:
    proc = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                          capture_output=True, text=True)
    return float(proc.stdout.strip() or 0)


def transcribe_file(path: Path) -> list[dict]:
    """Whole-video transcript as timed cues, for videos that have no YouTube subtitles."""
    from faster_whisper import WhisperModel

    model = WhisperModel("base", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(str(path), language="en", vad_filter=True)
    return [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segs if s.text.strip()]


def cut_section(path: Path, start: float, end: float, name: str) -> Path:
    """Cut [start, end] out of a local video, re-encoding so the cut is frame-accurate."""
    out = OUT / f"{name}_src.mp4"
    proc = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-i", str(path),
                           "-t", f"{end - start:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                           "-c:a", "aac", "-b:a", "160k", str(out)], capture_output=True, text=True)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg cut failed: {proc.stderr[-400:]}")
    return out
