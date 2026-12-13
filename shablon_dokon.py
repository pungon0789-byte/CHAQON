import logging
import os

from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler

logging.getLogger("httpx").setLevel(logging.WARNING)
ITEMS = [x.strip() for x in os.environ["CONFIG"].splitlines() if x.strip()][:30]
ADMIN = int(os.environ["ADMIN_ID"])


async def start(update: Update, ctx):
    rows = [[B(x[:60], callback_data=str(i))] for i, x in enumerate(ITEMS)]
    await update.message.reply_text(
        f"🛒 Mahsulotni tanlang.\nShikoyat: {os.getenv('REPORT_TO', '')}", reply_markup=K(rows))


async def order(update: Update, ctx):
    q = update.callback_query
    i = int(q.data)
    if i >= len(ITEMS):
        return await q.answer("Ro'yxat yangilangan, /start bosing.")
    u = q.from_user
    who = f"@{u.username}" if u.username else f"{u.full_name} (id {u.id})"
    await ctx.bot.send_message(ADMIN, f"🆕 Buyurtma: {ITEMS[i]}\nXaridor: {who}")
    await q.answer("Buyurtma yuborildi ✅", show_alert=True)


app = Application.builder().token(os.environ["TELEGRAM_TOKEN"]).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(order))
app.run_polling()
