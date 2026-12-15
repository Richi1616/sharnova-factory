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

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)

MODELS = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]

LOCAL_FACTS = {
    "Метафизика": [
        "[MET-01] С 2013 года (13 лет): Практикующий эксперт в китайской метафизике с 2013 года: Ба-цзы, фэн-шуй, Ци Мэнь Дунь Цзя, Сюань Кун Да Гуа и выбор дат.",
        "[MET-02] 24 направления по 15°: Компас лопань делит круг на 24 горы по 15 градусов каждая. Просто знать, что дверь выходит на юг, недостаточно.",
        "[MET-03] 180 лет / 9 периодов по 20 лет: С 2024 по 2043 год идет 9-й период Огня, карту дома в Летящих звездах строят заново.",
        "[MET-04] 8 иероглифов (4 столпа): Карта рождения Ба-цзы состоит из 8 иероглифов. Животное года — это всего 1 из 8 позиций.",
        "[MET-05] 60 комбинаций: 10 Небесных стволов и 12 Земных ветвей образуют цикл из 60 комбинаций.",
        "[MET-06] 3 слоя / 9 дворцов: В каждом из 9 дворцов оцениваются сразу 3 звезды: периода, горная и водная.",
        "[MET-07] 64 гексаграммы: В Сюань Кун Да Гуа дверь, кровать и стол соотносятся с 64 гексаграммами по точному градусу.",
        "[MET-08] 18 раскладов (9 Ян + 9 Инь): В часовом Ци Мэнь используются 18 раскладов и 1080 вариантов карты.",
        "[MET-09] 12 двухчасовок / сдвиг в 23:00: Час Крысы начинается в 23:00 по истинному солнечному времени.",
        "[MET-11] 8 направлений (4 + 4): По числу Гуа в доме есть 4 благоприятных направления и 4 неблагоприятных."
    ],
    "ИИ_Технологии": [
        "[AI-01] 4 языка / хостинг $0: Telegram-бот BaZiNatal строит карту Ба-цзы на 4 языках на бесплатном сервере.",
        "[AI-02] Просмотры в 5–10 раз выше подписчиков: Радар трендов отбирает ролики с органическим ростом в 5–10 раз выше базы.",
        "[AI-04] До $10–15 в месяц: Инфраструктура ИИ-агентов работает с жестким потолком расходов до $10–15 в месяц.",
        "[AI-05] 35 ролей / 1 управляющий: Архитектура SHARNOVA AI разделена на 35 узких ролей.",
        "[AI-06] 146 требований: В офлайн-калькуляторах метафизики заложено 146 функциональных требований."
    ]
}

SKILL_TRIPLE_HOOK = """
ТЫ — СЦЕНАРИСТ SHARNOVA. ПИШЕШЬ ПО СТАНДАРТУ TRIPLE HOOK 360°.
1. КОНТЕКСТ (0–2 сек): Сразу назови тему. ЗАПРЕЩЕНЫ приветствия («Привет») и вода. Выдается в 3 каналах: голос, текст на экране (до 7 слов), первая строка описания.
2. ПЕТЛЯ ЛЮБОПЫТСТВА: Информационный пробел с ОБЯЗАТЕЛЬНОЙ ЦИФРОЙ из брифа. Запрещено выдумывать цифры.
3. НЕОЖИДАННЫЙ РАЗВОРОТ: Жесткое противопоставление («Вы думаете проблема в X, но причина в Y»).
СТИЛЬ: Практикующий эксперт (с 2013 года). ЗАПРЕЩЕНЫ слова: «школа», «курс», «урок», «обучение», «ученики». Короткие фразы (до 12 слов).
ФОРМАТ:
1. Первая строка описания: [текст]
2. Таблица сценария (Тайминг | Блок | Голос | Экран до 7 слов | Визуал, мимика и звук для Лошади и Козы).
3. Целевое действие в конце (кодовое слово / @sekret_bazi).
"""

async def ask_gemini(contents, timeout_sec: float = 45.0) -> str:
    last_err = None
    for attempt in range(3):
        model_name = MODELS[attempt % len(MODELS)]
        try:
            resp = await asyncio.wait_for(
                client.aio.models.generate_content(model=model_name, contents=contents),
                timeout=timeout_sec
            )
            return resp.text
        except Exception as e:
            last_err = e
            await asyncio.sleep(3)
    raise last_err

async def save_to_sheet(payload: dict) -> str:
    if GSHEET_URL.startswith("http"):
        try:
            short_payload = {k: str(v)[:500] for k, v in payload.items()}
            async with aiohttp.ClientSession() as session:
                async with session.get(GSHEET_URL, params=short_payload, timeout=12) as resp:
                    data = await resp.json(content_type=None)
                    return data.get("id", "SH-NEW")
        except Exception as e:
            logging.error(f"Sheet error: {e}")
    return "SH-LOCAL"

async def run_pipeline(message: types.Message, direction: str, topic: str, source: str):
    status_msg = await message.answer(f"⏳ ({direction}) Шаг 1/3: Стратег подбирает факт по теме «{topic}»...")
    try:
        facts_text = "\n".join(LOCAL_FACTS.get(direction, LOCAL_FACTS["Метафизика"]))
        brief = await ask_gemini(
            f"Ты Контент-стратег SHARNOVA. Тема: {topic}. Выбери ОДИН факт с цифрой из списка:\n{facts_text}\nСделай короткий бриф (ЦА, боль, кодовое слово, выбранная цифра, угол подачи с Лошадью и Козой)."
        )

        await status_msg.edit_text("✍️ Шаг 2/3: Сценарист пишет Triple Hook 360°...")
        script = await ask_gemini(f"{SKILL_TRIPLE_HOOK}\n\nБРИФ:\n{brief}\n\nНапиши 1 сильный сценарий Reels.")

        await status_msg.edit_text("🛡 Шаг 3/3: Главред проверяет по чек-листу...")
        verdict = await ask_gemini(
            f"Проверь сценарий: нет ли приветствий, есть ли цифра из брифа, есть ли противопоставление, нет ли слов школа/курс/урок/обучение/ученики. Ответь APPROVED или напиши правку.\n\n{script}"
        )

        editor_status = "Одобрено Главредом" if "APPROVED" in verdict.upper() else f"Правка: {verdict[:80]}"
        row_id = await save_to_sheet({
            "action": "save_script",
            "direction": direction,
            "idea_source": source,
            "brief": brief,
            "fact_used": "База SHARNOVA",
            "script": script,
            "editor_status": editor_status
        })

        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ В продакшн", callback_data=f"approve:{row_id}"),
            InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{row_id}")
        ]])

        await status_msg.delete()
        await message.answer(f"🎬 Готов сценарий {row_id} ({direction})\n🛡 {editor_status}\n\n{script[:3500]}", reply_markup=kb)
    except Exception as e:
        await status_msg.edit_text(f"❌ Ошибка: {type(e).__name__}: {str(e)[:400]}")

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer("🏭 Контент-завод SHARNOVA готов!\n\nОтправьте голосовое сообщение или напишите идею обычным текстом.")

@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    wait_msg = await message.answer("🎙 Расшифровываю голос...")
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
        prompt = (
            "Прослушай голосовое. Определи направление (строго Метафизика или ИИ_Технологии) "
            "и сформулируй тему ролика в 5-10 слов. Ответь СТРОГО в формате: Направление | Тема"
        )
        parsed = await ask_gemini([uploaded, prompt], timeout_sec=60.0)
        if "|" in parsed:
            direction, topic = [x.strip() for x in parsed.split("|", 1)]
        else:
            direction, topic = "Метафизика", parsed.strip()

        if direction not in ("Метафизика", "ИИ_Технологии"):
            direction = "Метафизика"
        await wait_msg.delete()
        await run_pipeline(message, direction, topic, "Голос в TG")
    except Exception as e:
        await wait_msg.edit_text(f"❌ Ошибка голоса: {type(e).__name__}: {str(e)[:300]}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

@dp.message(F.text)
async def handle_text(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    raw = message.text.replace("/new", "").strip()
    if "|" in raw:
        direction, topic = [x.strip() for x in raw.split("|", 1)]
    else:
        parsed = await ask_gemini(
            f"Определи направление для темы Reels (строго Метафизика или ИИ_Технологии): «{raw}». Ответь одним словом."
        )
        direction = "ИИ_Технологии" if "ИИ" in parsed else "Метафизика"
        topic = raw
    await run_pipeline(message, direction, topic, "Текст в TG")

@dp.callback_query(F.data.startswith(("approve:", "reject:")))
async def handle_approval(callback: types.CallbackQuery):
    action, row_id = callback.data.split(":")
    new_status = "Утверждено" if action == "approve" else "В_брак"
    await save_to_sheet({"action": "update_status", "id": row_id, "status": new_status})
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply(f"📌 Статус сценария {row_id}: {new_status}")
    await callback.answer()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
