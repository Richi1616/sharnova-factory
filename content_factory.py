import os, re, urllib.parse, tempfile, asyncio, logging, aiohttp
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

FACTS_META = """
- MET-01: Практикующий эксперт в китайской метафизике с 2013 года: Ба-цзы, фэн-шуй, Ци Мэнь Дунь Цзя, Сюань Кун Да Гуа.
- MET-02: Компас лопань делит круг на 24 горы по 15 градусов (ТОЛЬКО для замеров компасом и градусов двери).
- MET-03: С 2024 по 2043 год идет 9-й период Огня.
- MET-04: Карта рождения Ба-цзы состоит из 8 иероглифов.
- MET-11: По числу Гуа в доме есть 4 благоприятных направления и 4 неблагоприятных (для тем про стол, кровать, зеркало, часы, коврик, дверь и планировку).
"""

FACTS_AI = """
- AI-01: Telegram-бот BaZiNatal строит карту Ба-цзы на 4 языках на бесплатном сервере.
- AI-02: Радар трендов отбирает ролики с ростом просмотров в 5–10 раз выше базы подписчиков.
- AI-04: Инфраструктура ИИ-агентов проектируется с потолком расходов на API до $10–15 в месяц.
- AI-05: Архитектура SHARNOVA AI разделена на 35 узких ролей под управлением координатора.
"""

DIRECTOR_PROMPT = """
ТЫ — СОВЕТ ДИРЕКТОРОВ КОНТЕНТ-ЗАВОДА SHARNOVA (Светлана Шарнова, эксперт с 2013 года). Создавай острые сценарии без приветствий.
- Тема про ИИ/ботов -> ИИ_Технологии (1 факт из ИИ_ТЕХНОЛОГИИ, без метафизики).
- Тема про фэн-шуй/Ба-цзы -> Метафизика (1 факт из МЕТАФИЗИКА строго по сути: для двери, коврика, часов, зеркала — число Гуа и 8 направлений).
- ЗАПРЕЩЕННЫЕ СЛОВА: школа, курс, урок, обучение, ученики, гарантия результата.

БАЗА ИИ_ТЕХНОЛОГИИ: {facts_ai}
БАЗА МЕТАФИЗИКА: {facts_meta}

ФОРМАТ ОТВЕТА:
Направление: ИИ_Технологии или Метафизика
Первая строка описания: SEO-заголовок

| Тайминг | Блок | Голос (озвучка) | Текст на экране (до 7 слов) | Визуал, мимика и звук |
|---|---|---|---|---|
...

Целевое действие: написать кодовое слово в комментариях и подписаться на @sekret_bazi
"""

PRODUCTION_PROMPT = """
ТЫ — ГЛАВНЫЙ КОПИРАЙТЕР SHARNOVA (Светлана Шарнова, эксперт с 2013 года). Выдай пакет БЕЗ приветствий:

1. ТЕКСТ ДЛЯ ОЗВУЧКИ (TTS):
Только чистый текст единым абзацем. Никаких звездочек (**), эмодзи, кавычек, скобок и списков.

2. ПРОМПТЫ ДЛЯ ВИДЕО (ENGLISH, 9:16):
Prompt 1: эстетичный кадр современного интерьера или рабочего стола без людей на английском языке, до 15 слов
Prompt 2: второй кадр на английском, vertical 9:16, photorealistic, 4k
Prompt 3: третий кадр на английском, vertical 9:16, photorealistic, 4k

===POST_START===
Живой пост для Telegram @sekret_bazi до 850 символов со смайликами (🔥, ⚡️, ✨, 🧭, 👇, 💬), БЕЗ звездочек **:
1. ХУК ПЕРВОЙ СТРОКИ с эмодзи: резкий факт или ошибка по теме.
2. КОНТРАСТ И ПРАКТИКА (2–3 коротких абзаца со смайликами): ошибка 90% людей, механика с 2013 года и 1 шаг проверки за 1 минуту.
3. ПРИЗЫВ В КОММЕНТАРИИ (строго по теме поста, НЕ смешивать планировку/Гуа с активациями, НЕ обещать бесплатный календарь в закрепе): предложи написать кодовое слово или вопрос в комментариях под постом и подписаться на @sekret_bazi.
4. 4 хэштега.
ЗАПРЕЩЕННЫЕ СЛОВА: школа, курс, урок, обучение, ученики, гарантия результата.
===POST_END===

СЦЕНАРИЙ:
{script}
"""

POST_CACHE = {}
IMAGE_CACHE = {}
def clean_words(text: str) -> str:
    rules = {r"\bкурс[а-я]*\b": "разбор", r"\bшкол[а-я]*\b": "практика", r"\bурок[а-я]*\b": "шаг", r"\bобучен[а-я]*\b": "практика", r"\bученик[а-я]*\b": "подписчик"}
    for p, r in rules.items():
        text = re.sub(p, r, text, flags=re.IGNORECASE)
    return text

async def ask_gemini(contents, timeout_sec: float = 55.0) -> str:
    last_err = None
    for attempt in range(4):
        if attempt > 0:
            await asyncio.sleep(attempt * 5)
        try:
            resp = await asyncio.wait_for(client.aio.models.generate_content(model=MODEL_NAME, contents=contents), timeout=timeout_sec)
            return resp.text
        except Exception as e:
            last_err = e
    raise last_err

async def generate_cover_image(prompt_text: str) -> bytes | None:
    clean_p = prompt_text.replace("vertical 9:16, photorealistic, 4k", "").strip(" ,.") or "Modern minimalist apartment interior, warm sunlight"
    styled_p = f"{clean_p}, luxury interior design, architectural digest style, warm golden light, no people, high detail"
    encoded = urllib.parse.quote(styled_p)
    p_url = f"https://pollinations.ai{encoded}?width=768&height=1344&model=flux&nologo=true"
    u_url = "https://unsplash.com"
    async with aiohttp.ClientSession() as session:
        for url in (p_url, u_url):
            try:
                async with session.get(url, timeout=30) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        if len(data) > 5000:
                            return data
            except Exception as e:
                logging.error(f"Image error: {e}")
    return None

async def save_to_sheet(payload: dict) -> str:
    if GSHEET_URL.startswith("http"):
        try:
            safe = {k: str(v)[:1400] for k, v in payload.items()}
            async with aiohttp.ClientSession() as session:
                async with session.get(GSHEET_URL, params=safe, timeout=15) as resp:
                    data = await resp.json(content_type=None)
                    cid = re.sub(r"[^A-Za-z0-9\-_]", "", str(data.get("id", "SH-NEW")).strip())
                    return cid[:20] or "SH-NEW"
        except Exception as e:
            logging.error(f"Sheet error: {e}")
    return "SH-LOCAL"

async def generate_and_send(message: types.Message, prompt_items, source: str):
    st = await message.answer("⏳ Команда SHARNOVA собирает сценарий...")
    try:
        fp = DIRECTOR_PROMPT.format(facts_ai=FACTS_AI, facts_meta=FACTS_META)
        contents = prompt_items + [fp] if isinstance(prompt_items, list) else f"{fp}\n\nЗАДАЧА:\n{prompt_items}"
        script = clean_words(await ask_gemini(contents))
        direction = "ИИ_Технологии" if "Направление: ИИ_Технологии" in script else "Метафизика"
        rid = await save_to_sheet({"action": "save_script", "direction": direction, "idea_source": source, "brief": str(prompt_items)[:300] if not isinstance(prompt_items, list) else "Голос", "fact_used": "SHARNOVA", "script": script, "editor_status": "Одобрено Главредом"})
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ В продакшн (+ обложка)", callback_data=f"approve:{rid}"), InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{rid}")],
            [InlineKeyboardButton(text="💡 Новая идея от ИИ", callback_data="new_idea:0")]
        ])
        try:
            await st.delete()
        except Exception:
            pass
        await message.answer(f"🎬 Сценарий {rid} | {direction}\n\n{script[:3400]}", reply_markup=kb)
    except Exception as e:
        await message.answer(f"⚠️ Ошибка генерации ({type(e).__name__}): {e}")
async def generate_cover_image(prompt_text: str) -> bytes | None:
    clean_p = prompt_text.replace("vertical 9:16, photorealistic, 4k", "").strip(" ,.") or "Modern minimalist apartment interior, warm sunlight"
    styled_p = f"{clean_p}, luxury interior design, architectural digest style, warm golden light, no people, high detail"
    encoded = urllib.parse.quote(styled_p)
    p_url = "https://" + "image.pollinations.ai" + "/prompt/" + encoded + "?width=768&height=1344&model=flux&nologo=true"
    u_url = "https://" + "https://unsplash.com" + "/photo-1618221195710-dd6b41faaea6?w=900&q=85"
    async with aiohttp.ClientSession() as session:
        for url in (p_url, u_url):
            try:
                async with session.get(url, timeout=30) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        if len(data) > 5000:
                            return data
            except Exception as e:
                logging.error(f"Image error: {e}")
    return None

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💡 Придумать тему и сценарий", callback_data="new_idea:0")]])
    await message.answer("🏭 Контент-завод SHARNOVA готов. Напишите тему, отправьте голос или нажмите кнопку:", reply_markup=kb)

@dp.message(Command("idea"))
async def cmd_idea(message: types.Message):
    if not ADMIN_ID or message.from_user.id == ADMIN_ID:
        topic = await ask_gemini("Придумай 1 острую вирусную тему для поста по фэн-шуй дома или Ба-цзы, которую 90% людей делают неправильно. Напиши только саму тему в 1 предложение.")
        await generate_and_send(message, topic.strip(), "Авто-идея ИИ")

@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp:
            tmp_path = tmp.name
        await bot.download(message.voice or message.audio, destination=tmp_path)
        up = await asyncio.wait_for(client.aio.files.upload(file=tmp_path, config={"mime_type": "audio/ogg"}), timeout=30.0)
        await generate_and_send(message, [up, "Создай сценарий по теме из голосового."], "Голос в TG")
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

@dp.callback_query(F.data.startswith(("approve:", "reject:", "publish:", "new_idea:")))
async def handle_callbacks(callback: types.CallbackQuery):
    action, rid = callback.data.split(":", 1)
    if action == "new_idea":
        await callback.answer("Придумываю тему...")
        topic = await ask_gemini("Придумай 1 острую вирусную тему для поста по фэн-шуй дома, планировке или Ба-цзы, которую 90% людей делают неправильно. Напиши только саму тему в 1 предложение.")
        await generate_and_send(callback.message, topic.strip(), "Авто-идея ИИ")
        return
    if action == "reject":
        await save_to_sheet({"action": "update_status", "id": rid, "status": "В_брак"})
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.answer("В брак")
        return
    if action == "publish":
        clean_post = clean_words((callback.message.caption or callback.message.text or "").replace("**", "").strip())
        if not clean_post:
            await callback.answer("Текст не найден", show_alert=True)
            return
        try:
            img = IMAGE_CACHE.get(rid)
            if img and len(clean_post) <= 1020:
                await bot.send_photo(chat_id=TARGET_CHANNEL, photo=BufferedInputFile(img, filename=f"{rid}.jpg"), caption=clean_post)
            elif img:
                await bot.send_photo(chat_id=TARGET_CHANNEL, photo=BufferedInputFile(img, filename=f"{rid}.jpg"))
                await bot.send_message(chat_id=TARGET_CHANNEL, text=clean_post)
            else:
                await bot.send_message(chat_id=TARGET_CHANNEL, text=clean_post)
            await save_to_sheet({"action": "update_status", "id": rid, "status": "Опубликовано"})
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await callback.answer("Опубликовано!")
            await callback.message.reply(f"✅ Пост {rid} с обложкой опубликован в {TARGET_CHANNEL}!")
        except Exception as e:
            await callback.answer(f"Ошибка: {type(e).__name__}", show_alert=True)
        return

    await save_to_sheet({"action": "update_status", "id": rid, "status": "Утверждено"})
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.answer()
    pmsg = await callback.message.reply(f"⏳ {rid}: генерирую обложку и оформляю пост...")
    try:
        raw_pack = await ask_gemini(PRODUCTION_PROMPT.format(script=callback.message.text or ""))
        post_clean, disp = "", raw_pack
        if "===POST_START===" in raw_pack and "===POST_END===" in raw_pack:
            before, rest = raw_pack.split("===POST_START===", 1)
            post_clean, _ = rest.split("===POST_END===", 1)
            post_clean = clean_words(post_clean.replace("**", "").strip())
            disp = before.strip()
        else:
            post_clean = clean_words(raw_pack.replace("**", "").strip())
        POST_CACHE[rid] = post_clean
        pm = re.search(r"Prompt\s*1\s*:?\s*([^\n]+)", disp, re.IGNORECASE)
        img = await generate_cover_image(pm.group(1).strip() if pm else "")
        if img:
            IMAGE_CACHE[rid] = img
        pkb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"📢 Опубликовать в {TARGET_CHANNEL}", callback_data=f"publish:{rid}")],
            [InlineKeyboardButton(text="💡 Новая идея", callback_data="new_idea:0")]
        ])
        try:
            await pmsg.delete()
        except Exception:
            pass
        if img:
            await callback.message.reply_photo(photo=BufferedInputFile(img, filename=f"{rid}.jpg"), caption=f"🖼 Обложка {rid}")
        await callback.message.reply(f"🎥 Озвучка и видеопромпты {rid}:\n\n{disp[:3400]}")
        await callback.message.reply(post_clean[:3800], reply_markup=pkb)
    except Exception as e:
        await callback.message.reply(f"⚠️ Ошибка сборки пакета ({type(e).__name__}): {e}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
