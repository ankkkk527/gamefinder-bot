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
        pass


def run_web_server():
    port = int(os.getenv("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), PingHandler)
    server.serve_forever()


# === GOOGLE PLAY DAN MA'LUMOT OLISH ===
async def get_google_play_info(game_name: str) -> dict:
    """Google Play dan o'yin ma'lumotlarini olish"""
    try:
        search_url = f"https://play.google.com/store/search?q={requests.utils.quote(game_name)}&c=apps"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as http:
            resp = await http.get(search_url, headers=headers)

        if resp.status_code != 200:
            return {}

        text = resp.text

        # App ID ni topish
        import re
        app_ids = re.findall(r'href="/store/apps/details\?id=([\w.]+)"', text)
        if not app_ids:
            return {}

        app_id = app_ids[0]

        # App sahifasiga kirish
        app_url = f"https://play.google.com/store/apps/details?id={app_id}&hl=en"
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as http:
            resp2 = await http.get(app_url, headers=headers)

        text2 = resp2.text

        # Reyting
        rating_match = re.search(r'"([\d.]+) stars out of 5"', text2)
        if not rating_match:
            rating_match = re.search(r'(\d\.\d)\s*<[^>]*>ratings', text2)
        rating = rating_match.group(1) if rating_match else "N/A"

        # Yuklab olishlar
        installs_match = re.search(r'"(\d[\d,]+\+)\s*downloads"', text2)
        if not installs_match:
            installs_match = re.search(r'(\d[\d,]+\+)', text2)
        installs = installs_match.group(1) if installs_match else "N/A"

        return {
            "app_id": app_id,
            "play_url": f"https://play.google.com/store/apps/details?id={app_id}",
            "rating": rating,
            "installs": installs
        }

    except Exception as e:
        logger.error(f"Google Play xatolik: {e}")
        return {}


# === AI DAN O'YIN NOMINI OLISH ===
async def get_game_name_from_ai(image_base64: str) -> str:
    """AI dan faqat o'yin nomini olish"""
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
                        "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}
                    },
                    {
                        "type": "text",
                        "text": """Bu rasmda qaysi o'yin ko'rinyapti? Mobil, konsol, PC, retro — har qanday o'yin bo'lishi mumkin.

Rasmni tahlil qil:
- Grafika uslubi (qora-oq, pixel, 3D, 2D, retro)
- Personaj ko'rinishi va uslubi
- Muhit va fon
- O'yin atmosferasi
- Ekranda yozuv yoki logo bormi

MASHHUR O'YINLAR MISOLLARI:
- Qora-oq grafika, kichik bolakay: LIMBO
- Qora-oq, ip bola: LIMBO yoki Inside
- Pixel art, yer qazish: Terraria yoki Minecraft
- Qizil-oq rangli shooter: Standoff 2
- Yumaloq minimap, shooter: Call of Duty Mobile
- Ochiq dunyo, 3rd person: PUBG Mobile

FAQAT o'yin nomini yoz, boshqa hech narsa yozma.
Masalan: LIMBO
Yoki: Standoff 2
Yoki: Minecraft

Agar hech qanday o'yinga o'xshamasa: UNKNOWN"""
                    }
                ]
            }
        ],
        "max_tokens": 50
    }

    async with httpx.AsyncClient(timeout=30) as http:
        resp = await http.post(GROQ_API_URL, headers=headers, json=payload)

    if resp.status_code == 200:
        return resp.json()["choices"][0]["message"]["content"].strip()
    return "UNKNOWN"


# === AI DAN TO'LIQ MA'LUMOT OLISH ===
async def get_full_info_from_ai(image_base64: str, game_name: str, play_info: dict) -> str:
    """AI dan to'liq ma'lumot olish, Google Play ma'lumotlari bilan"""

    play_data = ""
    if play_info:
        play_data = f"""
Google Play dan olingan haqiqiy ma'lumotlar:
- Play Store linki: {play_info.get('play_url', 'N/A')}
- Reyting: {play_info.get('rating', 'N/A')}
- Yuklab olinganlar: {play_info.get('installs', 'N/A')}

Bu haqiqiy ma'lumotlarni javobda ishlat!"""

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
                        "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}
                    },
                    {
                        "type": "text",
                        "text": f"""Bu rasm "{game_name}" o'yinidan.
{play_data}

Ushbu o'yin haqida O'ZBEK TILIDA to'liq ma'lumot ber.
Yulduzcha ** ishlatma, faqat oddiy matn yoz.

Quyidagi formatda yoz:

🎮 O'yin nomi: {game_name}
🏢 Ishlab chiqaruvchi: [kompaniya]
📱 Platform: [iOS / Android / Ikkalasi]
⭐ Reyting: {play_info.get('rating', '[reyting]')}/5
📥 Yuklab olingan: {play_info.get('installs', '[soni]')}
🎯 Janr: [janr]
📊 Qiyinlik: [Oson / O'rta / Qiyin]
📝 Tavsif: [2-3 qiziqarli jumla o'zbek tilida]
🔥 O'xshash o'yinlar: [3 ta o'xshash o'yin]
🔗 Google Play: {play_info.get('play_url', 'https://play.google.com/store/search?q=' + requests.utils.quote(game_name))}"""
                    }
                ]
            }
        ],
        "max_tokens": 1024
    }

    async with httpx.AsyncClient(timeout=60) as http:
        resp = await http.post(GROQ_API_URL, headers=headers, json=payload)

    if resp.status_code == 200:
        return resp.json()["choices"][0]["message"]["content"].strip()
    return "❌ Ma'lumot olishda xatolik"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎮 GameFinder Bot ga xush kelibsiz!\n\n"
        "📸 Menga istalgan mobil o'yin rasmini yuboring!\n\n"
        "✅ Nima qila olaman:\n"
        "• O'yin nomini aniqlayman\n"
        "• Google Play dan haqiqiy ma'lumot olaman\n"
        "• Reyting va yuklab olishlar sonini ko'rsataman\n"
        "• O'zbek tilida tavsif beraman\n"
        "• O'xshash o'yinlar tavsiya qilaman\n\n"
        "▶️ Rasmni yuboring, boshlaymiz!"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "ℹ️ Yordam\n\n"
        "Mobil o'yin rasmini yuboring.\n"
        "Bot AI + Google Play orqali aniq ma'lumot beradi.\n\n"
        "/start — Botni qayta boshlash"
    )


async def analyze_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("🔍 Rasm tahlil qilinmoqda...")

    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        image_bytes = await file.download_as_bytearray()
        image_base64 = base64.b64encode(image_bytes).decode("utf-8")

        # 1-qadam: O'yin nomini aniqlash
        await msg.edit_text("🤖 O'yin aniqlanmoqda...")
        game_name = await get_game_name_from_ai(image_base64)
        logger.info(f"Aniqlangan o'yin: {game_name}")

        if game_name == "UNKNOWN":
            await msg.edit_text(
                "❓ Bu rasmdan o'yinni aniqlay olmadim.\n\n"
                "Iltimos, o'yin interfeysi (UI) ko'rinadigan aniqroq screenshot yuboring."
            )
            return

        # 2-qadam: Google Play dan ma'lumot olish
        await msg.edit_text(f"🎮 {game_name} topildi!\n🔍 Google Play dan ma'lumot olinmoqda...")
        play_info = await get_google_play_info(game_name)
        logger.info(f"Google Play: {play_info}")

        # 3-qadam: To'liq ma'lumot
        await msg.edit_text(f"🎮 {game_name} topildi!\n📝 Ma'lumotlar tayyorlanmoqda...")
        result = await get_full_info_from_ai(image_base64, game_name, play_info)

        await msg.edit_text(f"✅ Natija:\n\n{result}")

    except Exception as e:
        logger.error(f"Xatolik: {e}", exc_info=True)
        await msg.edit_text(f"❌ Xatolik yuz berdi. Qaytadan urinib ko'ring.")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📸 Iltimos, mobil o'yin rasmini yuboring!\n"
        "Men faqat rasmlarni tahlil qila olaman."
    )


def main():
    print("🤖 GameFinder Bot ishga tushmoqda...")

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
