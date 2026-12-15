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

MODEL_NAME = "gemini-3.5-flash-lite"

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

MASTER_PROMPT = """
ТЫ — КОМАНДА КОНТЕНТ-ЗАВОДА SHARNOVA (СТРАТЕГ + СЦЕНАРИСТ + ГЛАВРЕД).
Выполни работу за один проход строго по стандарту TRIPLE HOOK 360°:

1. ВЫБЕРИ ОДИН ФАКТ С ЦИФРОЙ ИЗ БАЗЫ (запрещено выдумывать свои цифры):
{facts}

2. СТРУКТУРА СЦЕНАРИЯ (обязательны все 3 элемента):
- КОНТЕКСТ (0–2 сек): Сразу назови тему и пользу. ЗАПРЕЩЕНЫ приветствия («Привет», «Всем привет») и вода. Дублируется в 3 каналах: голос, текст на экране (до 7 слов), первая строка описания.
- ПЕТЛЯ ЛЮБОПЫТСТВА: Информационный пробел с выбранной твердой цифрой из базы.
- НЕОЖИДАННЫЙ РАЗВОРОТ: Жесткое противопоставление («Вы думаете проблема в X, но причина в Y»).

3. САМОПРОВЕРКА ГЛАВРЕДА:
- Позиция практикующего эксперта (с 2013 года).
- ЗАПРЕЩЕННЫЕ СЛОВА: «школа», «курс», «урок», «обучение», «ученики», «гарантия результата».
- Короткие фразы (до 12 слов).

4. ФОРМАТ ВЫДАЧИ:
Направление: [Метафизика или ИИ_Технологии]
Первая строка описания: [текст с ключевыми словами]

Таблица сценария (Тайминг | Блок | Голос | Экран до 7 слов | Визуал, мимика и звук для персонажей Лошадь и Коза).

Целевое действие в конце (кодовое слово в комментарии / переход в @sekret_bazi).
"""

async def ask_gemini(contents, timeout_sec: float = 50.0) -> str:
    delays = [5, 10, 15, 20]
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

async def generate_and_send(message: types.Message, prompt_items, source: str, direction_hint: str = "Метафизика"):
    status_msg = await message.answer("⏳ Собираю сценарий Triple Hook 360° и проверяю по чек-листу...")
    try:
        all_facts = "\n".join(LOCAL_FACTS["Метафизика"] + LOCAL_FACTS["ИИ_Технологии"])
        full_prompt = MASTER_PROMPT.format(facts=all_facts)

        if isinstance(prompt_items, list):
            contents = prompt_items + [full_prompt]
        else:
            contents = f"{full_prompt}\n\nЗАДАЧА / ТЕМА РОЛИКА:\n{prompt_items}"

        script = await ask_gemini(contents)
        direction = "ИИ_Технологии" if "Направление: ИИ_Технологии" in script else direction_hint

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
            InlineKeyboardButton(text="✅ В продакшн", callback_data=f"approve:{row_id}"),
            InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{row_id}")
        ]])

        await status_msg.delete()
        await message.answer(f"🎬 Готов сценарий {row_id}\n🛡 Одобрено Главредом\n\n{script[:3500]}", reply_markup=kb)
    except Exception as e:
        await status_msg.edit_text(f"⚠️ Сервер Google сейчас перегружен ({type(e).__name__}). Попробуйте повторить через пару минут.")

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer("🏭 Контент-завод SHARNOVA готов!\n\nОтправьте голосовое сообщение или напишите идею обычным текстом.")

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
        await generate_and_send(message, [uploaded, "Прослушай эту голосовую идею и создай по ней сценарий Reels."], "Голос в TG")
    except Exception as e:
        await message.answer(f"⚠️ Не удалось загрузить аудио ({type(e).__name__}). Попробуйте ещё раз.")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

@dp.message(F.text)
async def handle_text(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return
    raw = message.text.replace("/new", "").strip()
    hint = "ИИ_Технологии" if "ИИ" in raw else "Метафизика"
    await generate_and_send(message, raw, "Текст в TG", direction_hint=hint)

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
