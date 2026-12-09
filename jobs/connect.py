"""Send Composio sign-in links for the Wealth Bytes clip accounts to Telegram.

Run from GitHub: Actions -> Connect accounts -> Run workflow (choose youtube or instagram).
Open the link, sign in with the CLIP account (not Neural Pulse), then run "Check setup".
"""
import os
import sys

from ce import telegram as tg
from ce.composio_client import client

LABELS = {"youtube": "YouTube — pick the Wealth Bytes channel when Google asks",
          "instagram": "Instagram — be logged in as the Wealth Bytes account first",
          "tiktok": "TikTok — log in as the clip account"}


def main(slug: str) -> None:
    user_id = os.environ.get("COMPOSIO_USER_ID") or "default"
    c = client()
    try:
        req = c.toolkits.authorize(user_id=user_id, toolkit=slug)  # public SDK call; finds or creates the auth config
    except Exception as e:
        print("toolkits.authorize failed, trying the older call:", e)
        auth_config_id = c.toolkits._get_auth_config_id(toolkit=slug)
        req = c.connected_accounts.link(user_id, auth_config_id)
    msg = (f"🔗 <b>Connect {tg.esc(LABELS[slug])}</b>\n{tg.esc(req.redirect_url)}\n\n"
           "Link expires in about 10 minutes. Then run <b>Check setup</b>.")
    print(msg)
    tg.send(msg)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "youtube")
