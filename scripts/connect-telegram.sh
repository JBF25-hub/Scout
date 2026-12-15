#!/usr/bin/env bash
# Points Telegram at the deployed bot. Run after deploy-bot.sh.
set -uo pipefail
cd "$(dirname "$0")/../worker"
URL="https://scout-bot.buytosellf.workers.dev"

read -rsp "Paste your Telegram bot token, then press Enter: " BOT; echo
BOT=$(printf '%s' "$BOT" | tr -d '[:space:]')
SECRET=$(openssl rand -hex 24)

echo "Checking the token with Telegram..."
curl -sS "https://api.telegram.org/bot${BOT}/getMe"; echo

printf '%s' "$BOT"    | npx --yes wrangler@4 secret put TELEGRAM_BOT_TOKEN >/dev/null && echo "Saved bot token"
printf '%s' "$SECRET" | npx --yes wrangler@4 secret put TELEGRAM_SECRET    >/dev/null && echo "Saved webhook secret"

echo "Connecting Telegram to $URL ..."
curl -sS "https://api.telegram.org/bot${BOT}/setWebhook" \
  --data-urlencode "url=${URL}" \
  --data-urlencode "secret_token=${SECRET}" \
  --data-urlencode 'allowed_updates=["message"]'; echo
echo "If both lines above say \"ok\":true, message your bot now."
