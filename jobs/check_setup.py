"""List your Composio connected accounts so you can copy the ca_... ids of the NEW clip accounts.

Run: python -m jobs.check_setup   (or the "Check setup" workflow)
"""
from ce.composio_client import client
from ce.config import env


def main() -> None:
    uid = env("COMPOSIO_USER_ID", required=False) or "default"
    accts = client().connected_accounts.list(user_ids=[uid])
    items = getattr(accts, "items", accts) or []
    print(f"Connected accounts for user {uid}:")
    for a in items:
        tk = getattr(getattr(a, "toolkit", None), "slug", None) or getattr(a, "toolkit", "?")
        print(f"  {tk:12} {getattr(a, 'id', '?'):30} status={getattr(a, 'status', '?')}")
    try:
        from ce.composio_client import youtube_account
        print("YouTube clip channel ->", youtube_account())
    except Exception as e:
        print("YouTube clip channel -> NOT FOUND:", e)
    try:
        from ce.composio_client import instagram_account
        print("Instagram clip account ->", instagram_account())
    except Exception as e:
        print("Instagram clip account -> NOT FOUND:", e)
    for name in ("COMPOSIO_YOUTUBE_ACCOUNT_ID", "COMPOSIO_INSTAGRAM_ACCOUNT_ID", "COMPOSIO_TIKTOK_ACCOUNT_ID"):
        print(f"{name}: {'set' if env(name, required=False) else 'NOT SET'}")


if __name__ == "__main__":
    main()
