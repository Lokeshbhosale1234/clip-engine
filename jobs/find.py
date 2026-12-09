"""Find new source videos, cut the best moments into clips, send them to Telegram for approval.

Run: python -m jobs.find
"""
import traceback

from ce import pick, render, source, store, telegram as tg
from ce.config import CFG, campaigns


def process_video(state: dict, key: str, camp: dict, info: dict) -> int:
    url = info.get("webpage_url") or f"https://www.youtube.com/watch?v={info['id']}"
    cues = source.transcript(url)
    if not cues:
        print(f"no transcript for {url}, skipping")
        return 0
    moments = pick.pick_moments(cues, camp, info.get("title", ""), info.get("duration"))
    sent = 0
    for m in moments:
        clip = store.new_clip(key, {"id": info["id"], "url": url, "title": info.get("title", "")}, m)
        name = f"{key}_{clip['id']}"
        try:
            src = source.download_section(url, m["start"], m["end"], name)
            try:
                words = render.words_whisper(src)
            except Exception as e:
                print("whisper failed, using subtitle timings:", e)
                words = render.words_from_cues(cues, m["start"], m["end"])
            out = render.render(src, words, m["hook"], name)
            cap = (f"🎬 <b>{tg.esc(camp['name'])}</b> · {m['end'] - m['start']:.0f}s\n"
                   f"<b>{tg.esc(m['title'])}</b>\n<i>{tg.esc(m.get('why', ''))}</i>\n"
                   f"Source: {tg.esc(info.get('title', ''))[:80]}")
            mid, fid = tg.send_clip(out, cap, [[("✅ Post", f"approve:{clip['id']}"), ("❌ Skip", f"reject:{clip['id']}")]])
            clip["telegram_message_id"], clip["file_id"] = mid, fid
            state["clips"].append(clip)
            store.save(state)
            sent += 1
        except Exception as e:
            traceback.print_exc()
            tg.send(f"⚠️ Clip failed ({tg.esc(camp['name'])}): {tg.esc(str(e))[:600]}")
    return sent


def main() -> None:
    state = store.load()
    if state.get("paused"):
        print("paused")
        return
    per_run = CFG["finding"]["videos_per_run"]
    total, blocked = 0, 0
    for key, camp in campaigns().items():
        done = 0
        for src_url in camp["sources"]:
            if done >= per_run:
                break
            try:
                vids = source.recent_videos(src_url)
            except Exception as e:
                tg.send(f"⚠️ Couldn't list {tg.esc(src_url)}: {tg.esc(str(e))[:500]}")
                continue
            for v in vids:
                if done >= per_run:
                    break
                sid = f"{key}:{v['id']}"
                if sid in state["seen_sources"]:
                    continue
                try:
                    info = source.details(v["url"])
                except Exception as e:
                    print("details failed:", e)
                    if "not a bot" in str(e) or "Sign in to confirm" in str(e):
                        blocked += 1
                    continue
                state["seen_sources"].append(sid)
                store.save(state)
                if not source.is_fresh(info, camp.get("max_source_age_days", 21)) or (info.get("duration") or 0) < 90:
                    continue
                total += process_video(state, key, camp, info)
                done += 1
    store.save(state)
    if blocked:
        tg.send(f"⚠️ YouTube blocked {blocked} download(s) from GitHub's servers (\"confirm you're not a bot\"). "
                "Add or refresh the <b>YT_COOKIES</b> secret, then run Find clips again.")
    print(f"sent {total} clip(s) for approval; {blocked} blocked by YouTube")


if __name__ == "__main__":
    main()
