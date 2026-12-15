import logging
import base64
import requests
import httpx
import os
import asyncio
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# === SOZLAMALAR ===
load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"


# === WEB SERVER (Render uchun) ===
class PingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot ishlayapti!")

    def log_message(self, format, *args):
        pass  # Log chiqarmasin


def run_web_server():
    port = int(os.getenv("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), PingHandler)
    server.serve_forever()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bot boshlanganda salom beradi"""
    await update.message.reply_text(
        "🎮 GameFinder Bot ga xush kelibsiz!\n\n"
        "📸 Menga istalgan mobil o'yin rasmini yuboring — men o'yinni topib, to'liq ma'lumot beraman!\n\n"
        "✅ Nima qila olaman:\n"
        "• O'yin nomini aniqlayman\n"
        "• Ishlab chiqaruvchini aytaman\n"
        "• Platform (iOS/Android) ko'rsataman\n"
        "• Qisqa tavsif beraman\n\n"
        "▶️ Rasmni yuboring, boshlaymiz!"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Yordam"""
    await update.message.reply_text(
        "ℹ️ Yordam\n\n"
        "Faqat mobil o'yin rasmini yuboring.\n"
        "Bot rasmni tahlil qilib, o'yin haqida batafsil ma'lumot beradi.\n\n"
        "/start — Botni qayta boshlash"
    )


async def analyze_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Rasm tahlil qilish"""
    
    msg = await update.message.reply_text("🔍 Rasm tahlil qilinmoqda, biroz kuting...")
    
    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        image_bytes = await file.download_as_bytearray()
        image_base64 = base64.b64encode(image_bytes).decode("utf-8")
        
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": "qwen/qwen3.8-27b",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{image_base64}"
                            }
                        },
                        {
                            "type": "text",
                            "text": """Siz dunyodagi eng yaxshi mobil o'yin ekspertisiz. 1980-yillardan bugungi kungacha barcha mobil, arcade, retro va zamonaviy o'yinlarni bilasiz.

Rasmni JUDA DIQQAT BILAN tahlil qiling:

1. Ekranda o'yin nomi yoki logosi bormi? — UNI ishlating
2. UI elementlari: HP bar, minimap, tugmalar, ikonkalar
3. Personaj, qurol, muhit dizayni
4. Grafika uslubi: pixel art, 3D, 2D, retro
5. Rang sxemasi va unikal elementlar

MUHIM FARQLAR:
- Standoff 2 (Axlebrand): CS:GO uslubi FPS, yuqorida "01:25" kabi taymer, "3v3" yoki "5v5" ko'rsatkich, to'q kulrang/qora UI, o'ng pastda qurol ikonkasi, yumaloq minimap YOQ, ekran yuqorisida jamoalar hisobi
- Call of Duty Mobile: yumaloq minimap BOR, murakkab HUD, ko'p tugmalar
- PUBG Mobile: tashqi ko'rinish (3rd person), keng ochiq dunyo xaritasi
- Free Fire: kichikroq personajlar, boshqa UI rang sxemasi

ESKI O'YINLAR ham aniqlay olasiz:
- Pixel art ko'rsangiz: Terraria, Stardew Valley, va boshqalar
- Retro grafika: Snake, Tetris, Space Invaders, Pac-Man
- Flash o'yinlar, Nokia o'yinlari ham

Javobni faqat O'ZBEK TILIDA, quyidagi formatda bering (yulduzcha ** ishlatma, faqat oddiy matn):

🎮 O'yin nomi: [ANIQ nom]
🏢 Ishlab chiqaruvchi: [kompaniya]
📱 Platform: [iOS / Android / Ikkalasi / Retro]
⭐ Reyting: [masalan: 4.5/5]
🎯 Janr: [janr]
📊 Qiyinlik: [Oson / O'rta / Qiyin]
📝 Tavsif: [2-3 qiziqarli jumla o'zbek tilida]
🔥 O'xshash o'yinlar: [3 ta o'xshash o'yin nomi]
🔗 Yuklab olish: [App Store va/yoki Play Store linki]

Agar o'yinni aniqlay olmasang:
❓ Aniq aniqlash qiyin. Bu [variant1] yoki [variant2] bo'lishi mumkin. Aniqroq screenshot yuboring."""
                        }
                    ]
                }
            ],
            "max_tokens": 1024
        }

        async with httpx.AsyncClient(timeout=60) as http:
            resp = await http.post(GROQ_API_URL, headers=headers, json=payload)

        logger.info(f"Groq status: {resp.status_code}")

        if resp.status_code != 200:
            await msg.edit_text(f"❌ Groq API xatolik: {resp.status_code}\n{resp.text[:300]}")
            return

        result = resp.json()["choices"][0]["message"]["content"]
        await msg.edit_text(f"✅ Tahlil natijasi:\n\n{result}")

    except Exception as e:
        logger.error(f"Xatolik: {e}", exc_info=True)
        await msg.edit_text(f"❌ Xatolik: {str(e)[:300]}\n\nIltimos, qaytadan urinib ko'ring.")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Matn xabarga javob"""
    await update.message.reply_text(
        "📸 Iltimos, mobil o'yin rasmini yuboring!\n"
        "Men faqat rasmlarni tahlil qila olaman."
    )


def main():
    print("🤖 GameFinder Bot ishga tushmoqda...")

    # Web server fonda ishlasin (Render uchun)
    t = threading.Thread(target=run_web_server, daemon=True)
    t.start()
    print("🌐 Web server ishga tushdi!")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.PHOTO, analyze_image))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    print("✅ Bot muvaffaqiyatli ishga tushdi!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
