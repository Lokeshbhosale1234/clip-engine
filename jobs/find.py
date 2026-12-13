"""Find new source videos, cut the best moments into clips, send them to Telegram for approval.

Run: python -m jobs.find
"""
import traceback

from ce import pick, render, source, store, telegram as tg
from ce.config import CFG, campaigns, now_iso


def process_video(state: dict, key: str, camp: dict, info: dict, local=None, cues=None) -> int:
    """Pick moments from one source video and send them for approval.
    YouTube sources are cut by downloading sections; Drive sources pass the whole file as `local`."""
    url = info.get("webpage_url") or f"https://www.youtube.com/watch?v={info['id']}"
    if cues is None:
        cues = source.transcript(url)
    if not cues:
        print(f"no transcript for {url}, skipping")
        return 0
    moments = pick.pick_moments(cues, camp, info.get("title", ""), info.get("duration"))
    print(f"{info.get('title', '')}: {info.get('duration') or 0:.0f}s long, {len(cues)} transcript lines, "
          f"{len(moments)} usable moment(s)")
    sent = 0
    for m in moments:
        clip = store.new_clip(key, {"id": info["id"], "url": url, "title": info.get("title", "")}, m)
        name = f"{key}_{clip['id']}"
        try:
            if local:
                src = source.cut_section(local, m["start"], m["end"], name)
            else:
                src = source.download_section(url, m["start"], m["end"], name)
            try:
                words = render.words_whisper(src)
            except Exception as e:
                print("whisper failed, using subtitle timings:", e)
                words = render.words_from_cues(cues, m["start"], m["end"])
            if CFG["render"].get("tighten"):
                src, words = render.tighten(src, words, name)
            out = render.render(src, words, m["hook"] if CFG["render"].get("top_text", True) else "", name)
            cap = (f"🎬 <b>{tg.esc(camp['name'])}</b> · {m['end'] - m['start']:.0f}s\n"
                   f"<b>{tg.esc(m['title'])}</b>\n<i>{tg.esc(m.get('why', ''))}</i>\n"
                   f"Source: {tg.esc(info.get('title', ''))[:80]}")
            if CFG["finding"].get("auto_approve"):
                clip["status"], clip["approved_at"] = "approved", now_iso()
                cap += "\n\n✅ <b>Auto-approved</b>: posts at the next 6:30–10:30 PM slot. Tap below to cancel."
                buttons = [[("❌ Don't post", f"reject:{clip['id']}")]]
            else:
                buttons = [[("✅ Post", f"approve:{clip['id']}"), ("❌ Skip", f"reject:{clip['id']}")]]
            mid, fid = tg.send_clip(out, cap, buttons)
            clip["telegram_message_id"], clip["file_id"] = mid, fid
            state["clips"].append(clip)
            store.save(state)
            sent += 1
        except Exception as e:
            traceback.print_exc()
            tg.send(f"⚠️ Clip failed ({tg.esc(camp['name'])}): {tg.esc(str(e))[:600]}")
    return sent


def process_drive(state: dict, key: str, camp: dict, per_run: int) -> int:
    """Use the next unseen files from the campaign's Google Drive list (e.g. BOXABL's approved footage)."""
    sent = done = 0
    for f in camp.get("drive_files", []):
        if done >= per_run:
            break
        sid = f"{key}:drive:{f['id']}"
        if sid in state["seen_sources"]:
            continue
        state["seen_sources"].append(sid)
        store.save(state)
        done += 1
        try:
            local = source.drive_download(f["id"], f"{key}_{f['id'][:8]}")
            cues = source.transcribe_file(local)
            info = {"id": f["id"], "title": f.get("title", ""), "duration": source.probe_duration(local),
                    "webpage_url": f"https://drive.google.com/file/d/{f['id']}/view"}
            sent += process_video(state, key, camp, info, local=local, cues=cues)
            local.unlink(missing_ok=True)
        except Exception as e:
            traceback.print_exc()
            tg.send(f"⚠️ {tg.esc(camp['name'])}: couldn't use Drive file {tg.esc(f.get('title', f['id']))}: "
                    f"{tg.esc(str(e))[:400]}")
    return sent


def main() -> None:
    state = store.load()
    if state.get("paused"):
        print("paused")
        return
    per_run = CFG["finding"]["videos_per_run"]
    total, blocked = 0, 0
    for key, camp in campaigns().items():
        if camp.get("drive_files"):
            total += process_drive(state, key, camp, per_run)
        done = 0
        for src_url in camp.get("sources", []):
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
    try:
        from jobs import audience
        audience.main()  # daily viewer-country check (BOXABL needs 40%+ US/UK/CA/AU)
    except Exception as e:
        print("audience check failed:", e)


if __name__ == "__main__":
    main()
