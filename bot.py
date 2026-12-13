"""Ko'p foydalanuvchili bot yasovchi bot."""
import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import secrets as random
import time
from datetime import date
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K, LabeledPrice, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, PreCheckoutQueryHandler, filters)

import core

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

TOKEN = os.environ["TELEGRAM_TOKEN"]
OWNER = int(os.environ["OWNER_ID"])
OWN_GITHUB = os.environ["GITHUB_TOKEN"]
OWN_RAILWAY = os.environ["RAILWAY_TOKEN"]
OWN_CLAUDE = os.environ["ANTHROPIC_API_KEY"]
WORKSPACE = os.getenv("RAILWAY_WORKSPACE_ID")
DAILY = int(os.getenv("DAILY_LIMIT", "5"))
MAX_SHARED = int(os.getenv("MAX_SHARED", "20"))
BUDGET = float(os.getenv("MONTH_BUDGET", "10"))     # sizning kalitingiz, oyiga $
USER_BUDGET = float(os.getenv("USER_BUDGET", "1"))  # bitta foydalanuvchiga, oyiga $
FERNET = Fernet(base64.urlsafe_b64encode(hashlib.sha256(os.environ["ENC_KEY"].encode()).digest()))
FILE = Path(os.getenv("DATA_DIR", ".")) / "users.json"
HERE = Path(__file__).parent
PRICE = int(os.getenv("STARS_PRICE", "250"))  # oylik obuna, Telegram Stars
MONTH = 30 * 24 * 3600
GRACE = 24 * 3600  # to'lov kechiksa, bot o'chirilishidan oldingi muhlat

TEMPLATES = {
    "dokon": ("🛒 Do'kon", "Har qatorga bitta mahsulot: Olma - 15000 so'm"),
    "sorovnoma": ("📋 So'rovnoma", "Har qatorga bitta savol"),
    "eslatma": ("⏰ Eslatma", "Botning salomlashish matni"),
}

users = json.loads(FILE.read_text()) if FILE.exists() else {}
locks = {}
bot_name = ""


def save():
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, ensure_ascii=False))
    tmp.replace(FILE)


def user(uid):
    return users.setdefault(str(uid), {"ok": False, "banned": False, "strikes": 0,
                                       "keys": {}, "day": "", "count": 0})


def lock(uid):
    return locks.setdefault(str(uid), asyncio.Lock())


def enc(text):
    return FERNET.encrypt(text.encode()).decode()


def dec(text):
    return FERNET.decrypt(text.encode()).decode()


def keys(uid, p):
    """(github, railway, workspace): shablon -> egasiniki, erkin -> foydalanuvchiniki."""
    if p["mode"] == "shablon":
        return OWN_GITHUB, OWN_RAILWAY, WORKSPACE
    k = user(uid)["keys"]
    if "github" not in k or "railway" not in k:
        raise RuntimeError("Avval /ulash github TOKEN va /ulash railway TOKEN")
    return dec(k["github"]), dec(k["railway"]), None


def claude_key(uid):
    k = user(uid)["keys"].get("claude")
    return dec(k) if k else OWN_CLAUDE


def spend(uid):
    u = user(uid)
    if u["day"] != str(date.today()):
        u.update(day=str(date.today()), count=0)
    if uid != OWNER and u["count"] >= DAILY:
        raise RuntimeError(f"Kunlik limit ({DAILY}) tugadi, ertaga urinib ko'ring.")
    u["count"] += 1
    save()


# ---------- Xarajat ----------
def month_cost(u):
    """Shu oyda sizning Claude kalitingizdan sarflangan $."""
    return u.get("cost", 0) if u.get("month") == str(date.today())[:7] else 0


def total_cost():
    return sum(month_cost(u) for u in users.values())


def check_budget(uid):
    if "claude" in user(uid)["keys"]:
        return  # o'z kaliti bilan ishlayapti
    if total_cost() >= BUDGET:
        raise RuntimeError("Xizmatning oylik AI budjeti tugadi. /ulash claude KALIT")
    if uid != OWNER and month_cost(user(uid)) >= USER_BUDGET:
        raise RuntimeError("Oylik limitingiz tugadi. /ulash claude KALIT")


def meter(ctx, uid):
    def add(usd):
        u = user(uid)
        if "claude" in u["keys"]:
            return
        before = total_cost()
        u["cost"] = month_cost(u) + usd
        u["month"] = str(date.today())[:7]
        save()
        if before < BUDGET * 0.8 <= total_cost():
            ctx.application.create_task(ctx.bot.send_message(
                OWNER, f"⚠️ Oylik budjetning 80% sarflandi: ${total_cost():.2f} / ${BUDGET:g}"))
    return add


async def usage(update, ctx, uid, arg):
    text = f"Shu oy: ${month_cost(user(uid)):.3f} / ${USER_BUDGET:g}"
    if uid == OWNER:
        running = sum(1 for o in users.values() if "service" in o.get("project", {})
                      and o["project"]["mode"] == "shablon")
        text = (f"Claude (shu oy, taxminiy): ${total_cost():.2f} / ${BUDGET:g}\n"
                f"Serveringizdagi botlar: {running} / {MAX_SHARED}\n"
                "Aniq hisob: platform.claude.com va Railway Usage")
    await update.message.reply_text(text)


def buttons(*row):
    return K([[B(t, callback_data=d) for t, d in row]])


# ---------- Obuna ----------
def active(uid, grace=0):
    return uid == OWNER or user(uid).get("sub_until", 0) + grace > time.time()


def need_sub(uid):
    if not active(uid):
        raise RuntimeError("Bu amal uchun oylik obuna kerak: /obuna")


async def subscribe(update, ctx, uid, arg):
    if active(uid):
        until = user(uid).get("sub_until")
        text = f"Obuna faol: {date.fromtimestamp(until)} gacha." if until else "Siz adminsiz."
        return await update.message.reply_text(text)
    link = await ctx.bot.create_invoice_link(
        title="Oylik obuna", description="Bot yasash va ishga tushirish, 30 kun",
        payload="sub", currency="XTR", prices=[LabeledPrice("30 kun", PRICE)],
        subscription_period=MONTH)
    await update.message.reply_text(
        f"Narxi: {PRICE} ⭐ / oy, har oy avtomatik yechiladi. Shartlar: /terms",
        reply_markup=K([[B("⭐ Obuna bo'lish", url=link)]]))


async def precheckout(update, ctx):
    q = update.pre_checkout_query
    u = user(q.from_user.id)
    ok = (q.invoice_payload == "sub" and q.currency == "XTR" and q.total_amount == PRICE
          and u["ok"] and not u["banned"] and not active(q.from_user.id))
    await q.answer(ok=ok, error_message=None if ok else "To'lov qabul qilinmadi. /obuna")


async def paid(update, ctx):
    sp = update.message.successful_payment
    uid = update.effective_user.id
    u = user(uid)
    if sp.telegram_payment_charge_id in u.setdefault("charges", []):
        return
    end = sp.subscription_expiration_date
    u["sub_until"] = end.timestamp() if end else time.time() + MONTH
    u["charges"].append(sp.telegram_payment_charge_id)
    save()
    await update.message.reply_text(f"✅ Obuna faol: {date.fromtimestamp(u['sub_until'])} gacha.")
    await ctx.bot.send_message(OWNER, f"💰 {uid}: {sp.total_amount} ⭐")


async def cancel_sub(ctx, uid):
    """Keyingi oylarda pul yechilmasligi uchun."""
    charges = user(uid).get("charges")
    if charges:
        await ctx.bot.edit_user_star_subscription(uid, charges[-1], True)


async def cancel(update, ctx, uid, arg):
    if not user(uid).get("charges"):
        raise RuntimeError("Sizda obuna yo'q.")
    await cancel_sub(ctx, uid)
    await update.message.reply_text("Avtomatik to'lov to'xtatildi. Muddat oxirigacha ishlaydi.")


async def terms(update, ctx, uid, arg):
    await update.message.reply_text(
        f"Obuna {PRICE} ⭐ / 30 kun, /bekor bilan to'xtatiladi. Muddat tugagach, serverimizdagi "
        "shablon bot 1 kundan keyin o'chiriladi. Qoidalarni buzgan foydalanuvchi bloklanadi. "
        "Pul qaytarish bo'yicha: /paysupport\n\nQoidalar:\n" + core.RULES)


async def paysupport(update, ctx, uid, arg):
    if not arg:
        return await update.message.reply_text("Muammoni yozing: /paysupport matn")
    spend_key = user(uid)
    if spend_key.get("support") == str(date.today()) and uid != OWNER:
        return await update.message.reply_text("Bugungi murojaatingiz qabul qilingan.")
    spend_key["support"] = str(date.today())
    save()
    await ctx.bot.send_message(OWNER, f"💳 To'lov murojaati ({uid}): {arg[:1000]}\n/refund {uid}")
    await update.message.reply_text("Qabul qilindi, javob beramiz.")


async def expire_once(bot):
    """Obunasi tugaganlarning serverimizdagi botini o'chiradi."""
    for key in list(users):
        uid = int(key)
        async with lock(uid):
            p = user(uid).get("project", {})
            if p.get("mode") != "shablon" or "service" not in p or active(uid, GRACE):
                continue
            try:
                await remove_bot(uid)
                await bot.send_message(uid, "⏹ Obuna tugadi, botingiz o'chirildi. /obuna")
            except Exception:
                logging.exception("Obuna tugaganni o'chirib bo'lmadi: %s", uid)


async def expiry_loop(bot):
    while True:
        await expire_once(bot)
        await asyncio.sleep(3600)


# ---------- Bloklash ----------
async def remove_bot(uid):
    """Foydalanuvchining ishlab turgan botini o'chiradi."""
    p = user(uid).get("project")
    if not p or "service" not in p:
        return
    await core.delete_service(keys(uid, p)[1], p["service"])
    p.pop("service")
    p.pop("deployment", None)
    p["approved"] = False
    save()


async def ban(ctx, uid, reason):
    if uid == OWNER:
        return
    user(uid)["banned"] = True
    save()
    note = ""
    try:
        await cancel_sub(ctx, uid)
    except Exception as e:
        note = f"\n⚠️ Obunani to'xtatib bo'lmadi: {e}"
    async with lock(uid):
        try:
            await remove_bot(uid)
        except Exception as e:
            note += f"\n⚠️ Botini o'chirib bo'lmadi, qo'lda tekshiring: {e}"
    await ctx.bot.send_message(OWNER, f"🚫 {uid} bloklandi: {reason}{note}"[:4000])
    try:
        await ctx.bot.send_message(uid, f"🚫 Siz bloklandingiz. Sabab: {reason}"[:4000])
    except Exception:
        pass


async def check(ctx, uid, text):
    """AI tekshiruvi. 3 marta rad etilsa bloklanadi."""
    ok, reason = await core.moderate(claude_key(uid), text, meter(ctx, uid))
    if ok or uid == OWNER:
        return ok, reason
    u = user(uid)
    u["strikes"] += 1
    save()
    await ctx.bot.send_message(uid, f"❌ Rad etildi: {reason}\nOgohlantirish {u['strikes']}/3"[:4000])
    await ctx.bot.send_message(OWNER, f"⚠️ {uid} rad etildi: {reason}"[:4000],
                               reply_markup=buttons(("🚫 Bloklash", f"ban:{uid}")))
    if u["strikes"] >= 3:
        # qulf ichidan chaqiriladi, shuning uchun alohida task
        ctx.application.create_task(ban(ctx, uid, "qoidalar 3 marta buzildi"))
    return False, reason


# ---------- Buyruqlar ----------
async def start(update, ctx, uid, arg):
    if not user(uid)["ok"]:
        return await update.message.reply_text(
            "Qoidalar:\n" + core.RULES + "\n\nBuzilsa, akkauntingiz bu botda bloklanadi va "
            "botingiz o'chiriladi.", reply_markup=buttons(("✅ Roziman", "agree")))
    await update.message.reply_text(
        "Tayyor shablon (bizning serverda, tasdiqlash bilan):\n/shablon\n\n"
        "Erkin bot (o'z GitHub va Railway'ingizda):\n/ulash github TOKEN\n"
        "/ulash railway TOKEN\n/ulash claude KALIT (ixtiyoriy)\n/yangi tavsif\n"
        "/env NOM=qiymat\n/tuzat nima qilish kerak\n\n/obuna /bekor /terms /sarf /holat /log /stop /shikoyat")


def must_be_free(uid):
    if "service" in user(uid).get("project", {}):
        raise RuntimeError("Sizda ishlab turgan bot bor. Avval /stop")


async def template(update, ctx, uid, arg):
    must_be_free(uid)
    await update.message.reply_text("Shablonni tanlang:", reply_markup=K(
        [[B(title, callback_data=f"tpl:{k}")] for k, (title, _) in TEMPLATES.items()]))


async def set_token(update, ctx, uid, arg):
    p = user(uid).get("project")
    if not p or p["mode"] != "shablon":
        raise RuntimeError("Avval /shablon")
    async with httpx.AsyncClient(timeout=30) as c:
        r = (await c.get(f"https://api.telegram.org/bot{arg}/getMe")).json() if arg else {}
    if not r.get("ok") or arg == TOKEN:
        raise RuntimeError("Token noto'g'ri. @BotFather bergan tokenni yuboring.")
    taken = any(o.get("project", {}).get("bot_id") == r["result"]["id"]
                for i, o in users.items() if i != str(uid))
    if taken:
        raise RuntimeError("Bu bot boshqa foydalanuvchida ulangan.")
    p.update(bot_id=r["result"]["id"], username=r["result"]["username"],
             env={"TELEGRAM_TOKEN": enc(arg)}, approved=False, rev=random.token_hex(4))
    save()
    await ctx.bot.send_message(uid, f"✅ @{p['username']} ulandi. Endi /matn yuboring.")


async def set_text(update, ctx, uid, arg):
    p = user(uid).get("project")
    if not p or p["mode"] != "shablon" or "bot_id" not in p:
        raise RuntimeError("Avval /shablon, keyin /token")
    if not arg or len(arg) > 2000:
        raise RuntimeError("Matn 1 dan 2000 belgigacha bo'lsin: /matn ...")
    need_sub(uid)
    check_budget(uid)
    spend(uid)
    ok, _ = await check(ctx, uid, f"Shablon: {p['template']}\n{arg}")
    if not ok:
        return
    p.update(config=arg, approved=False, rev=random.token_hex(4))
    save()
    await ctx.bot.send_message(
        OWNER, f"Tasdiqlash: foydalanuvchi {uid}, @{p['username']}, {p['template']}\n\n{arg}",
        reply_markup=buttons(("✅", f"ok:{uid}:{p['rev']}"), ("❌", f"no:{uid}:{p['rev']}")))
    await update.message.reply_text("📨 Tasdiqlashga yuborildi.")


async def connect(update, ctx, uid, arg):
    name, _, value = arg.partition(" ")
    if name not in ("github", "railway", "claude") or not value.strip():
        raise RuntimeError("Format: /ulash github|railway|claude TOKEN")
    must_be_free(uid)
    user(uid)["keys"][name] = enc(value.strip())
    save()
    await ctx.bot.send_message(uid, f"✅ {name} ulandi (shifrlab saqlandi).")


async def show(ctx, uid, data, files):
    for path, content in files.items():
        await ctx.bot.send_document(uid, io.BytesIO(content.encode()),
                                    filename=path.replace("/", "_"))
    need = [k for k in data["env"] if k not in user(uid)["project"]["env"]]
    text = data["summary"][:2000]
    if need:
        text += "\n\nYuboring:\n" + "\n".join(f"/env {k}=qiymat" for k in need)
    await ctx.bot.send_message(uid, text, reply_markup=buttons(("🚀 Ishga tushirish", "run")))


async def make(ctx, uid, task, old=None):
    keys(uid, {"mode": "erkin"})  # kalitlar borligini tekshiradi
    need_sub(uid)
    check_budget(uid)
    spend(uid)
    if not (await check(ctx, uid, task))[0]:
        return
    await ctx.bot.send_message(uid, "✍️ Kod yozilyapti...")
    prompt = task if not old else \
        f"Mavjud loyiha:\n{json.dumps(old['files'], ensure_ascii=False)}\n\nVazifa: {task}"
    data, files = await core.generate(claude_key(uid), prompt, meter(ctx, uid))
    if not (await check(ctx, uid, json.dumps(files, ensure_ascii=False)))[0]:
        return
    p = old or {"mode": "erkin", "name": data["name"], "env": {}}
    p["files"], p["needs"] = files, data["env"]
    user(uid)["project"] = p
    save()
    await show(ctx, uid, data, files)


async def new(update, ctx, uid, arg):
    must_be_free(uid)
    if not arg:
        raise RuntimeError("Masalan: /yangi valyuta kursini aytadigan bot")
    await make(ctx, uid, arg)


async def fix(update, ctx, uid, arg):
    p = user(uid).get("project")
    if not p or p["mode"] != "erkin" or not arg:
        raise RuntimeError("Avval /yangi, keyin /tuzat <vazifa>")
    await make(ctx, uid, arg, p)


async def set_env(update, ctx, uid, arg):
    p = user(uid).get("project")
    key, sep, value = arg.partition("=")
    if not p or p["mode"] != "erkin" or not sep or not value:
        raise RuntimeError("Avval /yangi, keyin /env NOM=qiymat")
    p["env"][key.strip()] = enc(value.strip())
    save()
    await ctx.bot.send_message(uid, f"✅ {key.strip()} saqlandi.")


async def info(update, ctx, uid, arg):
    p = user(uid).get("project")
    if not p or "deployment" not in p:
        raise RuntimeError("Hali ishga tushirilmagan.")
    token = keys(uid, p)[1]
    if update.message.text.startswith("/holat"):
        return await update.message.reply_text(await core.status(token, p["deployment"]))
    text = await core.logs(token, p["deployment"])
    for v in p["env"].values():
        text = text.replace(dec(v), "***")
    await update.message.reply_text(text[-3500:])


async def stop(update, ctx, uid, arg):
    await remove_bot(uid)
    await update.message.reply_text("⏹ Bot o'chirildi.")


async def report(update, ctx, uid, arg):
    if not arg:
        raise RuntimeError("Format: /shikoyat @botnomi sabab")
    spend(uid)
    target = arg.split()[0].lstrip("@").lower()
    found = next((i for i, o in users.items()
                  if o.get("project", {}).get("username", "").lower() == target), None)
    markup = buttons(("🚫 Egasini bloklash", f"ban:{found}")) if found else None
    await ctx.bot.send_message(OWNER, f"📣 Shikoyat ({uid}): {arg[:1000]}", reply_markup=markup)
    await update.message.reply_text("Qabul qilindi.")


async def admin(update, ctx, uid, arg):
    if uid != OWNER:
        return
    cmd = update.message.text.split()[0][1:].split("@")[0]
    if cmd == "users":
        lines = [f"{i} {'🚫' if o['banned'] else '✅'} {o['strikes']}/3 "
                 f"@{o.get('project', {}).get('username', '-')}" for i, o in users.items()]
        return await update.message.reply_text("\n".join(lines)[:4000] or "Bo'sh")
    if not arg.isdigit() or arg not in users:
        raise RuntimeError(f"Format: /{cmd} ID")
    target = int(arg)
    if cmd == "refund":
        charges = user(target).get("charges")
        if not charges:
            raise RuntimeError("To'lov yo'q.")
        await cancel_sub(ctx, target)
        await ctx.bot.refund_star_payment(target, charges[-1])
        user(target)["sub_until"] = 0
        save()
        await ctx.bot.send_message(target, "Oxirgi to'lovingiz qaytarildi.")
    elif cmd == "ban":
        return await ban(ctx, target, "admin qarori")
    if cmd == "unban":
        user(target).update(banned=False, strikes=0)
        save()
    else:
        async with lock(target):
            await remove_bot(target)
    await update.message.reply_text("✅ Bajarildi")


# ---------- Ishga tushirish ----------
async def launch(ctx, uid):
    u = user(uid)
    p = u.get("project")
    if not p:
        raise RuntimeError("Loyiha yo'q.")
    need_sub(uid)
    github, railway, workspace = keys(uid, p)
    if p["mode"] == "shablon":
        if not p.get("approved"):
            raise RuntimeError("Hali tasdiqlanmagan.")
        running = sum(1 for o in users.values() if "service" in o.get("project", {})
                      and o["project"]["mode"] == "shablon")
        if "service" not in p and running >= MAX_SHARED:
            raise RuntimeError("Hozircha joy qolmagan.")
        files = {"main.py": (HERE / f"shablon_{p['template']}.py").read_text(),
                 "requirements.txt": "python-telegram-bot>=21,<23\n"}
        env = {"CONFIG": p["config"], "ADMIN_ID": str(uid), "REPORT_TO": f"@{bot_name} /shikoyat"}
    else:
        missing = [k for k in p["needs"] if k not in p["env"]]
        if missing:
            raise RuntimeError("Yetishmayapti: " + ", ".join(missing))
        files, env = p["files"], {}
        core.check_files(files)
        spend(uid)
    env.update({k: dec(v) for k, v in p["env"].items()})

    def alive():
        if u["banned"]:
            raise RuntimeError("Bloklangan.")

    await ctx.bot.send_message(uid, "📦 GitHubga joylanyapti...")
    if "repo" not in p:
        p["repo"], p["branch"] = await core.create_repo(github, p["name"])
        save()
    sha = await core.push(github, p["repo"], p["branch"], files)
    await ctx.bot.send_message(uid, "🚂 Railway'da ishga tushyapti...")
    if "project" not in p:
        p["project"], p["environment"] = await core.create_project(railway, p["name"], workspace)
        save()
    alive()
    if "service" not in p:
        p["service"] = await core.create_service(railway, p, env)
        save()
    else:
        await core.set_
