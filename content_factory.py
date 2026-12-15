import os
import tempfile
import asyncio
import logging
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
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
- [MET-02] 24 направления по 15°: Компас лопань делит круг на 24 горы по 15 градусов каждая. Просто знать, что дверь выходит на юг, недостаточно.
- [MET-03] 180 лет / 9 периодов по 20 лет: С 2024 по 2043 год идет 9-й период Огня, карту дома в Летящих звездах строят заново.
- [MET-04] 8 иероглифов (4 столпа): Карта рождения Ба-цзы состоит из 8 иероглифов. Животное года — это всего 1 из 8 позиций.
- [MET-05] 60 комбинаций: 10 Небесных стволов и 12 Земных ветвей образуют цикл из 60 комбинаций.
- [MET-06] 3 слоя / 9 дворцов: В каждом из 9 дворцов оцениваются сразу 3 звезды: периода, горная и водная.
- [MET-07] 64 гексаграммы: В Сюань Кун Да Гуа дверь, кровать и стол соотносятся с 64 гексаграммами по точному градусу.
- [MET-08] 18 раскладов (9 Ян + 9 Инь): В часовом Ци Мэнь используются 18 раскладов и 1080 вариантов карты.
- [MET-09] 12 двухчасовок / сдвиг в 23:00: Час Крысы начинается в 23:00 по истинному солнечному времени.
- [MET-11] 8 направлений (4 + 4): По числу Гуа в доме есть 4 благоприятных направления и 4 неблагоприятных.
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
ТЫ — СОВЕТ ДИРЕКТОРОВ КОНТЕНТ-ЗАВОДА SHARNOVA:
1. МАРКЕТОЛОГ-ПРОДЮСЕР: Определяет сегмент аудитории, боль и мягкий перевод на продукт/канал (@sekret_bazi, календарь активаций, прогноз 2027, аудит, ИИ-система).
2. КОПИРАЙТЕР-СЦЕНАРИСТ: Пишет по стандарту SHARNOVA TRIPLE HOOK 360°.
3. РЕЖИССЕР: Прописывает визуал, мимику и звук.
4. ГЛАВРЕД: Жестко блокирует стоп-слова и выдуманные цифры.

ПРАВИЛО РАЗДЕЛЕНИЯ МИРОВ (СТРОГО!):
- ЕСЛИ ТЕМА ПРО ИИ, БОТОВ, КОНТЕНТ ИЛИ АВТОМАТИЗАЦИЮ -> Направление: ИИ_Технологии.
  * Берешь факты ТОЛЬКО из списка ИИ_ТЕХНОЛОГИИ.
  * ЗАПРЕЩЕНО упоминать китайскую метафизику, фэн-шуй, Ба-цзы, Лошадь и Козу.
  * Визуал: эксперт у ноутбука, экран телефона с ботом, крупные титры, динамичный монтаж, звук кликов и уведомлений.
- ЕСЛИ ТЕМА ПРО ФЭН-ШУЙ, БА-ЦЗЫ, ЦИ МЭНЬ, ДАТЫ ИЛИ ПРОГНОЗ -> Направление: Метафизика.
  * Берешь факты ТОЛЬКО из списка МЕТАФИЗИКА.
  * Визуал: эксперт в кадре (практик с 2013 года), план квартиры/карта Ба-цзы, или персонажи Лошадь и Коза (только если тема про энергии года и прогнозы).

БАЗА ИИ_ТЕХНОЛОГИИ:
{facts_ai}

БАЗА МЕТАФИЗИКА:
{facts_meta}

СТРУКТУРА SCENARIO TRIPLE HOOK 360°:
1. КОНТЕКСТ (0–2 сек): Сразу тема и польза без приветствий («Привет» запрещено). В 3 каналах: голос + экран (до 7 слов) + первая строка описания.
2. ПЕТЛЯ ЛЮБОПЫТСТВА: Информационный пробел + ОДНА точная цифра строго из нужного списка. Выдумывать цифры запрещено.
3. НЕОЖИДАННЫЙ РАЗВОРОТ: Противопоставление («Вы думаете дело в X, но причина в Y»).
4. СТИЛЬ: Короткие фразы (до 12 слов). ЗАПРЕЩЕННЫЕ СЛОВА: «школа», «курс», «урок», «обучение», «ученики», «гарантия результата».

ФОРМАТ ОТВЕТА (БЕЗ ЛИШНИХ ВСТУПЛЕНИЙ):
Направление: [ИИ_Технологии или Метафизика]
Первая строка описания: [SEO-заголовок]

| Тайминг | Блок | Голос (озвучка) | Текст на экране (до 7 слов) | Визуал, мимика и звук |
|---|---|---|---|---|
...

Целевое действие: [кодовое слово + @sekret_bazi]
"""

PRODUCTION_PROMPT = """
ТЫ — ВИДЕОИНЖЕНЕР И ПРОДЮСЕР МОНТАЖА SHARNOVA.
На основе утвержденного сценария ниже подготовь готовый производственный пакет для сборки ролика:

1. 🎙 ТЕКСТ ДЛЯ ОЗВУЧКИ (TTS):
Выпиши только живую речь диктора единым текстом, без скобок, таймингов и таблиц. Расставь короткие паузы знаком «...» и выдели логические акценты.

2. 🎥 ПРОМПТЫ ДЛЯ ГЕНЕРАЦИИ ВИДЕО (ENGLISH, 9:16 VERTICAL):
Напиши 3–4 покадровых промпта на английском языке для генерации видеоклипов (по 3–5 сек каждый, aspect ratio 9:16).
- Если направление ИИ_Технологии: современный минималистичный кадр, MacBook, нейросетевые интерфейсы, уверенный эксперт в стильной одежде, кинематографичный свет, без магии и животных.
- Если направление Метафизика: эстетичный интерьер, древний компас лопань / схемы или стилизованные 3D-персонажи Лошадь и Коза (если они есть в сценарии), четкая мимика и движение камеры.

3. 📝 ОПИСАНИЕ ДЛЯ ПУБЛИКАЦИИ:
Готовый пост с первой SEO-строкой, 3 короткими тезисами, призывом перейти в @sekret_bazi и 5 релевантными хэштегами (без стоп-слов: школа, курс, урок, обучение, ученики).

УТВЕРЖДЕННЫЙ СЦЕНАРИЙ:
{script}
"""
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

async def call_gsheet(payload: dict) -> dict:
    if GSHEET_URL.startswith("http"):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(GSHEET_URL, params=payload, timeout=15) as resp:
                    return await resp.json(content_type=None)
        except Exception as e:
            logging.error(f"Sheet error: {e}")
    return {}

async def save_to_sheet(payload: dict) -> str:
    safe_payload = {
        "action": payload.get("action", ""),
        "id": payload.get("id", ""),
        "status": payload.get("status", ""),
        "direction": payload.get("direction", ""),
        "idea_source": payload.get("idea_source", ""),
        "brief": str(payload.get("brief", ""))[:300],
        "fact_used": "База SHARNOVA",
        "script": str(payload.get("script", ""))[:1400],
        "editor_status": payload.get("editor_status", "")
    }
    data = await call_gsheet(safe_payload)
    return data.get("id", "SH-NEW") if data else "SH-LOCAL"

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
            "script": script,
            "editor_status": "Одобрено Главредом"
        })

        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ В продакшн (+ ТЗ на видео)", callback_data=f"approve:{row_id}"),
            InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{row_id}")
        ]])

        await status_msg.delete()
        await message.answer(f"🎬 Сценарий {row_id} | {direction}\n\n{script[:3800]}", reply_markup=kb)
    except Exception as e:
        await status_msg.edit_text(f"⚠️ Временный сбой API ({type(e).__name__}). Отправьте повторно через минуту.")

async def fetch_one_radar_trend():
    data = await call_gsheet({"action": "pull_radar"})
    if data.get("status") == "ok":
        return data
    return None

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        "🏭 Контент-завод SHARNOVA в строю.\n"
        "• Отправьте голос или текст — соберу сценарий.\n"
        "• /radar — взять свежий тренд из RADAR_INBOX.\n"
        "• /stats SH-007 15400 72% 18 — записать аналитику в HOOK_LIBRARY."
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
    parts = message.text.split()
    if len(parts) < 5:
        await message.answer("📊 Формат команды:\n/stats SH-007 15400 72% 18\n(ID ролика, просмотры, удержание на 3-й сек, лиды)")
        return
    _, row_id, views, retention, leads = parts[:5]
    await call_gsheet({
        "action": "save_stats",
        "id": row_id.upper(),
        "views": views,
        "retention": retention,
        "leads": leads
    })
    await message.answer(f"📈 Метрики для {row_id.upper()} записаны в HOOK_LIBRARY:\n👁 Просмотры: {views} | ⏱ Удержание: {retention} | 🎯 Лиды: {leads}")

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

@dp.message(F.text & ~F.text.startswith("/"))
async def handle_text(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    await generate_and_send(message, message.text.strip(), "Текст в TG")

@dp.callback_query(F.data.startswith(("approve:", "reject:")))
async def handle_approval(callback: types.CallbackQuery):
    action, row_id = callback.data.split(":")
    new_status = "Утверждено" if action == "approve" else "В_брак"
    await save_to_sheet({"action": "update_status", "id": row_id, "status": new_status})
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()

    if action == "reject":
        await callback.message.reply(f"🗑 {row_id}: отправлено в брак.")
        return

    prod_msg = await callback.message.reply(f"📌 {row_id}: Утверждено! Готовлю текст для озвучки, видеопромпты и пост...")
    try:
        script_text = callback.message.text or ""
        pack = await ask_gemini(PRODUCTION_PROMPT.format(script=script_text))
        pub_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"📢 Опубликовать пост в {TARGET_CHANNEL}", callback_data=f"publish:{row_id}")
        ]])
        await prod_msg.edit_text(f"🎥 Производственный пакет {row_id}:\n\n{pack[:3900]}", reply_markup=pub_kb)
    except Exception as e:
        await prod_msg.edit_text(f"📌 {row_id}: Утверждено, но не удалось собрать видеопакет ({type(e).__name__}).")

@dp.callback_query(F.data.startswith("publish:"))
async def handle_publish(callback: types.CallbackQuery):
    _, row_id = callback.data.split(":")
    full_text = callback.message.text or ""
    marker = "ОПИСАНИЕ ДЛЯ ПУБЛИКАЦИИ:"
    post_text = full_text.split(marker, 1)[1].strip() if marker in full_text else full_text
    try:
        await bot.send_message(TARGET_CHANNEL, post_text)
        await save_to_sheet({"action": "update_status", "id": row_id, "status": "Опубликовано"})
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer("✅ Опубликовано в канал!")
        await callback.message.reply(f"📢 Пост по {row_id} опубликован в {TARGET_CHANNEL}, статус в таблице обновлён.")
    except Exception as e:
        await callback.answer(f"Ошибка публикации: {type(e).__name__}", show_alert=True)

async def radar_watcher():
    while True:
        await asyncio.sleep(900)
        if not ADMIN_ID:
            continue
        trend = await fetch_one_radar_trend()
        if trend:
            brief = f"Тренд из Радара ({trend.get('id')}): {trend.get('topic')}\nМетрики: {trend.get('metrics')}"
            fake_msg = await bot.send_message(ADMIN_ID, f"📡 Поступил горячий тренд из Радара ({trend.get('id')})! Собираю сценарий...")
            await generate_and_send(fake_msg, brief, f"Радар {trend.get('id')}")

async def main():
    asyncio.create_task(radar_watcher())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
