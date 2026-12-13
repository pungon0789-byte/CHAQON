import asyncio
import logging
import os

from telegram import Update
from telegram.ext import Application, CommandHandler

logging.getLogger("httpx").setLevel(logging.WARNING)


async def start(update: Update, ctx):
    await update.message.reply_text(
        f"{os.environ['CONFIG'][:1000]}\n\n/eslat 10 choy ichish (daqiqa)\n"
        f"Shikoyat: {os.getenv('REPORT_TO', '')}")


async def remind(update: Update, ctx):
    try:
        minutes, text = int(ctx.args[0]), " ".join(ctx.args[1:])[:500]
        assert 0 < minutes <= 10080 and text
    except Exception:
        return await update.message.reply_text("Misol: /eslat 10 choy ichish")
    if ctx.user_data.get("n", 0) >= 5:
        return await update.message.reply_text("Ko'pi bilan 5 ta eslatma.")
    ctx.user_data["n"] = ctx.user_data.get("n", 0) + 1

    async def later():
        await asyncio.sleep(minutes * 60)
        ctx.user_data["n"] -= 1
        await update.message.reply_text(f"⏰ {text}")

    ctx.application.create_task(later())
    await update.message.reply_text("Eslataman ✅ (bot qayta ishga tushsa, o'chadi)")


app = Application.builder().token(os.environ["TELEGRAM_TOKEN"]).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("eslat", remind))
app.run_polling()
