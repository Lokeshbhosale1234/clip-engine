"""Ask Claude to pick the best clip-worthy moments from a timed transcript."""
from . import llm
from .config import CFG

SYSTEM = (
    "You are a top short-form video editor who clips long videos into viral YouTube Shorts, "
    "Instagram Reels and TikToks. You pick self-contained moments with a strong opening line, "
    "one clear idea, and a satisfying ending. Never cut mid-sentence."
)


def chunk_text(cues: list[dict], max_chars: int = 60000) -> str:
    lines, total = [], 0
    for c in cues:
        line = f"[{c['start']:.1f}] {c['text']}"
        total += len(line) + 1
        if total > max_chars:
            break
        lines.append(line)
    return "\n".join(lines)


def validate(moments: list, duration: float | None, lo: int, hi: int) -> list[dict]:
    good = []
    for m in moments or []:
        try:
            s, e = float(m["start"]), float(m["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if e - s > hi:
            e = s + hi
        if e - s < lo or s < 0 or (duration and e > duration + 1):
            continue
        if any(not (e <= g["start"] or s >= g["end"]) for g in good):
            continue  # overlaps an earlier pick
        beats = []
        for b in m.get("beats") or []:
            try:
                at = float(b["at"])
            except (KeyError, TypeError, ValueError):
                continue
            text = str(b.get("text", "")).strip()[:70]
            if text and 0 <= at < e - s:
                beats.append({"at": round(at, 2), "text": text})
        good.append({"start": round(s, 2), "end": round(e, 2),
                     "hook": str(m.get("hook", "")).strip()[:60],
                     "beats": sorted(beats, key=lambda b: b["at"]),
                     "title": str(m.get("title", "")).strip()[:90],
                     "why": str(m.get("why", ""))[:200]})
    return good


VOICE_LOOP_RULES = """
Curiosity loop with a VOICE (required): a narrator's voice will ask short questions out loud over the clip,
and the footage right after each question must answer it, which leads to the next question.
Write 2-4 "beats": spoken questions/teases (max 9 words each, natural spoken English, American style)
timed in seconds FROM THE CLIP START. The first beat is at 0.0 and hooks instantly
(e.g. "Why does Elon Musk live in a box?"). Put later beats in pauses or just before the answer,
at least 4 seconds apart. The last beat asks the viewer something (e.g. "Would you live in one?").
Only claim what the footage shows or says. Never mention stock, shares or investing.
"""

LOOP_RULES = """
Curiosity loop (required): the clip must feel like a chain of questions and answers so the viewer
can't stop watching. Choose a moment where the footage itself keeps paying off and opening the next question.
Write 3-5 "beats": short on-screen lines (max 9 words) timed in seconds FROM THE CLIP START.
- Beat at 0.0: an open question or bold tease the clip answers (e.g. "Elon Musk lives in THIS?").
- Middle beats: each lands right as the footage answers the last one, and opens the next question
  (e.g. "It's only 361 sq ft..." -> "...so what does it cost?" -> "Less than a new truck.").
- Last beat: a question to the viewer that invites a comment (e.g. "Would you live in it?").
Each beat replaces the previous one on screen. Keep them factual: only claim what the footage shows or says.
"""


def pick_moments(cues: list[dict], camp: dict, video_title: str, duration: float | None,
                 n: int | None = None, loop: bool | None = None, voice: bool = False) -> list[dict]:
    f = CFG["finding"]
    lo, hi = f["min_clip_sec"], f["max_clip_sec"]
    n = n or f["moments_per_video"]
    loop = f.get("curiosity_loop", False) if loop is None else loop
    prompt = f"""Video: "{video_title}"
Niche: {camp.get('niche', '')}

Timed transcript (seconds in brackets):
{chunk_text(cues)}

Pick the {n} best moments to post as separate vertical clips.
{('Campaign rules (a clip that breaks these is not paid):' + chr(10) + camp['rules']) if camp.get('rules') else ''}
Rules:
- Each clip {lo}-{hi} seconds long. Start on the first word of a sentence, end after a finished thought.
- The first 2 seconds must hook a scroller (bold claim, question, number, conflict).
- Prefer moments that make sense with zero context.
- No overlapping clips.
- hook: 2-6 word on-screen title in CAPS-friendly words, no emojis, no hashtags.
- title: a curiosity-driving post title under 80 characters.
{(VOICE_LOOP_RULES if voice else LOOP_RULES) if loop else ''}
Return JSON only:
{{"moments": [{{"start": 123.4, "end": 170.2, "hook": "...", "title": "...", "why": "..."{', "beats": [{"at": 0.0, "text": "..."}, {"at": 7.5, "text": "..."}]' if loop else ''}}}]}}"""
    data = llm.ask_json(SYSTEM, prompt)
    moments = data.get("moments", data) if isinstance(data, dict) else data
    good = validate(moments, duration, lo, hi)
    banned = [w.lower() for w in camp.get("banned_words", [])]
    if banned:
        good = [m for m in good if not mentions_banned(cues, m, banned)]
    return good[:n]


def mentions_banned(cues: list[dict], m: dict, banned: list[str]) -> bool:
    """True if the moment's speech, hook or title contains a banned word (e.g. Kanye, stock)."""
    spoken = " ".join(c["text"] for c in cues if c["end"] > m["start"] and c["start"] < m["end"])
    text = f" {spoken} {m.get('hook', '')} {m.get('title', '')} ".lower()
    return any(w in text for w in banned)
