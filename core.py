import os, time, sqlite3, logging

logging.basicConfig(level=logging.INFO)


def _ids(name):
    return {int(x) for x in os.getenv(name, "").replace(" ", "").split(",") if x.isdigit()}


BOT_TOKEN = os.environ["BOT_TOKEN"]
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
RAILWAY_API_TOKEN = os.getenv("RAILWAY_API_TOKEN", "")
PROJECT_ID = os.getenv("USERBOTS_PROJECT_ID", "")   # foydalanuvchi botlari uchun ALOHIDA Railway loyihasi
ADMIN_IDS = _ids("ADMIN_IDS")
OPEN_MODE = os.getenv("OPEN_MODE", "0") == "1"      # 1 bo'lsa hamma foydalana oladi
MAX_BOTS = int(os.getenv("MAX_BOTS", "2"))          # bitta foydalanuvchi uchun bot limiti
AI_DAILY = int(os.getenv("AI_DAILY", "5"))          # kuniga AI orqali kod yozish limiti
MAX_CODE = 60000
SUB_STARS = int(os.getenv("SUB_STARS", "300"))      # obuna narxi (Telegram Stars, 30 kun)
SUPPORT = os.getenv("SUPPORT_CONTACT", "admin")     # to'lov bo'yicha murojaat (/paysupport)

db = sqlite3.connect(os.getenv("DB_PATH", "builder.db"), check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS bots(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, username TEXT,
  repo TEXT, service_id TEXT, env_id TEXT, created REAL);
CREATE TABLE IF NOT EXISTS allowed(uid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS subs(uid INTEGER PRIMARY KEY, until REAL, charge TEXT, stopped INTEGER DEFAULT 0);
""")
_ai = {}


def is_admin(uid):
    return uid in ADMIN_IDS


def is_allowed(uid):
    return db.execute("SELECT 1 FROM allowed WHERE uid=?", (uid,)).fetchone() is not None


def sub_until(uid):
    r = db.execute("SELECT until FROM subs WHERE uid=?", (uid,)).fetchone()
    return r["until"] if r else 0


def has_sub(uid):
    return sub_until(uid) > time.time()


def can_use(uid):
    return is_admin(uid) or OPEN_MODE or is_allowed(uid) or has_sub(uid)


def bots_of(uid):
    return db.execute("SELECT * FROM bots WHERE uid=? AND service_id IS NOT NULL ORDER BY id", (uid,)).fetchall()


def can_create(uid):
    return is_admin(uid) or len(bots_of(uid)) < MAX_BOTS


def ai_allowed(uid):
    day = time.strftime("%Y-%m-%d")
    d, n = _ai.get(uid, (day, 0))
    if d != day:
        n = 0
    if n >= AI_DAILY and not is_admin(uid):
        return False
    _ai[uid] = (day, n + 1)
    return True
