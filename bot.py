import os
import html
import logging
import secrets
from datetime import date

import httpx
from anthropic import AsyncAnthropic
from telegram import (
    Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, KeyboardButtonRequestManagedBot,
    ReplyKeyboardMarkup, ReplyKeyboardRemove,
)
from telegram.error import TelegramError
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ManagedBotUpdatedHandler, ContextTypes, filters,
)

logging.basicConfig(level=logging.INFO)
# httpx loglarida bot tokeni URL ichida ko'rinib qolmasligi uchun
logging.getLogger("httpx").setLevel(logging.WARNING)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY")
OLLAMA_KEY = os.environ.get("OLLAMA_API_KEY")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma4:31b")
client = AsyncAnthropic(api_key=ANTHROPIC_KEY) if ANTHROPIC_KEY else None
MODEL = "claude-haiku-5-5"
DAILY_LIMIT = 20
SYSTEM = "Sen o'zbek tilida javob beradigan qisqa va aniq yordamchisan."

COINS = {
    "btc": "bitcoin",
    "eth": "ethereum",
    "ton": "the-open-network",
    "sol": "solana",
    "bnb": "binancecoin",
}

usage = {}    # user_id -> (sana, soni)
history = {}  # user_id -> oxirgi xabarlar
alerts = []   # {"chat_id", "coin", "target", "above"}


# ---------- Tugmalar ----------
def btn(text, data, style=None):
    return InlineKeyboardButton(text, callback_data=data, style=style)


def asosiy_menyu():
    return InlineKeyboardMarkup([
        [btn("🤖 Bot yaratish", "newbot", "success")],
        [btn("💰 Kripto narxi", "prices", "primary"), btn("🔔 Signallar", "alerts", "primary")],
        [btn("⏰ Eslatma", "remind"), btn("💬 AI savol", "ai")],
    ])


def orqaga():
    return InlineKeyboardMarkup([[btn("⬅️ Orqaga", "home")]])


def narx_menyu():
    keys = [btn(k.upper(), f"price:{k}", "primary") for k in COINS]
    return InlineKeyboardMarkup([keys[:3], keys[3:], [btn("⬅️ Orqaga", "home")]])


SALOM = (
    "👋 <b>AI yordamchi bot</b>\n\n"
    "Savolingizni shunchaki yozing yoki quyidagi bo'limni tanlang."
)


# ---------- Yordamchi funksiyalar ----------
async def get_prices(coin_ids):
    url = "https://api.coingecko.com/api/v3/simple/price"
    params = {"ids": ",".join(coin_ids), "vs_currencies": "usd"}
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get(url, params=params)
            r.raise_for_status()
            data = r.json()
        return {c: data[c]["usd"] for c in coin_ids if c in data}
    except Exception as e:
        logging.warning("Narx xatosi: %s", e)
        return {}


def check_limit(user_id):
    today = date.today()
    d, n = usage.get(user_id, (today, 0))
    if d != today:
        n = 0
    if n >= DAILY_LIMIT:
        return False
    usage[user_id] = (today, n + 1)
    return True


async def narx_matni(key):
    coin = COINS[key]
    prices = await get_prices([coin])
    if coin not in prices:
        return "Narxni olib bo'lmadi, birozdan keyin urinib ko'ring."
    return f"💰 {key.upper()}: <b>${prices[coin]:,.2f}</b>"


def signal_matni(chat_id):
    mine = [a for a in alerts if a["chat_id"] == chat_id]
    if not mine:
        return "Signal yo'q.\n\nQo'shish: <code>/signal btc 100000</code>"
    return "🔔 <b>Signallaringiz</b>\n" + "\n".join(
        f"• {a['coin']} → ${a['target']:,.2f}" for a in mine
    )


def signal_menyu():
    return InlineKeyboardMarkup([
        [btn("🗑 Hammasini o'chirish", "clear", "danger")],
        [btn("⬅️ Orqaga", "home")],
    ])


# ---------- Bot yaratish (Managed Bots) ----------
async def bot_yaratish_taklifi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type != "private":
        await update.effective_message.reply_text("Bu funksiya faqat shaxsiy chatda ishlaydi.")
        return
    if not context.bot.bot.can_manage_bots:
        await update.effective_message.reply_text(
            "Bot yaratish yoqilmagan. Bot egasi @BotFather mini ilovasida "
            "Bot Management Mode ni yoqib, botni qayta ishga tushirishi kerak."
        )
        return
    request = KeyboardButtonRequestManagedBot(
        request_id=1,
        suggested_name="Mening botim",
        suggested_username=f"my_{secrets.token_hex(3)}_bot",
    )
    keyboard = ReplyKeyboardMarkup(
        [[KeyboardButton("➕ Yangi bot yaratish", request_managed_bot=request, style="success")]],
        resize_keyboard=True, one_time_keyboard=True,
    )
    await update.effective_message.reply_text(
        "Pastdagi tugmani bosing, bot nomi va username'ini tanlang.\n\n"
        "ℹ️ Yaratilgan bot sizniki bo'ladi, lekin ushbu bot ham uni boshqara oladi "
        "(tokenini olishi mumkin).",
        reply_markup=keyboard,
    )


async def bot_yaratildi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    info = update.managed_bot
    try:
        token = await context.bot.get_managed_bot_token(user_id=info.bot.id)
        # Token faqat bot egasining shaxsiy chatiga yuboriladi; saqlanmaydi
        await context.bot.send_message(
            info.user.id,
            f"✅ <b>@{html.escape(info.bot.username)}</b> tayyor!\n\n"
            f"Token (bosib ko'ring):\n<tg-spoiler><code>{token}</code></tg-spoiler>\n\n"
            "⚠️ Tokenni hech kimga bermang.",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
    except TelegramError as e:
        logging.error("Token olish/yuborish xatosi: %s", e)


# ---------- Buyruqlar ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        SALOM, parse_mode="HTML", reply_markup=asosiy_menyu()
    )


async def eslat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        minutes = int(context.args[0])
        if not 1 <= minutes <= 10080:
            raise ValueError
    except (IndexError, ValueError):
        await update.effective_message.reply_text(
            "Format: /eslat 30 suv ichish (daqiqa 1 dan 10080 gacha)"
        )
        return
    text = " ".join(context.args[1:]) or "Eslatma"
    context.job_queue.run_once(
        eslat_yuborish, minutes * 60,
        chat_id=update.effective_chat.id, data=text,
    )
    await update.effective_message.reply_text(f"✅ {minutes} daqiqadan keyin eslataman: {text}")


async def eslat_yuborish(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    await context.bot.send_message(job.chat_id, f"⏰ Eslatma: {job.data}")


async def narx(update: Update, context: ContextTypes.DEFAULT_TYPE):
    key = context.args[0].lower() if context.args else None
    if key not in COINS:
        await update.effective_message.reply_text("Valyutani tanlang:", reply_markup=narx_menyu())
        return
    await update.effective_message.reply_text(
        await narx_matni(key), parse_mode="HTML", reply_markup=narx_menyu()
    )


async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        key = context.args[0].lower()
        target = float(context.args[1].replace(",", ""))
        coin = COINS[key]
    except (IndexError, ValueError, KeyError):
        await update.effective_message.reply_text("Format: /signal btc 100000")
        return
    prices = await get_prices([coin])
    if coin not in prices:
        await update.effective_message.reply_text("Narxni olib bo'lmadi, keyinroq urinib ko'ring.")
        return
    alerts.append({
        "chat_id": update.effective_chat.id,
        "coin": coin,
        "target": target,
        "above": target > prices[coin],
    })
    await update.effective_message.reply_text(
        f"🔔 {key.upper()} ${target:,.2f} ga yetsa xabar beraman.\n"
        f"Hozirgi narx: ${prices[coin]:,.2f}"
    )


async def signallar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        signal_matni(update.effective_chat.id), parse_mode="HTML", reply_markup=signal_menyu()
    )


def signallarni_ochir(chat_id):
    alerts[:] = [a for a in alerts if a["chat_id"] != chat_id]


async def tozala(update: Update, context: ContextTypes.DEFAULT_TYPE):
    signallarni_ochir(update.effective_chat.id)
    await update.effective_message.reply_text("🗑 Signallar o'chirildi.")


async def tekshir_signallar(context: ContextTypes.DEFAULT_TYPE):
    if not alerts:
        return
    prices = await get_prices(list({a["coin"] for a in alerts}))
    for a in alerts[:]:
        p = prices.get(a["coin"])
        if p is None:
            continue
        if (a["above"] and p >= a["target"]) or (not a["above"] and p <= a["target"]):
            try:
                await context.bot.send_message(
                    a["chat_id"],
                    f"🔔 {a['coin']} narxi ${p:,.2f} ga yetdi (maqsad: ${a['target']:,.2f})",
                )
            except TelegramError as e:
                logging.warning("Signal yuborilmadi: %s", e)
            if a in alerts:
                alerts.remove(a)


# ---------- Inline tugmalar ----------
async def tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    chat_id = update.effective_chat.id

    if data == "newbot":
        await bot_yaratish_taklifi(update, context)
        return

    if data == "home":
        text, markup = SALOM, asosiy_menyu()
    elif data == "prices":
        text, markup = "Valyutani tanlang:", narx_menyu()
    elif data.startswith("price:") and data[6:] in COINS:
        text, markup = await narx_matni(data[6:]), narx_menyu()
    elif data == "alerts":
        text, markup = signal_matni(chat_id), signal_menyu()
    elif data == "clear":
        signallarni_ochir(chat_id)
        text, markup = "🗑 Signallar o'chirildi.", orqaga()
    elif data == "remind":
        text, markup = "⏰ Yozing: <code>/eslat 30 suv ichish</code>", orqaga()
    elif data == "ai":
        text, markup = "💬 Savolingizni yozib yuboring.", orqaga()
    else:
        return

    try:
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    except TelegramError as e:
        # masalan, narx o'zgarmagan bo'lsa "message is not modified"
        logging.info("Xabar yangilanmadi: %s", e)


# ---------- AI javob ----------
async def claude_javob(messages):
    resp = await client.messages.create(
        model=MODEL, max_tokens=600, system=SYSTEM, messages=messages,
    )
    return "".join(b.text for b in resp.content if b.type == "text")


async def ollama_javob(messages):
    async with httpx.AsyncClient(timeout=60) as http:
        r = await http.post(
            "https://ollama.com/api/chat",
            headers={"Authorization": f"Bearer {OLLAMA_KEY}"},
            json={
                "model": OLLAMA_MODEL,
                "messages": [{"role": "system", "content": SYSTEM}] + messages,
                "stream": False,
            },
        )
        r.raise_for_status()
        return r.json()["message"]["content"]


async def javob_ol(messages):
    """Avval Claude, xato bo'lsa Ollama."""
    if client:
        try:
            return await claude_javob(messages)
        except Exception as e:
            logging.warning("Claude xatosi: %s", e)
    if OLLAMA_KEY:
        return await ollama_javob(messages)
    raise RuntimeError("Hech bir AI kalit ishlamadi")


async def ai_javob(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    msg = update.effective_message
    if not check_limit(uid):
        await msg.reply_text(f"Bugungi limit ({DAILY_LIMIT} ta so'rov) tugadi. Ertaga davom eting.")
        return
    hist = history.setdefault(uid, [])
    hist.append({"role": "user", "content": msg.text})
    del hist[:-9]
    await context.bot.send_chat_action(update.effective_chat.id, "typing")
    try:
        text = await javob_ol(hist)
        if not text:
            raise RuntimeError("Bo'sh javob")
    except Exception as e:
        logging.error("AI xatosi: %s", e)
        hist.pop()
        day, n = usage[uid]
        usage[uid] = (day, n - 1)  # muvaffaqiyatsiz so'rov limitdan olinmaydi
        await msg.reply_text("Xatolik yuz berdi, keyinroq urinib ko'ring.")
        return
    hist.append({"role": "assistant", "content": text})
    for i in range(0, len(text), 4000):
        await msg.reply_text(text[i:i + 4000])


async def sozlash(app: Application):
    await app.bot.set_my_commands([
        BotCommand("start", "Asosiy menyu"),
        BotCommand("newbot", "Yangi bot yaratish"),
        BotCommand("narx", "Kripto narxi"),
        BotCommand("signal", "Narx signali"),
        BotCommand("signallar", "Signallar ro'yxati"),
        BotCommand("eslat", "Eslatma qo'yish"),
        BotCommand("tozala", "Signallarni o'chirish"),
    ])


def main():
    app = Application.builder().token(BOT_TOKEN).post_init(sozlash).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newbot", bot_yaratish_taklifi))
    app.add_handler(CommandHandler("eslat", eslat))
    app.add_handler(CommandHandler("narx", narx))
    app.add_handler(CommandHandler("signal", signal))
    app.add_handler(CommandHandler("signallar", signallar))
    app.add_handler(CommandHandler("tozala", tozala))
    app.add_handler(CallbackQueryHandler(tugma))
    app.add_handler(ManagedBotUpdatedHandler(bot_yaratildi))
    app.add_handler(MessageHandler(
        filters.UpdateType.MESSAGE & filters.TEXT & ~filters.COMMAND, ai_javob
    ))
    app.job_queue.run_repeating(tekshir_signallar, interval=60, first=10)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
