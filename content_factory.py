import os
import re
import urllib.parse
import tempfile
import asyncio
import logging
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from google import genai

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("FACTORY_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GSHEET_URL = os.getenv("GSHEET_FACTORY_URL", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))
TARGET_CHANNEL = os.getenv("TARGET_CHANNEL", "@sekret_bazi").strip()

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_NAME = "gemini-3.5-flash-lite"

FACTS_METAPHYSICS = """
- [MET-01] С 2013 года (13 лет): Практикующий эксперт в китайской метафизике с 2013 года: Ба-цзы, фэн-шуй, Ци Мэнь Дунь Цзя, Сюань Кун Да Гуа и выбор дат.
- [MET-02] 24 направления по 15°: Компас лопань делит круг на 24 горы по 15 градусов каждая (ТОЛЬКО для замеров компасом и градусов двери).
- [MET-03] 180 лет / 9 периодов по 20 лет: С 2024 по 2043 год идет 9-й период Огня, карту дома в Летящих звездах строят заново.
- [MET-04] 8 иероглифов (4 столпа): Карта рождения Ба-цзы состоит из 8 иероглифов. Животное года — всего 1 из 8 позиций.
- [MET-06] 3 слоя / 9 дворцов: В каждом из 9 дворцов оцениваются 3 звезды: периода, горная и водная.
- [MET-11] 8 направлений (4 + 4): По числу Гуа в доме есть 4 благоприятных направления и 4 неблагоприятных (для тем про стол, кровать, зеркало, часы, коврик, дверь и планировку).
"""

FACTS_AI = """
- [AI-01] 4 языка / хостинг $0: Telegram-бот BaZiNatal строит карту Ба-цзы на 4 языках на бесплатном сервере.
- [AI-02] Просмотры в 5–10 раз выше подписчиков: Радар трендов отбирает ролики с ростом в 5–10 раз выше базы.
- [AI-04] До $10–15 в месяц: Инфраструктура ИИ-агентов проектируется с потолком расходов на API до $10–15 в месяц.
- [AI-05] 35 ролей / 1 управляющий: Архитектура SHARNOVA AI разделена на 35 узких ролей под управлением главного координатора.
"""

DIRECTOR_PROMPT = """
ТЫ — СОВЕТ ДИРЕКТОРОВ КОНТЕНТ-ЗАВОДА SHARNOVA (владелец — Светлана Шарнова, эксперт с 2013 года).
Создавай острые сценарии без приветствий.
ПРАВИЛА:
- Тема про ИИ/ботов -> ИИ_Технологии (1 факт из ИИ_ТЕХНОЛОГИИ, без метафизики).
- Тема про фэн-шуй/Ба-цзы -> Метафизика (1 факт из МЕТАФИЗИКА строго по сути: для двери, коврика, часов, зеркала — число Гуа и 8 направлений).
- ЗАПРЕЩЕННЫЕ СЛОВА: школа, курс, урок, обучение, ученики, гарантия результата.

БАЗА ИИ_ТЕХНОЛОГИИ: {facts_ai}
БАЗА МЕТАФИЗИКА: {facts_meta}

ФОРМАТ ОТВЕТА:
Направление: [ИИ_Технологии или Метафизика]
Первая строка описания: [SEO-заголовок]

| Тайминг | Блок | Голос (озвучка) | Текст на экране (до 7 слов) | Визуал, мимика и звук |
|---|---|---|---|---|
...

Целевое действие: [написать кодовое слово в комментариях и подписаться на @sekret_bazi]
"""

PRODUCTION_PROMPT = """
ТЫ — ГЛАВНЫЙ КОПИРАЙТЕР SHARNOVA (Светлана Шарнова, эксперт с 2013 года). Выдай пакет БЕЗ приветствий:

1. ТЕКСТ ДЛЯ ОЗВУЧКИ (TTS):
Только чистый текст единым абзацем. Никаких звездочек (**), эмодзи, кавычек, скобок и списков.

2. ПРОМПТЫ ДЛЯ ВИДЕО (ENGLISH, 9:16):
Prompt 1: [короткое описание кадра на английском языке, до 15 слов]
Prompt 2: [второй кадр на английском, vertical 9:16, photorealistic, 4k]
Prompt 3: [третий кадр на английском, vertical 9:16, photorealistic, 4k]

===POST_START===
[Живой пост для Telegram @sekret_bazi до 850 символов со смайликами (🔥, ⚡️, ✨, 🧭, 👇, 💬), БЕЗ звездочек **:
1. ХУК ПЕРВОЙ СТРОКИ с эмодзи: резкий факт или ошибка по теме.
2. КОНТРАСТ И ПРАКТИКА (2–3 коротких абзаца со смайликами): ошибка 90% людей, механика с 2013 года и 1 шаг проверки за 1 минуту.
3. ПРИЗЫВ В КОММЕНТАРИИ (строго по теме поста, НЕ смешивать планировку/Гуа с активациями, НЕ обещать бесплатный календарь в закрепе): предложи написать кодовое слово или вопрос в комментариях под постом и подписаться на @sekret_bazi.
4. 4 хэштега.
ЗАПРЕЩЕННЫЕ СЛОВА: школа, курс, урок, обучение, ученики, гарантия результата.]
===POST_END===

СЦЕНАРИЙ:
{script}
"""

POST_CACHE = {}
IMAGE_CACHE = {}
async def ask_gemini(contents, timeout_sec: float = 55.0) -> str:
    delays = [5, 10, 15]
    last_err = None
    for attempt in range(len(delays) + 1):
        try:
            resp = await asyncio.wait_for(
                client.aio.models.generate_content(model=MODEL_NAME, contents=contents),
                timeout=timeout_sec
            )
            return resp.text
        except Exception as e:
            last_err = e
            if attempt < len(delays):
                await asyncio.sleep(delays[attempt])
    raise last_err

async def generate_cover_image(prompt_text: str) -> bytes | None:
    clean_p = prompt_text.replace("vertical 9:16, photorealistic, 4k", "").strip(" ,.")
    if not clean_p:
        clean_p = "Modern stylish apartment entrance hall, warm natural sunlight, interior design"
    encoded = urllib.parse.quote(clean_p)
    urls = [
        "https://pollinations.ai" + encoded + "?width=768&height=1344&model=flux&nologo=true",
        "https://unsplash.com",
    ]
    async with aiohttp.ClientSession() as session:
        for url in urls:
            try:
                async with session.get(url, timeout=30) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        if len(data) > 5000:
                            return data
            except Exception as e:
                logging.error(f"Image fetch error: {e}")
    return None

def extract_first_video_prompt(text: str) -> str:
    match = re.search(r"Prompt\s*1\s*:?\s*([^\n]+)", text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return "Modern stylish apartment interior, warm cinematic lighting"

async def save_to_sheet(payload: dict) -> str:
    if GSHEET_URL.startswith("http"):
        try:
            safe_payload = {k: str(v)[:1400] for k, v in payload.items()}
            async with aiohttp.ClientSession() as session:
                async with session.get(GSHEET_URL, params=safe_payload, timeout=15) as resp:
                    data = await resp.json(content_type=None)
                    return data.get("id", "SH-NEW")
        except Exception as e:
            logging.error(f"Sheet error: {e}")
    return "SH-LOCAL"

async def generate_and_send(message: types.Message, prompt_items, source: str):
    status_msg = await message.answer("⏳ Команда SHARNOVA собирает сценарий...")
    try:
        full_prompt = DIRECTOR_PROMPT.format(facts_ai=FACTS_AI, facts_meta=FACTS_METAPHYSICS)
        contents = prompt_items + [full_prompt] if isinstance(prompt_items, list) else f"{full_prompt}\n\nЗАДАЧА:\n{prompt_items}"
        script = await ask_gemini(contents)
        direction = "ИИ_Технологии" if "Направление: ИИ_Технологии" in script else "Метафизика"
        row_id = await save_to_sheet({
            "action": "save_script", "direction": direction, "idea_source": source,
            "brief": str(prompt_items)[:300] if not isinstance(prompt_items, list) else "Голос",
            "fact_used": "База SHARNOVA", "script": script, "editor_status": "Одобрено Главредом"
        })
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ В продакшн (+ обложка)", callback_data=f"approve:{row_id}"),
             InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{row_id}")],
            [InlineKeyboardButton(text="💡 Новая идея от ИИ", callback_data="new_idea:0")]
        ])
        await status_msg.delete()
        await message.answer(f"🎬 Сценарий {row_id} | {direction}\n\n{script[:3800]}", reply_markup=kb)
    except Exception as e:
        await status_msg.edit_text(f"⚠️ Сбой API ({type(e).__name__}). Попробуйте ещё раз.")

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💡 Придумать тему и сценарий", callback_data="new_idea:0")]])
    await message.answer("🏭 Контент-завод SHARNOVA готов. Напишите тему, отправьте голос или нажмите кнопку ниже:", reply_markup=kb)

@dp.message(Command("idea"))
async def cmd_idea(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    topic = await ask_gemini("Придумай 1 острую вирусную тему для поста/ролика по фэн-шуй квартиры или Ба-цзы, которую люди часто делают неправильно. Напиши только саму тему в 1 предложение.")
    await generate_and_send(message, topic.strip(), "Авто-идея ИИ")

@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    tmp_path = None
    try:
        file_obj = message.voice or message.audio
        with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp:
            tmp_path = tmp.name
        await bot.download(file_obj, destination=tmp_path)
        uploaded = await asyncio.wait_for(client.aio.files.upload(file=tmp_path, config={"mime_type": "audio/ogg"}), timeout=30.0)
        await generate_and_send(message, [uploaded, "Создай сценарий по теме из голосового."], "Голос в TG")
    except Exception as e:
        await message.answer(f"⚠️ Ошибка голоса ({type(e).__name__}).")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

@dp.message(F.text)
async def handle_text(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    raw = message.text.replace("/new", "").strip()
    if raw and not raw.startswith("/"):
        await generate_and_send(message, raw, "Текст в TG")

def extract_post_block(text: str) -> str:
    match = re.search(r"(?:^|\n)\s*3\.\s*[^\n]+\n+(.*)", text or "", re.DOTALL)
    return match.group(1).replace("**", "").strip() if match else ""

@dp.callback_query(F.data.startswith(("approve:", "reject:", "publish:", "new_idea:")))
async def handle_callbacks(callback: types.CallbackQuery):
    action, row_id = callback.data.split(":", 1)
    if action == "new_idea":
        await callback.answer()
        topic = await ask_gemini("Придумай 1 острую вирусную тему для поста по фэн-шуй дома, планировке или Ба-цзы, которую 90% людей делают неправильно. Напиши только саму тему в 1 предложение.")
        await generate_and_send(callback.message, topic.strip(), "Авто-идея ИИ")
        return
    if action == "reject":
        await save_to_sheet({"action": "update_status", "id": row_id, "status": "В_брак"})
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer("В брак")
        return
    if action == "publish":
        post_text = POST_CACHE.get(row_id) or extract_post_block(callback.message.caption or callback.message.text or "")
        if not post_text:
            await callback.answer("Текст не найден", show_alert=True)
            return
        try:
            clean_post = post_text.replace("**", "").strip()
            img_bytes = IMAGE_CACHE.get(row_id)
            if img_bytes and len(clean_post) <= 1020:
                await bot.send_photo(chat_id=TARGET_CHANNEL, photo=BufferedInputFile(img_bytes, filename=f"{row_id}.jpg"), caption=clean_post)
            elif img_bytes:
                await bot.send_photo(chat_id=TARGET_CHANNEL, photo=BufferedInputFile(img_bytes, filename=f"{row_id}.jpg"))
                await bot.send_message(chat_id=TARGET_CHANNEL, text=clean_post)
            else:
                await bot.send_message(chat_id=TARGET_CHANNEL, text=clean_post)
            await save_to_sheet({"action": "update_status", "id": row_id, "status": "Опубликовано"})
            await callback.message.edit_reply_markup(reply_markup=None)
            await callback.answer("Опубликовано!")
            await callback.message.reply(f"✅ Пост {row_id} с обложкой опубликован в {TARGET_CHANNEL}!")
        except Exception as e:
            await callback.answer(f"Ошибка: {type(e).__name__}", show_alert=True)
        return

    await save_to_sheet({"action": "update_status", "id": row_id, "status": "Утверждено"})
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()
    prod_msg = await callback.message.reply(f"⏳ {row_id}: генерирую обложку и оформляю пост...")
    try:
        raw_pack = await ask_gemini(PRODUCTION_PROMPT.format(script=callback.message.text or ""))
        post_clean, display_pack = "", raw_pack
        if "===POST_START===" in raw_pack and "===POST_END===" in raw_pack:
            before, rest = raw_pack.split("===POST_START===", 1)
            post_clean, _ = rest.split("===POST_END===", 1)
            post_clean = post_clean.replace("**", "").strip()
            POST_CACHE[row_id] = post_clean
            display_pack = f"{before.strip()}\n\n3. ОПИСАНИЕ ДЛЯ ПУБЛИКАЦИИ:\n\n{post_clean}"
        img_bytes = await generate_cover_image(extract_first_video_prompt(display_pack))
        if img_bytes:
            IMAGE_CACHE[row_id] = img_bytes
        pub_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"📢 Опубликовать в {TARGET_CHANNEL}", callback_data=f"publish:{row_id}"),
            InlineKeyboardButton(text="💡 Новая идея", callback_data="new_idea:0")
        ]])
        await prod_msg.delete()
        if img_bytes:
            await callback.message.reply_photo(photo=BufferedInputFile(img_bytes, filename=f"{row_id}.jpg"), caption=f"🖼 Обложка {row_id}")
        await callback.message.reply(f"🎥 Пакет {row_id}:\n\n{display_pack[:3900]}", reply_markup=pub_kb)
    except Exception as e:
        await prod_msg.edit_text(f"⚠️ Ошибка сборки пакета ({type(e).__name__}).")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
