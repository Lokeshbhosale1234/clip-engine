# Clip Engine

Turns long videos from Content Rewards clipping campaigns into vertical, captioned clips,
asks you on Telegram before anything posts, posts to your **clip accounts** (not Neural Pulse),
and sends you the links to submit on Content Rewards.

Campaigns set up: **TJR $100K** and **BOXABL**. Add more in `config.yaml`.

## How it works

1. **Find clips** (every 6 h): checks each campaign's YouTube sources for new videos, reads the
   transcript, Claude picks 4 moments (20–58 s), and each one becomes a 9:16 clip with a blurred
   background, a hook title and word-by-word captions. Every clip goes to Telegram with ✅ Post / ❌ Skip.
2. **Process** (every 10 min): reads your taps, posts approved clips to YouTube Shorts + Instagram
   Reels (max 3 a day, 90 min apart), then messages you the links. **Submit them on Content Rewards
   within 30 minutes.**

TikTok: unaudited apps can only make drafts, so with `tiktok` enabled the clip lands in your TikTok
inbox and you publish it from the app.

## Setup

1. **Clip accounts**: create the YouTube channel, Instagram (switch to Creator) and TikTok accounts.
2. **Composio**: connect them as *extra* accounts. Run the **Check setup** workflow to list the
   `ca_...` ids.
3. **Secrets** (Settings → Secrets and variables → Actions). Reuse the neural-pulse values for the
   first five:
   - `COMPOSIO_API_KEY`, `COMPOSIO_USER_ID`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`,
     `CLAUDE_CODE_OAUTH_TOKEN`
   - `COMPOSIO_YOUTUBE_ACCOUNT_ID`, `COMPOSIO_INSTAGRAM_ACCOUNT_ID` (and `COMPOSIO_TIKTOK_ACCOUNT_ID`):
     the **new** accounts. Posting is refused while these are missing, so nothing can go to Neural Pulse.
   - `YT_COOKIES` (only if runs fail with "Sign in to confirm you're not a bot"): a cookies.txt
     export from a throwaway YouTube login.
   - Tip: a separate Telegram bot for clips keeps it apart from Neural Pulse.
4. **Join the campaigns** on Content Rewards, read the hidden rules, and update `required_tags`
   in `config.yaml`. For BOXABL, paste its pre-approved video links into `sources`.
5. Run **Find clips** by hand once. When it works, uncomment the `schedule:` lines in
   `.github/workflows/find.yml` and `process.yml`.

## Telegram commands
`/status` · `/pause` · `/resume`

## Tests
`python -m pytest -q tests` (offline: transcript parsing, moment checks, captions, a real ffmpeg render).
