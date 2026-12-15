# Scout setup (about 25 minutes)

Steps only you can do. Tell me when each is done and I'll do the rest.

## 1. Telegram bot (3 min)
1. In Telegram, message **@BotFather**, send `/newbot`, name it (e.g. "Scout"), pick a username ending in `bot`.
2. Keep the token it gives you. Don't paste it in chat; it goes into secrets in steps 3 and 4.

## 2. Anthropic API key (3 min)
1. At console.anthropic.com create an API key for Scout.
2. Under Limits, set a monthly spend limit (currently **$15** for testing). This is a second safety net on top of Scout's own cap.

## 3. GitHub repo (5 min)
1. Create a **private** repo called `scout` and tell me your username. I'll push the code.
2. Repo Settings > Secrets and variables > Actions. Add:
   - `ANTHROPIC_API_KEY`
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID` (from step 4)
   - `YTDLP_COOKIES` (optional, only if Instagram downloads fail: a cookies.txt export from a throwaway Instagram account, never your main one)
3. In the repo, Settings > Actions > General: tick "Allow GitHub Actions to create and approve pull requests" (for the monthly learning review).
4. Create a fine-grained token (GitHub Settings > Developer settings > Fine-grained tokens): only the `scout` repo, **Contents: read and write**. Keep it for step 4.

## 4. Cloudflare Worker (10 min)
1. Free account at cloudflare.com.
2. I'll run the deploy. You'll be asked to sign in to Cloudflare once in the browser.
3. You'll add three secrets when prompted: the Telegram token, the GitHub token from 3.4, and a random string I generate for the webhook.
4. Message your bot anything. It replies with your chat id. Add it as `TELEGRAM_CHAT_ID` in GitHub and I'll lock the bot to it.

## Costs
- Claude API: about $1 to $2 per idea, hard capped at $14 a month in `config/settings.yaml`.
- GitHub Actions, Cloudflare Worker, Telegram: free at this volume.

## Using it
- Share any reel, link, screenshot or note to the bot. Verdict in about 15 minutes.
- `/list` latest ideas · `/status` what's running · `/budget` spend · `/go 014` take it further · `/kill 014` drop it.
- Sunday morning: weekly scan and digest. 1st of the month: learning pull request for you to review.
- Physical products run in shadow mode until the Phase 2 report and your OK.
