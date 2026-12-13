O'RNATISH
1. @BotFather'da asosiy bot oching. O'z ID raqamingizni @userinfobot'dan oling.
2. GitHub token (fine-grained): All repositories; Administration va Contents: Read and write.
3. Railway'ga GitHub'ni ulang, Railway GitHub App'ga "All repositories" bering.
4. Railway account/workspace token oling (project token emas).
5. Claude API kaliti: platform.claude.com
6. Bu papkadagi BARCHA fayllarni GitHubda private repoga yuklang,
   Railway'da shu repodan deploy qiling. Start Command: python bot.py
7. Variables:
   TELEGRAM_TOKEN, OWNER_ID, GITHUB_TOKEN, RAILWAY_TOKEN, ANTHROPIC_API_KEY
   ENC_KEY = uzun tasodifiy parol (o'zgartirmang, aks holda saqlangan tokenlar ochilmaydi)
   DATA_DIR = /data   (Railway'da /data ga Volume ulang: bloklar va foydalanuvchilar shu yerda)
   ixtiyoriy: DAILY_LIMIT=5, MAX_SHARED=20, RAILWAY_WORKSPACE_ID
   MONTH_BUDGET=10 (Claude, $/oy), USER_BUDGET=1 ($/oy, har foydalanuvchiga)
   MODEL=claude-sonnet-5-5 (kod), MOD_MODEL=claude-haiku-5-5 (tekshiruv)
   Arzonroq kod uchun: MODEL=claude-haiku-5-5
8. Railway -> Workspace -> Usage: xarajat chegarasini qo'ying.

FOYDALANUVCHI
/start -> Roziman
Shablon: /shablon -> /token -> /matn -> siz tasdiqlaysiz -> Ishga tushirish
  (botdan buyurtma/javob olish uchun egasi o'z botiga /start bosishi kerak)
Erkin: /ulash github, /ulash railway -> /yangi -> Ishga tushirish

OBUNA (Telegram Stars)
STARS_PRICE=250 (Variables'da o'zgartiriladi). Foydalanuvchi: /obuna, /bekor, /terms, /paysupport.
Obunasiz AI kod yozmaydi va bot ishga tushmaydi (admin bundan mustasno).

ADMIN (faqat siz)
/users, /ban ID, /unban ID, /toxtat ID, /refund ID

BLOKLASH: AI 3 marta rad etsa avtomatik, yoki siz qo'lda. Bloklanganning boti o'chiriladi,
u bu botdan foydalana olmaydi (Telegram akkaunti bloklanmaydi).
