"""Upload already-posted clips that never reached YouTube (oldest first), until the daily quota runs out.

Run: python -m jobs.backfill_youtube [max]
"""
import sys
import traceback

from ce import publish, store, telegram as tg
from ce.config import CFG, OUT, campaigns


def main() -> None:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    if not publish.youtube_day():
        print("Neural Pulse's YouTube day; skipping")
        return
    state = store.load()
    todo = [c for c in state["clips"] if c["status"] == "posted" and c.get("file_id")
            and not str((c.get("links") or {}).get("youtube", "")).startswith("http")]
    todo.sort(key=lambda c: c.get("posted_at") or "")
    print(f"{len(todo)} clip(s) missing from YouTube")
    done = 0
    for clip in todo[:limit]:
        camp = campaigns().get(clip["campaign"]) or CFG["campaigns"][clip["campaign"]]
        path = OUT / f"yt_{clip['id']}.mp4"
        try:
            tg.download(clip["file_id"], path)
            url = publish.youtube(path, clip, camp)
        except Exception as e:
            msg = str(e)
            print(f"{clip['id']}: {msg[:300]}")
            if "quota" in msg.lower() or "429" in msg:
                break  # out of uploads for today; the next run carries on
            traceback.print_exc()
            continue
        clip.setdefault("links", {})["youtube"] = url
        store.save(state)
        done += 1
        print(f"{clip['id']}: {url}")
        tg.send(f"📺 Posted to YouTube: {tg.esc(clip['moment']['title'])}\n{tg.esc(url)}\n\n"
                f"⏱ <b>Submit within 30 minutes</b> on Content Rewards:\n{camp['content_rewards_url']}")
    left = len(todo) - done
    if todo:
        tg.send(f"YouTube catch-up: {done} uploaded, {left} still to go"
                + (" (daily upload limit reached; I'll keep going on the next run)." if left else "."))
    store.save(state)


if __name__ == "__main__":
    main()
