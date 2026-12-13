"""Send Composio sign-in links for the Wealth Bytes clip accounts to Telegram.

Run from GitHub: Actions -> Connect accounts -> Run workflow (choose youtube or instagram).
Open the link, sign in with the CLIP account (not Neural Pulse), then run "Check setup".
"""
import os
import time
import sys

from ce import telegram as tg
from ce.composio_client import client

LABELS = {"youtube": "YouTube — pick the Wealth Bytes channel when Google asks",
          "instagram": "Instagram — be logged in as the Wealth Bytes account first",
          "tiktok": "TikTok — log in as the clip account"}


def main(slug: str) -> None:
    user_id = os.environ.get("COMPOSIO_USER_ID") or "default"
    c = client()
    # Neural Pulse already has a connection for this app, so a second one must be allowed explicitly.
    configs = c.auth_configs.list(toolkit_slug=slug)
    items = getattr(configs, "items", None) or []
    if not items:
        raise RuntimeError(f"No Composio auth config for {slug}. Connect it once from the Composio dashboard.")
    req = c.connected_accounts.link(user_id, items[0].id, allow_multiple=True,
                                       alias=f"wealth-bytes-{slug}-{int(time.time())}")
    msg = (f"🔗 <b>Connect {tg.esc(LABELS[slug])}</b>\n{tg.esc(req.redirect_url)}\n\n"
           "Link expires in about 10 minutes. Then run <b>Check setup</b>.")
    print(msg)
    tg.send(msg)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "youtube")
