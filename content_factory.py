import os
import asyncio
import logging
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from google import genai

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("FACTORY_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GSHEET_URL = os.getenv("GSHEET_FACTORY_URL")
ADMIN_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)

MODEL_WRITER = "gemini-4-hydrogen"
MODEL_EDITOR = "gemini-3.5-flash-lite"

SKILL_TRIPLE_HOOK = """
ТЫ — СЦЕНАРИСТ КОНТЕНТ-ЗАВОДА SHARNOVA. ПИШЕШЬ ПО СТАНДАРТУ TRIPLE HOOK 360°.

ОБЯЗАТЕЛЬНАЯ СТРУКТУРА (НЕЛЬЗЯ ИСКЛЮЧАТЬ НИ ОДИН ЭЛЕМЕНТ):
1. КОНТЕКСТ (0–2 сек): Сразу назови тему и пользу. ЗАПРЕЩЕНЫ приветствия («Привет», «Всем привет») и вода («Сейчас расскажу лайфхак»). Выдается в 3 каналах: голос, текст на экране (до 7 слов), первая строка описания.
2. ПЕТЛЯ ЛЮБОПЫТСТВА: Информационный пробел с ОБЯЗАТЕЛЬНОЙ ТВЕРДОЙ ЦИФРОЙ из переданной базы фактов. ЗАПРЕЩЕНО выдумывать цифры.
3. НЕОЖИДАННЫЙ РАЗВОРОТ: Противопоставление («Вы думаете проблема в X, но причина в Y» / «Все смотрят на X, но упускают Y»).

TONE OF VOICE SHARNOVA:
- Позиция практикующего эксперта (с 2013 года).
- ЗАПРЕЩЕННЫЕ СЛОВА: «школа», «курс», «урок», «обучение», «ученики», «гарантия результата».
- Короткие фразы: 1 фраза = 1 мысль (до 12 слов), разговорный, уверенный стиль.

ФОРМАТ ВЫДАЧИ:
1. Первая строка описания: [текст с ключевыми словами]
2. Таблица сценария (Тайминг | Блок | Голос | Экран до 7 слов | Визуал, мимика и звук для Видеокреатора/персонажей Лошадь и Коза).
3. Целевое действие в конце (кодовое слово в комментарии / переход в @sekret_bazi).
"""

async def fetch_facts(direction: str) -> list:
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{GSHEET_URL}?action=get_facts&direction={direction}") as resp:
            data = await resp.json()
            return data.get("facts", [])

async def save_to_sheet(payload: dict) -> str:
    async with aiohttp.ClientSession() as session:
        async with session.post(GSHEET_URL, json=payload) as resp:
            data = await resp.json()
            return data.get("id", "SH-NEW")

async def run_agents_pipeline(direction: str, topic: str) -> dict:
    facts = await fetch_facts(direction)
    facts_text = "\n".join([f"- [{f['id']}] {f['number']}: {f['description']}" for f in facts])

    strategist_prompt = f"""
    Ты Контент-стратег SHARNOVA. Направление: {direction}. Тема: {topic}.
    Выбери ОДИН наиболее подходящий факт с цифрой из списка ниже (не выдумывай свой!):
    {facts_text}

    Сформируй короткий бриф (4 пункта):
    1. Сегмент ЦА и его острая боль.
    2. Коммерческая цель и кодовое слово в финале.
    3. Выбранный факт и точная цифра для Петли любопытства.
    4. Угол подачи (с Лошадью и Козой или экспертный разбор).
    """
    brief_resp = client.models.generate_content(model=MODEL_WRITER, contents=strategist_prompt)
    brief = brief_resp.text

    feedback = ""
    script = ""
    editor_status = "Одобрено"

    for attempt in range(2):
        writer_prompt = f"""
        {SKILL_TRIPLE_HOOK}

        БРИФ ОТ СТРАТЕГА:
        {brief}

        {f'ПРАВКИ ОТ ГЛАВРЕДА (ИСПРАВЬ ОБЯЗАТЕЛЬНО): {feedback}' if feedback else ''}
        Напиши 1 лучший, максимально сильный сценарий Reels по таблице.
        """
        script_resp = client.models.generate_content(model=MODEL_WRITER, contents=writer_prompt)
        script = script_resp.text

        editor_prompt = f"""
        Ты Главный редактор SHARNOVA. Проверь сценарий по чек-листу:
        1. Нет ли приветствий («Привет») в начале?
        2. Есть ли в Петле любопытства точная цифра из брифа ({brief})?
        3. Есть ли четкий Неожиданный разворот (противопоставление)?
        4. Нет ли запрещенных слов («школа», «курс», «урок», «обучение», «ученики»)?

        СЦЕНАРИЙ:
        {script}

        Если всё идеально — ответь строго одним словом: APPROVED.
        Если есть ошибка — напиши кратко, что исправить.
        """
        editor_resp = client.models.generate_content(model=MODEL_EDITOR, contents=editor_prompt)
        verdict = editor_resp.text.strip()

        if "APPROVED" in verdict.upper():
            editor_status = "Одобрено Главредом"
            break
        else:
            feedback = verdict
            editor_status = f"После правки: {verdict[:100]}"

    return {
        "brief": brief,
        "script": script,
        "editor_status": editor_status
    }

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        "🏭 **Контент-завод SHARNOVA готов к работе.**\n\n"
        "Чтобы запустить цепочку агентов (Стратег → Сценарист Triple Hook 360° → Главред), отправьте команду:\n"
        "`/new Метафизика | Тема ролика`\n"
        "или\n"
        "`/new ИИ_Технологии | Тема ролика`",
        parse_mode="Markdown"
    )

@dp.message(Command("new"))
async def cmd_new(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return

    raw = message.text.replace("/new", "").strip()
    if "|" not in raw:
        await message.answer("⚠️ Формат: `/new Метафизика | Куда поставить ёлку`", parse_mode="Markdown")
        return

    direction, topic = [x.strip() for x in raw.split("|", 1)]
    wait_msg = await message.answer(f"⏳ Запускаю агентов по теме: *{topic}*...", parse_mode="Markdown")

    result = await run_agents_pipeline(direction, topic)

    row_id = await save_to_sheet({
        "action": "save_script",
        "direction": direction,
        "idea_source": "Ручной запуск в TG",
        "brief": result["brief"],
        "fact_used": "Из базы FACTS_AND_CASES",
        "script": result["script"],
        "editor_status": result["editor_status"]
    })

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ В продакшн", callback_data=f"approve:{row_id}"),
            InlineKeyboardButton(text="❌ В брак", callback_data=f"reject:{row_id}")
        ]
    ])

    await wait_msg.delete()
    await message.answer(
        f"🎬 **Готов сценарий `{row_id}`** ({direction})\n"
        f"🛡 Статус: {result['editor_status']}\n\n"
        f"{result['script'][:3500]}",
        reply_markup=kb,
        parse_mode="Markdown"
    )

@dp.callback_query(F.data.startswith(("approve:", "reject:")))
async def handle_approval(callback: types.CallbackQuery):
    action, row_id = callback.data.split(":")
    new_status = "Утверждено" if action == "approve" else "В_брак"

    await save_to_sheet({
        "action": "update_status",
        "id": row_id,
        "status": new_status
    })

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply(f"📌 Статус сценария `{row_id}` обновлен в таблице: **{new_status}**", parse_mode="Markdown")
    await callback.answer()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
