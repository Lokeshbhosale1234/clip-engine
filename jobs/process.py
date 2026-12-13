"""Read Telegram taps, post approved clips (daily cap + spacing), and send the links to submit.

Run: python -m jobs.process

Bot commands: /status  /pause  /resume  /help
"""
import traceback

from ce import publish, store, telegram as tg
from ce.config import CFG, IST, OUT, campaigns, now_iso, now_utc


def posts_today(state: dict) -> int:
    today = now_utc().astimezone(IST).date().isoformat()
    return sum(1 for c in state["clips"] if c["status"] == "posted" and (c.get("posted_at") or "")[:10] == today)


def last_post_age_min(state: dict) -> float:
    times = [c["posted_at"] for c in state["clips"] if c.get("posted_at")]
    if not times:
        return 1e9
    from datetime import datetime
    return (now_utc() - datetime.fromisoformat(max(times))).total_seconds() / 60


def in_post_hours() -> bool:
    hours = CFG["publishing"].get("post_hours_utc")
    return not hours or now_utc().hour in hours


def can_post(state: dict) -> bool:
    p = CFG["publishing"]
    return (in_post_hours() and posts_today(state) < p["max_posts_per_day"]
            and last_post_age_min(state) >= p["min_gap_minutes"])


def post_one(state: dict, clip: dict) -> None:
    camp = campaigns().get(clip["campaign"]) or CFG["campaigns"][clip["campaign"]]
    path = OUT / f"post_{clip['id']}.mp4"
    tg.download(clip["file_id"], path)
    res = publish.publish(path, clip, camp)
    clip["links"], clip["errors"] = res["links"], res["errors"]
    real_links = {k: v for k, v in res["links"].items() if v.startswith("http")}
    if res["links"]:
        clip["status"] = "posted"
        clip["posted_at"] = now_utc().astimezone(IST).isoformat(timespec="seconds")
    else:
        clip["status"] = "failed"
    lines = [f"📤 <b>{tg.esc(camp['name'])}</b> — {tg.esc(clip['moment']['title'])}"]
    for k, v in res["links"].items():
        lines.append(f"• {k}: {tg.esc(v)}")
    if real_links:
        lines.append(f"\n⏱ <b>Submit within 30 minutes</b> on Content Rewards:\n{camp['content_rewards_url']}")
    for e in res["errors"]:
        lines.append(f"⚠️ {tg.esc(e)[:400]}")
    buttons = [[("🔁 Retry", f"retry:{clip['id']}")]] if clip["status"] == "failed" else None
    tg.send("\n".join(lines), buttons=buttons, reply_to=clip.get("telegram_message_id"))


def handle_callback(state: dict, cb: dict) -> None:
    action, _, cid = cb.get("data", "").partition(":")
    clip = store.find(state, cid)
    msg_id = (cb.get("message") or {}).get("message_id")
    if not clip:
        tg.answer_callback(cb["id"], "Unknown clip")
        return
    if action == "approve" and clip["status"] == "pending":
        clip["status"], clip["approved_at"] = "approved", now_iso()
        tg.answer_callback(cb["id"], "Queued")
        tg.edit_buttons(msg_id, "✅ Queued. I'll post it at the next free slot and send you the links.")
    elif action == "reject" and clip["status"] in ("pending", "approved"):
        clip["status"] = "rejected"
        tg.answer_callback(cb["id"], "Skipped")
        tg.edit_buttons(msg_id)
    elif action == "retry" and clip["status"] == "failed":
        clip["status"] = "approved"
        tg.answer_callback(cb["id"], "Retrying")
    else:
        tg.answer_callback(cb["id"], f"Already {clip['status']}")


def status_text(state: dict) -> str:
    by = {}
    for c in state["clips"]:
        by[c["status"]] = by.get(c["status"], 0) + 1
    return (f"<b>Clip Engine</b> {'⏸ paused' if state.get('paused') else '▶️ running'}\n"
            + "\n".join(f"{k}: {v}" for k, v in sorted(by.items()))
            + f"\nPosted today: {posts_today(state)}/{CFG['publishing']['max_posts_per_day']}")


def handle_message(state: dict, msg: dict) -> None:
    cmd = (msg.get("text") or "").strip().split(" ")[0].lower()
    if cmd == "/status":
        tg.send(status_text(state))
    elif cmd == "/pause":
        state["paused"] = True
        tg.send("⏸ Paused. Nothing will be found or posted until /resume.")
    elif cmd == "/resume":
        state["paused"] = False
        tg.send("▶️ Resumed.")
    elif cmd in ("/start", "/help"):
        tg.send("Clip Engine. Tap ✅ Post or ❌ Skip on clips. Commands: /status /pause /resume.")


def main() -> None:
    state = store.load()
    me = str(tg.chat_id())
    for u in tg.updates(state.get("telegram_offset", 0)):
        state["telegram_offset"] = u["update_id"] + 1
        try:
            if "callback_query" in u:
                cb = u["callback_query"]
                if str((cb.get("message") or {}).get("chat", {}).get("id")) == me:
                    handle_callback(state, cb)
            elif "message" in u and str(u["message"]["chat"]["id"]) == me:
                handle_message(state, u["message"])
        except Exception as e:
            traceback.print_exc()
            tg.send(f"⚠️ Error: {tg.esc(str(e))[:500]}")
        store.save(state)

    queue = sorted([c for c in state["clips"] if c["status"] == "approved"], key=lambda c: c.get("approved_at", ""))
    if queue and not state.get("paused") and can_post(state):
        clip = queue[0]
        clip["status"] = "posting"
        store.save(state)  # mark first so a crash can't double-post
        try:
            post_one(state, clip)
        except Exception as e:
            traceback.print_exc()
            clip["status"] = "failed"
            tg.send(f"⚠️ Posting failed: {tg.esc(str(e))[:500]}", buttons=[[("🔁 Retry", f"retry:{clip['id']}")]])
    # a run killed mid-post leaves "posting": never auto-retry those (could duplicate); flag instead
    for c in state["clips"]:
        if c["status"] == "posting" and c is not (queue[0] if queue else None):
            c["status"] = "failed"
            tg.send(f"⚠️ Clip {c['id']} was interrupted while posting. Check the accounts before tapping Retry.",
                    buttons=[[("🔁 Retry", f"retry:{c['id']}")]])
    store.save(state)


if __name__ == "__main__":
    main()
