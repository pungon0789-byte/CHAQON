import os
import logging
from datetime import date

import httpx
from anthropic import AsyncAnthropic
from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ContextTypes, filters,
)

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY")
OLLAMA_KEY = os.environ.get("OLLAMA_API_KEY")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma4:31b")
client = AsyncAnthropic(api_key=ANTHROPIC_KEY) if ANTHROPIC_KEY else None
MODEL = "claude-haiku-5-5"
DAILY_LIMIT = 20  # har bir foydalanuvchiga kuniga AI so'rovlar soni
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


# ---------- Buyruqlar ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Salom! Men AI yordamchi botman.\n\n"
        "💬 Menga istalgan savolni yozing, javob beraman.\n"
        "⏰ /eslat 30 suv ichish — 30 daqiqadan keyin eslataman\n"
        "💰 /narx btc — kripto narxi (btc, eth, ton, sol, bnb)\n"
        "🔔 /signal btc 100000 — narx shu darajaga yetsa xabar beraman\n"
        "📋 /signallar — signallar ro'yxati\n"
        "🗑 /tozala — signallarni o'chirish"
    )


async def eslat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        minutes = int(context.args[0])
        text = " ".join(context.args[1:]) or "Eslatma"
        assert 1 <= minutes <= 10080
    except Exception:
        await update.message.reply_text("Format: /eslat 30 suv ichish (daqiqa 1 dan 10080 gacha)")
        return
    context.job_queue.run_once(
        eslat_yuborish, minutes * 60,
        chat_id=update.effective_chat.id, data=text,
    )
    await update.message.reply_text(f"✅ {minutes} daqiqadan keyin eslataman: {text}")


async def eslat_yuborish(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    await context.bot.send_message(job.chat_id, f"⏰ Eslatma: {job.data}")


async def narx(update: Update, context: ContextTypes.DEFAULT_TYPE):
    key = (context.args[0].lower() if context.args else "btc")
    coin = COINS.get(key)
    if not coin:
        await update.message.reply_text("Mavjud: " + ", ".join(COINS))
        return
    prices = await get_prices([coin])
    if coin not in prices:
        await update.message.reply_text("Narxni olib bo'lmadi, birozdan keyin urinib ko'ring.")
        return
    await update.message.reply_text(f"💰 {key.upper()}: ${prices[coin]:,.2f}")


async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        key = context.args[0].lower()
        target = float(context.args[1])
        coin = COINS[key]
    except Exception:
        await update.message.reply_text("Format: /signal btc 100000")
        return
    prices = await get_prices([coin])
    if coin not in prices:
        await update.message.reply_text("Narxni olib bo'lmadi, keyinroq urinib ko'ring.")
        return
    alerts.append({
        "chat_id": update.effective_chat.id,
        "coin": coin,
        "target": target,
        "above": target > prices[coin],
    })
    await update.message.reply_text(
        f"🔔 {key.upper()} ${target:,.2f} ga yetsa xabar beraman.\n"
        f"Hozirgi narx: ${prices[coin]:,.2f}"
    )


async def signallar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mine = [a for a in alerts if a["chat_id"] == update.effective_chat.id]
    if not mine:
        await update.message.reply_text("Signal yo'q.")
        return
    lines = [f"• {a['coin']} → ${a['target']:,.2f}" for a in mine]
    await update.message.reply_text("\n".join(lines))


async def tozala(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    alerts[:] = [a for a in alerts if a["chat_id"] != chat_id]
    await update.message.reply_text("🗑 Signallar o'chirildi.")


async def tekshir_signallar(context: ContextTypes.DEFAULT_TYPE):
    if not alerts:
        return
    prices = await get_prices(list({a["coin"] for a in alerts}))
    for a in alerts[:]:
        p = prices.get(a["coin"])
        if p is None:
            continue
        if (a["above"] and p >= a["target"]) or (not a["above"] and p <= a["target"]):
            await context.bot.send_message(
                a["chat_id"],
                f"🔔 {a['coin']} narxi ${p:,.2f} ga yetdi (maqsad: ${a['target']:,.2f})",
            )
            alerts.remove(a)


# ---------- AI javob ----------
async def claude_javob(messages):
    resp = await client.messages.create(
        model=MODEL, max_tokens=600, system=SYSTEM, messages=messages,
    )
    return resp.content[0].text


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
    if not check_limit(uid):
        await update.message.reply_text(f"Bugungi limit ({DAILY_LIMIT} ta so'rov) tugadi. Ertaga davom eting.")
        return
    hist = history.setdefault(uid, [])
    hist.append({"role": "user", "content": update.message.text})
    del hist[:-10]  # faqat oxirgi 10 xabar
    await context.bot.send_chat_action(update.effective_chat.id, "typing")
    try:
        text = await javob_ol(hist)
    except Exception as e:
        logging.error("AI xatosi: %s", e)
        hist.pop()
        await update.message.reply_text("Xatolik yuz berdi, keyinroq urinib ko'ring.")
        return
    hist.append({"role": "assistant", "content": text})
    await update.message.reply_text(text)


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("eslat", eslat))
    app.add_handler(CommandHandler("narx", narx))
    app.add_handler(CommandHandler("signal", signal))
    app.add_handler(CommandHandler("signallar", signallar))
    app.add_handler(CommandHandler("tozala", tozala))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, ai_javob))
    app.job_queue.run_repeating(tekshir_signallar, interval=60, first=10)
    app.run_polling()


if __name__ == "__main__":
    main()
