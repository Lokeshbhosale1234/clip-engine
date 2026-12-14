"""Thin wrapper around the Composio SDK.

Secrets used:
  COMPOSIO_API_KEY      - from https://dashboard.composio.dev (Settings -> API keys)
  COMPOSIO_USER_ID      - the Composio user id that owns your YouTube/Instagram connections
                          (run `python -m jobs.check_setup` to list them)
  YouTube: found automatically by channel id (CLIP_CHANNEL_ID below).
  COMPOSIO_INSTAGRAM_ACCOUNT_ID / COMPOSIO_TIKTOK_ACCOUNT_ID - pin the clip accounts (ca_...).
"""
import json
import time
from functools import lru_cache

from .config import OUT, env


class ComposioError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def client():
    from composio import Composio

    return Composio(
        api_key=env("COMPOSIO_API_KEY"),
        dangerously_allow_auto_upload_download_files=True,
        file_upload_dirs=[str(OUT)],
    )


# The Wealth Bytes clip channel. The YouTube connection that owns it is looked up before each
# run, so clips can never go to Neural Pulse even though both channels are connected.
CLIP_CHANNEL_ID = "UCCnNQGWtVj7wpwcD1aySeOw"


@lru_cache(maxsize=1)
def youtube_account() -> str:
    pinned = env("COMPOSIO_YOUTUBE_ACCOUNT_ID", required=False)
    uid = env("COMPOSIO_USER_ID", required=False) or "default"
    res = client().connected_accounts.list(user_ids=[uid], toolkit_slugs=["youtube"], statuses=["ACTIVE"])
    ids = [pinned] if pinned else [a.id for a in (getattr(res, "items", None) or [])]
    for ca in ids:
        try:
            r = client().tools.execute("YOUTUBE_LIST_CHANNELS", {"part": "id", "mine": True}, user_id=uid,
                                       connected_account_id=ca, dangerously_skip_version_check=True)
        except Exception as e:
            print(f"[composio] couldn't check YouTube account {ca}: {e}")
            continue
        if "quotaExceeded" in str(r) or "exceeded your" in str(r):
            raise ComposioError("YouTube daily upload quota is used up (it resets around 1:30 PM India time). "
                                "This clip was not uploaded to YouTube.")
        if CLIP_CHANNEL_ID in str(r.get("data")) and "UCdPZSQKZPx4HjLdt9cTonFQ" not in str(r.get("data")):  # never the Neural Pulse channel
            print(f"[composio] using YouTube account {ca} for channel {CLIP_CHANNEL_ID}")
            return ca
    raise ComposioError(f"No connected YouTube account owns the Wealth Bytes channel {CLIP_CHANNEL_ID} "
                        f"(checked {ids}). Run the 'Connect accounts' workflow. Refusing to upload.")


# The Wealth Bytes Instagram. Matched by username, so clips can never go to @neural_pulse.in.
CLIP_INSTAGRAM_USERNAME = "wealthbytes.clips"


@lru_cache(maxsize=1)
def instagram_account() -> str:
    pinned = env("COMPOSIO_INSTAGRAM_ACCOUNT_ID", required=False)
    uid = env("COMPOSIO_USER_ID", required=False) or "default"
    res = client().connected_accounts.list(user_ids=[uid], toolkit_slugs=["instagram"], statuses=["ACTIVE"])
    ids = [pinned] if pinned else [a.id for a in (getattr(res, "items", None) or [])]
    for ca in ids:
        try:
            r = client().tools.execute("INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me", "fields": "id,username"},
                                       user_id=uid, connected_account_id=ca, dangerously_skip_version_check=True)
        except Exception as e:
            print(f"[composio] couldn't check Instagram account {ca}: {e}")
            continue
        if "neural_pulse.in" not in str(r.get("data")) and f'"{CLIP_INSTAGRAM_USERNAME}"' in json.dumps(r.get("data")) or f"'{CLIP_INSTAGRAM_USERNAME}'" in str(r.get("data")):
            print(f"[composio] using Instagram account {ca} for @{CLIP_INSTAGRAM_USERNAME}")
            return ca
        print(f"[composio] Instagram account {ca} is not @{CLIP_INSTAGRAM_USERNAME}: {str(r)[:300]}")
    raise ComposioError(f"No connected Instagram account is @{CLIP_INSTAGRAM_USERNAME} (checked {ids}). "
                        "Run the 'Connect accounts' workflow with platform instagram. Refusing to post.")


def _account_for(slug: str) -> str | None:
    if slug.startswith("YOUTUBE_"):
        return youtube_account()
    if slug.startswith("INSTAGRAM_"):
        return instagram_account()
    if slug.startswith("TIKTOK_"):
        return env("COMPOSIO_TIKTOK_ACCOUNT_ID", required=False) or None
    return None


def run(slug: str, arguments: dict, *, instant: bool = False, retries: int = 2) -> dict:
    """Execute a Composio tool and return its `data` dict. Raises ComposioError on failure."""
    kwargs = {"user_id": env("COMPOSIO_USER_ID", required=False) or "default",
              "dangerously_skip_version_check": True}
    if instant:
        kwargs["connected_account_id"] = "instant_account"
    elif _account_for(slug):
        kwargs["connected_account_id"] = _account_for(slug)

    last = None
    for attempt in range(retries + 1):
        try:
            res = client().tools.execute(slug, arguments, **kwargs)
        except Exception as e:  # network / SDK errors
            last = str(e)
        else:
            if res.get("successful"):
                return res.get("data") or {}
            last = res.get("error") or "unknown error"
            # don't retry obvious caller errors
            if any(s in str(last) for s in ("400", "invalid", "Invalid", "required")):
                break
        time.sleep(3 * (attempt + 1))
    raise ComposioError(f"{slug} failed: {last}")


def dig(d, *keys, default=None):
    """Safely walk nested dicts/lists: dig(x, 'data', 0, 'id')."""
    cur = d
    for k in keys:
        try:
            cur = cur[k]
        except (KeyError, IndexError, TypeError):
            return default
    return cur
