#!/usr/bin/env bash
# Deploys the Telegram bot to Cloudflare and connects it to Telegram.
# You paste the two tokens here; they are never shown on screen or saved in a file.
set -euo pipefail
cd "$(dirname "$0")/../worker"

echo "1/4  Checking Cloudflare sign-in"
npx --yes wrangler@4 whoami >/dev/null 2>&1 || npx --yes wrangler@4 login

read -rsp "2/4  Paste your Telegram bot token, then press Enter: " BOT; echo
read -rsp "     Paste your GitHub access token (github_pat_...), then press Enter: " GH; echo
SECRET=$(openssl rand -hex 24)
[ -n "$BOT" ] && [ -n "$GH" ] || { echo "A token was empty. Run the script again."; exit 1; }

echo "3/4  Deploying the bot"
script -q /tmp/scout-deploy.log npx --yes wrangler@4 deploy
URL=$(tr -d '\r' < /tmp/scout-deploy.log | grep -Eo 'https://[a-zA-Z0-9.-]+\.workers\.dev' | head -1)
rm -f /tmp/scout-deploy.log
[ -n "$URL" ] || { echo "Deploy did not finish. If it asked for a workers.dev name, run the script again and answer yes."; exit 1; }
printf '%s' "$BOT"    | npx --yes wrangler@4 secret put TELEGRAM_BOT_TOKEN
printf '%s' "$GH"     | npx --yes wrangler@4 secret put GITHUB_TOKEN
printf '%s' "$SECRET" | npx --yes wrangler@4 secret put TELEGRAM_SECRET

echo "4/4  Connecting Telegram to $URL"
curl -s "https://api.telegram.org/bot${BOT}/setWebhook" \
  --data-urlencode "url=${URL}" \
  --data-urlencode "secret_token=${SECRET}" \
  --data-urlencode 'allowed_updates=["message"]'
echo
echo "Done. Now send any message to your bot in Telegram."
