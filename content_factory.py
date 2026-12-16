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
- [MET-02] 24 направления по 15°: Компас лопань делит круг на 24 горы по 15 градусов каждая (использовать ТОЛЬКО для тем про замеры компасом и градусы двери).
- [MET-03] 180 лет / 9 периодов по 20 лет: С 2024 по 2043 год идет 9-й период Огня, карту дома в Летящих звездах строят заново.
- [MET-04] 8 иероглифов (4 столпа): Карта рождения Ба-цзы состоит из 8 иероглифов. Животное года — это всего 1 из 8 позиций.
- [MET-05] 60 комбинаций: 10 Небесных стволов и 12 Земных ветвей образуют цикл из 60 комбинаций.
- [MET-06] 3 слоя / 9 дворцов: В каждом из 9 дворцов оцениваются сразу 3 звезды: периода, горная и водная.
- [MET-07] 64 гексаграммы: В Сюань Кун Да Гуа дверь, кровать и стол соотносятся с 64 гексаграммами по точному градусу.
- [MET-08] 18 раскладов (9 Ян + 9 Инь): В часовом Ци Мэнь используются 18 раскладов и 1080 вариантов карты.
- [MET-09] 12 двухчасовок / сдвиг в 23:00: Час Крысы начинается в 23:00 по истинному солнечному времени.
- [MET-11] 8 направлений (4 + 4): По числу Гуа в доме есть 4 благоприятных направления и 4 неблагоприятных (использовать для тем про стол, кровать, зеркало, часы, коврик и планировку).
"""

FACTS_AI = """
- [AI-01] 4 языка / хостинг $0: Telegram-бот BaZiNatal строит карту Ба-цзы на 4 языках на бесплатном сервере.
- [AI-02] Просмотры в 5–10 раз выше подписчиков: Радар трендов отбирает ролики с органическим ростом в 5–10 раз выше базы.
- [AI-03] 10 параметров анализа: Каждый вирусный ролик разбирается ИИ-агентом по 10 критериям: от удержания до коммерческого потенциала.
- [AI-04] До $10–15 в месяц: Инфраструктура ИИ-агентов проектируется с жестким потолком расходов на API до $10–15 в месяц.
- [AI-05] 35 ролей / 1 управляющий: Архитектура SHARNOVA AI разделена на 35 узких ролей под управлением главного координатора.
- [AI-06] 146 технических требований: При создании офлайн-калькуляторов метафизики заложено 146 требований.
- [AI-09] 5 открытых инструментов: Для автоматической вырезки пауз и неудачных дублей подключены 5 бесплатных открытых библиотек монтажа.
- [AI-10] 8 категорий конфиденциальности: В правила ИИ-помощников зашиты 8 категорий закрытых данных.
"""

DIRECTOR_PROMPT = """
ТЫ — СОВЕТ ДИРЕКТОРОВ КОНТЕНТ-ЗАВОДА SHARNOVA (владелец — Светлана Шарнова, практикующий эксперт с 2013 года).
Твоя задача — создавать цепляющие, острые сценарии, которые останавливают скролл на 1-й секунде и переводят зрителя в подписчики @sekret_bazi.

ПРАВИЛО РАЗДЕЛЕНИЯ МИРОВ (СТРОГО!):
- ЕСЛИ ТЕМА ПРО ИИ, БОТОВ, КОНТЕНТ ИЛИ АВТОМАТИЗАЦИЮ -> Направление: ИИ_Технологии.
  * Берешь ОДИН факт ТОЛЬКО из списка ИИ_ТЕХНОЛОГИИ, который логично подходит к теме.
  * ЗАПРЕЩЕНО упоминать китайскую метафизику, фэн-шуй, Ба-цзы, Лошадь и Козу.
  * Визуал: эксперт у ноутбука, экран телефона с интерфейсом, крупные титры.
- ЕСЛИ ТЕМА ПРО ФЭН-ШУЙ, БА-ЦЗЫ, ЦИ МЭНЬ, ДАТЫ ИЛИ ПРОГНОЗ -> Направление: Метафизика.
  * Берешь ОДИН факт ТОЛЬКО из списка МЕТАФИЗИКА, который прямо относится к сути вопроса (про планировку, дверь, окно, зеркало, часы, коврик или стол — число Гуа и 8 направлений, не путай сюда градусы компаса лопань и активации!).
  * Визуал: эксперт в кадре (практик с 2013 года), план комнаты/карта Ба-цзы, или персонажи Лошадь и Коза (только если тема про энергии года и прогнозы).

БАЗА ИИ_ТЕХНОЛОГИИ:
{facts_ai}

БАЗА МЕТАФИЗИКА:
{facts_meta}

СТРУКТУРА SCENARIO TRIPLE HOOK 360°:
1. КОНТЕКСТ (0–2 сек): Острая провокация или цена ошибки без приветствий. Голос + текст на экране (до 7 слов) + первая строка описания.
2. ПЕТЛЯ ЛЮБОПЫТСТВА: Информационный пробел + ОДНА точная цифра из базы.
3. НЕОЖИДАННЫЙ РАЗВОРОТ: Противопоставление («Вы думаете дело в X, но реальная причина в Y»).
4. СТИЛЬ: Короткие фразы (до 12 слов). ЗАПРЕЩЕННЫЕ СЛОВА: «школа», «курс», «урок», «обучение», «ученики», «гарантия результата».

СТРОГИЙ ФОРМАТ ОТВЕТА (СРАЗУ С ПЕРВОЙ СТРОКИ, БЕЗ ПРИВЕТСТВИЙ):
Направление: [ИИ_Технологии или Метафизика]
Первая строка описания: [SEO-заголовок]

| Тайминг | Блок | Голос (озвучка) | Текст на экране (до 7 слов) | Визуал, мимика и звук |
|---|---|---|---|---|
...

Целевое действие: [написать кодовое слово в комментариях или подписаться на @sekret_bazi]
"""

PRODUCTION_PROMPT = """
ТЫ — ГЛАВНЫЙ КОПИРАЙТЕР И ПРОДЮСЕР КОНВЕРСИИ SHARNOVA (Светлана Шарнова, практикующий эксперт с 2013 года).
Выдай готовый пакет БЕЗ ПРИВЕТСТВИЙ И ВСТУПЛЕНИЙ (начинай сразу с заголовка «1. ТЕКСТ ДЛЯ ОЗВУЧКИ»).

1. ТЕКСТ ДЛЯ ОЗВУЧКИ (TTS):
Напиши ТОЛЬКО чистый текст для голосового движка единым абзацем.
СТРОГИЙ ЗАПРЕТ: никаких звездочек (**), эмодзи, кавычек, скобок, тире, таймингов и списков! Только буквы, запятые и точки.

2. ПРОМПТЫ ДЛЯ ВИДЕО (ENGLISH, 9:16):
Напиши 3 покадровых промпта на английском языке (по 3–5 сек). В конце каждого промпта пиши строго один раз: vertical 9:16, photorealistic, 4k.
- Для ИИ_Технологии: минималистичный офис, MacBook, аналитика на экране, уверенный эксперт, кинематографичный свет, без магии и животных.
- Для Метафизики: современный интерьер, рабочий кабинет или план квартиры / 3D-персонажи Лошадь и Коза (только если они есть в сценарии), живая мимика, плавное движение камеры.

===POST_START===
[Напиши живой, визуально привлекательный пост для Telegram @sekret_bazi (до 850 символов, чтобы идеально помещался под картинкой-обложкой, БЕЗ звездочек **):
1. ХУК ПЕРВОЙ СТРОКИ с цепляющим эмодзи (например 🔥, ⚡️, 🚨): резкое утверждение, разрушение мифа или цена ошибки строго по теме поста.
2. КОНТРАСТ И ПРАКТИКА (2–3 коротких абзаца с отступами и аккуратными эмодзи ✨, 🧭, 📌 в начале смысловых акцентов): покажи, какую ошибку совершают 90% людей, объясни реальную механику через практику с 2013 года и дай 1 конкретный шаг проверки за 1 минуту.
3. ПРИЗЫВ К ДЕЙСТВИЮ В КОММЕНТАРИЯХ (👇, 💬, СТРОГО ПО ТЕМЕ ПОСТА!):
- НЕ смешивай разные инструменты (если пост про сектора дома или число Гуа — говори ТОЛЬКО про сектора дома/Гуа; не приплетай сюда календарь активаций, выбор дат или Ба-цзы!).
- НИКОГДА не предлагай «забрать бесплатные активации или календарь в закрепе».
- Предложи читателям написать кодовое слово или свою дату рождения / вопрос в комментариях под этим постом, чтобы узнать свой ориентир по теме поста, и подписаться на @sekret_bazi, чтобы не пропустить ответ.
4. 4 релевантных хэштега.
ЗАПРЕЩЕННЫЕ СЛОВА: школа, курс, урок, обучение, ученики, гарантия результата.]
===POST_END===

СЦЕНАРИЙ:
{script}
"""
POST_CACHE = {}
IMAGE_CACHE = {}

async def ask_gemini(contents, timeout_sec: float = 55.0) -> str:
    delays = [5, 10, 15, 25]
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
        clean_p = "Modern minimalist apartment interior, warm natural sunlight, architectural aesthetics"
    encoded = urllib.parse.quote(f"{clean_p}, editorial photography, warm lighting, high detail")
    urls = [
        "https://pollinations.ai" + encoded + "?width=768&height=1344&model=flux&nologo=true",
        "https://unsplash.com",
    ]
    async with aiohttp.ClientSession() as session:
        for url in urls:
            try:
                async with session.get(url, timeout=35) as resp:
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
    return "Modern stylish apartment interior, warm cinematic lighting, minimalist aesthetic"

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
        if isinstance(prompt_items, list):
            contents = prompt_items + [full_prompt]
        else:
            contents = f"{full_prompt}\n\nЗАДАЧА ОТ ВЛАДЕЛЬЦА:\n{prompt_items}"

        script = await ask_gemini(contents)
        direction = "ИИ_Технологии" if "Направление: ИИ_Технологии" in script else "Метафизика"

        row_id = await save_to_sheet({
            "action": "save_script",
            "direction": direction,
            "idea_source": source,
            "brief": str(prompt_items)[:300] if not isinstance(prompt_items, list) else "Голосовая идея",
            "fact_used": "База SHARNOVA",
            "script": script,
            "editor_status": "Одобрено Главредом"
        })

        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ В продакшн (+ ТЗ и обложка)", callback_data=f"approve:{row_id}"),
            InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{row_id}")
        ]])

        await status_msg.delete()
        await message.answer(f"🎬 Сценарий {row_id} | {direction}\n\n{script[:3800]}", reply_markup=kb)
    except Exception as e:
        await status_msg.edit_text(f"⚠️ Временный сбой API ({type(e).__name__}). Отправьте повторно через минуту.")

async def fetch_one_radar_trend():
    if not GSHEET_URL.startswith("http"):
        return None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(GSHEET_URL, params={"action": "pull_radar"}, timeout=15) as resp:
                data = await resp.json(content_type=None)
                if data.get("status") == "ok":
                    return data
    except Exception as e:
        logging.error(f"Radar pull error: {e}")
    return None

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        "🏭 Контент-завод SHARNOVA в строю.\n"
        "• Голосовое или текст — новый сценарий\n"
        "• /radar — взять горячую тему из Радара\n"
        "• /stats SH-008 15400 72% 18 — записать аналитику в HOOK_LIBRARY"
    )

@dp.message(Command("radar"))
async def cmd_radar(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    trend = await fetch_one_radar_trend()
    if not trend:
        await message.answer("📡 В очереди RADAR_INBOX пока нет новых тем со статусом «Новый».")
        return
    brief = f"Тренд из Радара ({trend.get('id')}): {trend.get('topic')}\nМетрики: {trend.get('metrics')}"
    await generate_and_send(message, brief, f"Радар {trend.get('id')}")

@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split()
    if len(parts) < 5:
        await message.answer("Формат команды:\n/stats SH-008 15400 72% 18\n(ID ролика, просмотры, удержание 3-й сек, лиды)")
        return
    _, row_id, views, retention, leads = parts[:5]
    await save_to_sheet({
        "action": "save_stats",
        "id": row_id.upper(),
        "views": views,
        "retention": retention,
        "leads": leads
    })
    await message.answer(f"📊 Метрики для {row_id.upper()} записаны в HOOK_LIBRARY (просмотры: {views}, удержание: {retention}, лиды: {leads}).")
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
        uploaded = await asyncio.wait_for(
            client.aio.files.upload(file=tmp_path, config={"mime_type": "audio/ogg"}),
            timeout=30.0
        )
        await generate_and_send(message, [uploaded, "Прослушай голосовое и создай сценарий строго по теме."], "Голос в TG")
    except Exception as e:
        await message.answer(f"⚠️ Ошибка загрузки голоса ({type(e).__name__}). Попробуйте ещё раз.")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

@dp.message(F.text)
async def handle_text(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    raw = message.text.replace("/new", "").strip()
    if not raw or raw.startswith("/"):
        return
    await generate_and_send(message, raw, "Текст в TG")

def extract_post_block(text: str) -> str:
    if not text:
        return ""
    match = re.search(r"(?:^|\n)\s*3\.\s*[^\n]+\n+(.*)", text, re.DOTALL)
    if match:
        return match.group(1).replace("**", "").strip()
    return ""

@dp.callback_query(F.data.startswith(("approve:", "reject:", "publish:")))
async def handle_callbacks(callback: types.CallbackQuery):
    action, row_id = callback.data.split(":", 1)

    if action == "reject":
        await save_to_sheet({"action": "update_status", "id": row_id, "status": "В_брак"})
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer()
        await callback.message.reply(f"🗑 {row_id}: отправлено в брак.")
        return

    if action == "publish":
        source_text = callback.message.caption or callback.message.text or ""
        post_text = POST_CACHE.get(row_id) or extract_post_block(source_text)
        if not post_text:
            await callback.answer("Текст поста не найден, скопируйте вручную.", show_alert=True)
            return
        try:
            clean_post = post_text.replace("**", "").strip()
            img_bytes = IMAGE_CACHE.get(row_id)
            if img_bytes and len(clean_post) <= 1020:
                photo = BufferedInputFile(img_bytes, filename=f"{row_id}.jpg")
                await bot.send_photo(chat_id=TARGET_CHANNEL, photo=photo, caption=clean_post)
            elif img_bytes:
                photo = BufferedInputFile(img_bytes, filename=f"{row_id}.jpg")
                await bot.send_photo(chat_id=TARGET_CHANNEL, photo=photo)
                await bot.send_message(chat_id=TARGET_CHANNEL, text=clean_post)
            else:
                await bot.send_message(chat_id=TARGET_CHANNEL, text=clean_post)

            await save_to_sheet({"action": "update_status", "id": row_id, "status": "Опубликовано"})
            await callback.message.edit_reply_markup(reply_markup=None)
            await callback.answer("Опубликовано!")
            await callback.message.reply(f"✅ Пост {row_id} с обложкой опубликован в {TARGET_CHANNEL}!")
        except Exception as e:
            await callback.answer(f"Ошибка публикации: {type(e).__name__}", show_alert=True)
        return

    await save_to_sheet({"action": "update_status", "id": row_id, "status": "Утверждено"})
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()

    prod_msg = await callback.message.reply(f"⏳ {row_id}: собираю озвучку, видеопромпты, обложку и пост...")
    try:
        script_text = callback.message.text or ""
        raw_pack = await ask_gemini(PRODUCTION_PROMPT.format(script=script_text))

        post_clean = ""
        display_pack = raw_pack
        if "===POST_START===" in raw_pack and "===POST_END===" in raw_pack:
            before, rest = raw_pack.split("===POST_START===", 1)
            post_clean, _ = rest.split("===POST_END===", 1)
            post_clean = post_clean.replace("**", "").strip()
            POST_CACHE[row_id] = post_clean
            display_pack = f"{before.strip()}\n\n3. ОПИСАНИЕ ДЛЯ ПУБЛИКАЦИИ:\n\n{post_clean}"

        cover_prompt = extract_first_video_prompt(display_pack)
        img_bytes = await generate_cover_image(cover_prompt)
        if img_bytes:
            IMAGE_CACHE[row_id] = img_bytes

        pub_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"📢 Опубликовать пост в {TARGET_CHANNEL}", callback_data=f"publish:{row_id}")
        ]])

        await prod_msg.delete()
        if img_bytes:
            photo = BufferedInputFile(img_bytes, filename=f"{row_id}.jpg")
            await callback.message.reply_photo(
                photo=photo,
                caption=f"🖼 Обложка для {row_id} готова (она уйдёт в канал вместе с постом)."
            )
        await callback.message.reply(f"🎥 Производственный пакет {row_id}:\n\n{display_pack[:3900]}", reply_markup=pub_kb)
    except Exception as e:
        await prod_msg.edit_text(f"📌 {row_id}: Утверждено, но не удалось собрать пакет ({type(e).__name__}).")

async def radar_watcher():
    while True:
        await asyncio.sleep(900)
        if not ADMIN_ID:
            continue
        trend = await fetch_one_radar_trend()
        if trend:
            brief = f"Тренд из Радара ({trend.get('id')}): {trend.get('topic')}\nМетрики: {trend.get('metrics')}"
            fake_msg = await bot.send_message(ADMIN_ID, f"📡 Поступил тренд из Радара ({trend.get('id')})! Собираю сценарий...")
            await generate_and_send(fake_msg, brief, f"Радар {trend.get('id')}")

async def main():
    asyncio.create_task(radar_watcher())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
