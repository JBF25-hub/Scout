// Telegram webhook -> GitHub repository_dispatch.
// Only your chat is accepted. Messages become "assess" events, slash commands become "command" events.
//
// Secrets (wrangler secret put): TELEGRAM_BOT_TOKEN, TELEGRAM_SECRET, GITHUB_TOKEN
// Vars (wrangler.toml): GITHUB_REPO = "owner/scout", ALLOWED_CHAT_ID = "123456789"

const COMMANDS = ["/go", "/kill", "/list", "/budget", "/status", "/help", "/start", "/ask"];

async function reply(env, chatId, text, replyTo) {
  const body = { chat_id: chatId, text, parse_mode: "HTML" };
  if (replyTo) body.reply_parameters = { message_id: replyTo, allow_sending_without_reply: true };
  await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function dispatch(env, eventType, payload) {
  const res = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/dispatches`, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "user-agent": "scout-bot",
      "content-type": "application/json",
    },
    body: JSON.stringify({ event_type: eventType, client_payload: payload }),
  });
  return res.ok;
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return new Response("ok");
    if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.TELEGRAM_SECRET) {
      return new Response("forbidden", { status: 403 });
    }
    const update = await request.json();
    const msg = update.message || update.channel_post;
    if (!msg) return new Response("ok");
    const chatId = String(msg.chat.id);

    // First contact: tell you your chat id so you can lock the bot to it.
    if (!env.ALLOWED_CHAT_ID) {
      await reply(env, chatId, `Your chat id is <code>${chatId}</code>. Add it as ALLOWED_CHAT_ID.`);
      return new Response("ok");
    }
    if (chatId !== String(env.ALLOWED_CHAT_ID)) return new Response("ok"); // ignore strangers silently

    const text = (msg.text || msg.caption || "").trim();
    const photo = msg.photo ? msg.photo[msg.photo.length - 1].file_id : null;
    const isCommand = COMMANDS.some((c) => text.toLowerCase().startsWith(c));

    // Replying to a verdict with a question (not a new link) is a follow-up about that idea.
    const quoted = msg.reply_to_message && (msg.reply_to_message.text || "");
    const replyId = quoted && /#(\d{3})/.exec(quoted);
    if (!isCommand && replyId && text && !/https?:\/\//.test(text) && !photo) {
      const ok = await dispatch(env, "command", { text: `/ask ${replyId[1]} ${text.slice(0, 1500)}`, message_id: msg.message_id });
      await reply(env, chatId, ok ? "Looking into it. Answer in about a minute." : "Couldn't reach GitHub. Check the GITHUB_TOKEN secret.", msg.message_id);
      return new Response("ok");
    }

    if (isCommand) {
      if (text.toLowerCase().startsWith("/ask")) await reply(env, chatId, "Looking into it. Answer in about a minute.", msg.message_id);
      const ok = await dispatch(env, "command", { text, message_id: msg.message_id });
      if (!ok) await reply(env, chatId, "Couldn't reach GitHub. Check the GITHUB_TOKEN secret.");
      return new Response("ok");
    }
    if (!text && !photo) {
      await reply(env, chatId, "Send a reel link, a screenshot or a short note.", msg.message_id);
      return new Response("ok");
    }
    const ok = await dispatch(env, "assess", {
      text: text.slice(0, 4000),
      photo_file_id: photo,
      message_id: msg.message_id,
      source: "telegram",
    });
    await reply(
      env,
      chatId,
      ok ? "Got it. Verdict in about 15 minutes." : "Couldn't reach GitHub. Check the GITHUB_TOKEN secret.",
      msg.message_id,
    );
    return new Response("ok");
  },
};
