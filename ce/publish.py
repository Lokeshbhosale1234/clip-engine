"""Post a clip to the NEW clip accounts via Composio and return shareable links.

Safety: every platform requires its pinned COMPOSIO_*_ACCOUNT_ID secret. Without it the
post is refused, so clips can never land on Neural Pulse by accident.
"""
from pathlib import Path

from .composio_client import ComposioError, run, youtube_account, instagram_account
from .config import CFG, env

ACCOUNT_SECRET = {"youtube": "COMPOSIO_YOUTUBE_ACCOUNT_ID",
                  "instagram": "COMPOSIO_INSTAGRAM_ACCOUNT_ID",
                  "tiktok": "COMPOSIO_TIKTOK_ACCOUNT_ID"}


def find_key(obj, key: str):
    if isinstance(obj, dict):
        if key in obj and isinstance(obj[key], (str, int)):
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def caption_for(clip: dict, camp: dict) -> str:
    m = clip["moment"]
    tags = list(dict.fromkeys(camp.get("required_tags", []) + camp.get("extra_hashtags", [])
                              + ["#trading" if "trad" in camp.get("niche", "") else "#business"]))
    line = f"\n{camp['caption_line']}" if camp.get("caption_line") else ""
    kw = f"\n\n{' | '.join(camp['keywords'])}" if camp.get("keywords") else ""  # plain-text keywords for search
    return f"{m['title']}{line}{kw}\n\nCredit: {camp.get('credit', '')}\n\n" + " ".join(tags)


def _require_account(platform: str):
    if platform == "youtube":
        youtube_account()  # raises unless a connection owns the Wealth Bytes channel
        return
    if platform == "instagram":
        instagram_account()  # raises unless a connection is @wealthbytes.clips
        return
    if not env(ACCOUNT_SECRET[platform], required=False):
        raise ComposioError(f"{ACCOUNT_SECRET[platform]} is not set — refusing to post so it can't go to Neural Pulse.")


def youtube(video: Path, clip: dict, camp: dict) -> str:
    _require_account("youtube")
    m = clip["moment"]
    data = run("YOUTUBE_MULTIPART_UPLOAD_VIDEO", {
        "title": (m["title"] or m["hook"])[:90] + " #Shorts",
        "description": caption_for(clip, camp) + " #Shorts",
        "tags": [t.lstrip("#@") for t in camp.get("required_tags", [])] + camp.get("keywords", []),
        "categoryId": "22", "privacyStatus": CFG["publishing"]["youtube_privacy"], "videoFile": str(video),
    }, retries=0)
    vid = find_key(data, "id") or find_key(data, "videoId")
    if not vid:
        raise ComposioError(f"YouTube upload returned no id: {str(data)[:300]}")
    return f"https://www.youtube.com/shorts/{vid}"


def instagram(video: Path, clip: dict, camp: dict) -> str:
    _require_account("instagram")
    info = run("INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me", "fields": "id,user_id,username"})
    uid = str(find_key(info, "user_id") or find_key(info, "id") or "me")
    box = run("INSTAGRAM_POST_IG_USER_MEDIA", {
        "ig_user_id": uid, "media_type": "REELS", "video_file": str(video),
        "caption": caption_for(clip, camp)[:2100], "share_to_feed": True, "thumb_offset": 1000,
    }, retries=0)
    cid = find_key(box, "id")
    if not cid:
        raise ComposioError(f"Instagram container returned no id: {str(box)[:300]}")
    pub = run("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", {
        "ig_user_id": uid, "creation_id": str(cid), "max_wait_seconds": 300, "poll_interval_seconds": 5,
    }, retries=0)
    mid = find_key(pub, "id")
    if not mid:
        raise ComposioError(f"Instagram publish returned no id: {str(pub)[:300]}")
    try:
        link = find_key(run("INSTAGRAM_GET_IG_MEDIA", {"ig_media_id": str(mid), "fields": "permalink"}), "permalink")
    except ComposioError:
        link = None
    return link or f"instagram media id {mid} (open the app to copy the link)"


def tiktok(video: Path, clip: dict, camp: dict) -> str:
    """Unaudited TikTok apps can't post publicly, so this sends a draft to your TikTok inbox."""
    _require_account("tiktok")
    data = run("TIKTOK_UPLOAD_VIDEO", {"file_to_upload": str(video), "publish": False,
                                       "caption": caption_for(clip, camp)[:2200]}, retries=0)
    pid = find_key(data, "publish_id")
    return f"draft in TikTok inbox (publish_id {pid}) — post it from the app, then send the link here"


def youtube_day() -> bool:
    """YouTube's upload limit is shared with Neural Pulse, so the channels take turns:
    even days (by date, India time) are Wealth Bytes days, odd days are Neural Pulse days."""
    from .config import IST, now_utc
    return now_utc().astimezone(IST).date().toordinal() % 2 == 0


def publish(video: Path, clip: dict, camp: dict) -> dict:
    """Returns {"links": {platform: url}, "errors": [...]} — one platform failing doesn't block others."""
    out = {"links": {}, "errors": []}
    for p in CFG["publishing"]["platforms"]:
        if p == "youtube" and not youtube_day():
            continue  # Neural Pulse's YouTube day; the daily catch-up uploads it on the next Wealth Bytes day
        try:
            out["links"][p] = {"youtube": youtube, "instagram": instagram, "tiktok": tiktok}[p](video, clip, camp)
        except Exception as e:
            out["errors"].append(f"{p}: {e}")
    return out
