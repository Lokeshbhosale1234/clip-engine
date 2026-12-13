"""Make ONE test clip with the curiosity-loop style and send it to Telegram for review.

Nothing is saved, queued or posted. Run: python -m jobs.test_clip [drive_file_id]
(Actions -> Test clip). Default source: the Elon Musk on Boxabl clip from BOXABL's Drive.
"""
import sys

from ce import pick, render, source, telegram as tg
from ce.config import CFG

DEFAULT_FILE = "1OnH2B5N-TaGyHqPdmT0uxdCeA-38FXry"


def main(file_id: str) -> None:
    camp = CFG["campaigns"]["boxabl"]
    title = next((f["title"] for f in camp.get("drive_files", []) if f["id"] == file_id), file_id)
    local = source.drive_download(file_id, f"test_{file_id[:8]}")
    cues = source.transcribe_file(local)
    duration = source.probe_duration(local)
    print(f"{title}: {duration:.0f}s, {len(cues)} transcript lines")
    moments = pick.pick_moments(cues, camp, title, duration, n=1)
    if not moments:
        tg.send(f"🧪 Test clip: no usable moment found in {tg.esc(title)} ({duration:.0f}s).")
        return
    m = moments[0]
    src = source.cut_section(local, m["start"], m["end"], "test")
    try:
        words = render.words_whisper(src)
    except Exception as e:
        print("whisper failed, using transcript timings:", e)
        words = render.words_from_cues(cues, m["start"], m["end"])
    before = render.probe_duration(src)
    tight, tight_words = render.tighten(src, words, "test")
    after = render.probe_duration(tight)
    out = render.render(tight, render.fix_brand(tight_words), "", "test_clip")  # subtitles only
    cap = (f"🧪 <b>TEST — not posted, not saved</b>\nTightened: dead air and um/uh removed, soft fades at cuts\n"
           f"{before:.1f}s → {after:.1f}s from {tg.esc(title)} ({m['start']:.0f}s–{m['end']:.0f}s)\n"
           f"<b>{tg.esc(m['title'])}</b>")
    tg.send_clip(out, cap, [])
    print("sent test clip")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else DEFAULT_FILE)
