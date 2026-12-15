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
GSHEET_URL = os.getenv("GSHEET_FACTORY_URL", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)

MODEL_WRITER = "gemini-4-hydrogen"
MODEL_EDITOR = "gemini-3.5-flash-lite"

LOCAL_FACTS = {
    "Метафизика": [
        "[MET-01] С 2013 года (13 лет): Практикующий эксперт в китайской метафизике с 2013 года: Ба-цзы, фэн-шуй, Ци Мэнь Дунь Цзя, Сюань Кун Да Гуа и выбор дат.",
        "[MET-02] 24 направления по 15°: Компас лопань делит круг на 24 горы по 15 градусов каждая. Просто знать, что дверь выходит на юг, недостаточно для точных расчетов.",
        "[MET-03] 180 лет / 9 периодов по 20 лет: Полный цикл Сань Юань длится 180 лет. С 2024 по 2043 год идет 9-й период Огня, карту дома в Летящих звездах строят заново.",
        "[MET-04] 8 иероглифов (4 столпа): Карта рождения Ба-цзы состоит из 8 иероглифов. Животное года рождения — это всего 1 из 8 позиций карты.",
        "[MET-05] 60 уникальных комбинаций: 10 Небесных стволов и 12 Земных ветвей образуют цикл из 60 комбинаций, задающий ритм каждого года, месяца, дня и двухчасовки.",
        "[MET-06] 3 слоя / 9 дворцов: В карте Летящих звезд в каждом из 9 дворцов оцениваются сразу 3 звезды: периода, горная и водная.",
        "[MET-07] 64 гексаграммы: В системе Сюань Кун Да Гуа человек, дверь, кровать и рабочий стол соотносятся с 64 гексаграммами по точному градусу двери.",
        "[MET-08] 18 раскладов (9 Ян + 9 Инь): В часовом Ци Мэнь Дунь Цзя используются 18 базовых раскладов и 1080 вариантов энергетической карты.",
        "[MET-09] 12 двухчасовок / сдвиг в 23:00: Первая двухчасовка (час Крысы) начинается в 23:00 по истинному солнечному времени, а не в полночь по часам.",
        "[MET-10] 24 сезона / каждые 15° / 315°: Китайский солнечный год начинается в сезон Ли Чунь, когда Солнце достигает 315 градусов долготы.",
        "[MET-11] 8 направлений (4 + 4): По личному числу Гуа у каждого человека в доме есть 4 благоприятных направления и 4 неблагоприятных.",
        "[MET-12] 8 видов активаций: В практике применяются 8 видов активаций (включая Согревание денежной звезды, Благородных и Помощь Неба)."
    ],
    "ИИ_Технологии": [
        "[AI-01] 4 языка / хостинг $0: Telegram-бот BaZiNatal строит карту Ба-цзы на 4 языках и работает на бесплатном облачном сервере.",
        "[AI-02] Просмотры в 5–10 раз выше подписчиков: Алгоритм поиска трендов отбирает ролики, где просмотры превышают число подписчиков автора в 5–10 раз.",
        "[AI-03] 10 параметров анализа: Каждый вирусный ролик разбирается ИИ-агентом по 10 критериям: от первых секунд и удержания до коммерческого потенциала.",
        "[AI-04] До $10–15 в месяц: Инфраструктура ИИ-агентов проектируется с жестким потолком расходов на API до $10–15 в месяц.",
        "[AI-05] 35 ролей / 1 управляющий: Архитектура SHARNOVA AI разделена на 35 узких ролей под управлением главного координатора.",
        "[AI-06] 146 технических требований: При создании офлайн-калькуляторов метафизики заложено 146 требований, включая истинное солнечное время.",
        "[AI-07] 144 строки / 20 спорных: При оцифровке китайского первоисточника 1947 года сверка выявила 20 спорных фрагментов из 144.",
        "[AI-08] 52 ГБ на MacBook: Для генерации видео без оплаты кредитов на локальный компьютер развернута видеомодель объемом 52 ГБ.",
        "[AI-09] 5 открытых инструментов: Для автоматической вырезки пауз и неудачных дублей подключены 5 бесплатных открытых библиотек монтажа.",
        "[AI-10] 8 категорий конфиденциальности: В правила ИИ-помощников зашиты 8 категорий закрытых данных, которые запрещено передавать во внешние чаты."
    ]
}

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
async def fetch_facts(direction: str) -> str:
    if GSHEET_URL.startswith("http"):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{GSHEET_URL}?action=get_facts&direction={direction}", timeout=10) as resp:
                    if "application/json" in resp.headers.get("Content-Type", ""):
                        data = await resp.json()
                        facts = data.get("facts", [])
                        if facts:
                            return "\n".join([f"- [{f['id']}] {f['number']}: {f['description']}" for f in facts])
        except Exception as e:
            logging.warning(f"GSheet fetch fallback: {e}")

    items = LOCAL_FACTS.get(direction, LOCAL_FACTS["Метафизика"])
    return "\n".join([f"- {item}" for item in items])

async def save_to_sheet(payload: dict) -> str:
    if GSHEET_URL.startswith("http"):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(GSHEET_URL, json=payload, timeout=10) as resp:
                    if "application/json" in resp.headers.get("Content-Type", ""):
                        data = await resp.json()
                        return data.get("id", "SH-NEW")
        except Exception as e:
            logging.warning(f"GSheet save fallback: {e}")
    return "SH-LOCAL"

async def run_agents_pipeline(direction: str, topic: str) -> dict:
    facts_text = await fetch_facts(direction)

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
        "🏭 Контент-завод SHARNOVA готов к работе.\n\n"
        "Отправьте команду:\n"
        "/new Метафизика | Тема ролика\n"
        "или\n"
        "/new ИИ_Технологии | Тема ролика"
    )

@dp.message(Command("new"))
async def cmd_new(message: types.Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        return

    raw = message.text.replace("/new", "").strip()
    if "|" not in raw:
        await message.answer("⚠️ Формат: /new Метафизика | Куда поставить ёлку")
        return

    direction, topic = [x.strip() for x in raw.split("|", 1)]
    wait_msg = await message.answer(f"⏳ Запускаю агентов по теме: {topic}...")

    try:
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
            f"🎬 Готов сценарий {row_id} ({direction})\n"
            f"🛡 Статус: {result['editor_status']}\n\n"
            f"{result['script'][:3500]}",
            reply_markup=kb
        )
    except Exception as e:
        await wait_msg.edit_text(f"❌ Ошибка при генерации: {str(e)[:500]}")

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
    await callback.message.reply(f"📌 Статус сценария {row_id}: {new_status}")
    await callback.answer()

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
