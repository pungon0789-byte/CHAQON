import logging
import os

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters

logging.getLogger("httpx").setLevel(logging.WARNING)
QUESTIONS = [x.strip() for x in os.environ["CONFIG"].splitlines() if x.strip()][:20]
ADMIN = int(os.environ["ADMIN_ID"])


async def start(update: Update, ctx):
    ctx.user_data["a"] = []
    await update.message.reply_text(
        f"📋 So'rovnoma. Shikoyat: {os.getenv('REPORT_TO', '')}\n\n{QUESTIONS[0]}")


async def answer(update: Update, ctx):
    a = ctx.user_data.get("a")
    if a is None:
        return await update.message.reply_text("/start bosing")
    a.append(update.message.text[:500])
    if len(a) < len(QUESTIONS):
        return await update.message.reply_text(QUESTIONS[len(a)])
    u = update.effective_user
    body = "\n".join(f"{q}\n→ {x}" for q, x in zip(QUESTIONS, a))
    await ctx.bot.send_message(ADMIN, f"Javoblar ({u.full_name}, id {u.id}):\n{body}"[:4000])
    ctx.user_data.clear()
    await update.message.reply_text("Rahmat ✅")


app = Application.builder().token(os.environ["TELEGRAM_TOKEN"]).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, answer))
app.run_polling()
