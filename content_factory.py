import asyncio
import io
import logging
import os
import random
import tempfile
from datetime import datetime

import aiohttp
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv
from google import genai

from cover_maker import generate_cover_image
from prompts_kb import (
    DIRECTOR_PROMPT,
    IDEA_PROMPT,
    POST_PROMPT,
    TECH_PROMPT,
    clean_words,
)

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def get_env_any(*names: str, default: str = "") -> str:
    for name in names:
        val = os.getenv(name, "").strip()
        if val:
            return val
    return default


BOT_TOKEN = get_env_any("BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN", "TG_TOKEN", "TOKEN")
GEMINI_API_KEY = get_env_any("GEMINI_API_KEY", "GOOGLE_API_KEY", "GENAI_API_KEY", "API_KEY")
GSHEET_URL = get_env_any("GSHEET_URL", "GSHEET_WEBHOOK_URL", "GOOGLE_SHEET_URL", "WEBHOOK_URL")
TARGET_CHANNEL = get_env_any("TARGET_CHANNEL", "CHANNEL_ID", "TELEGRAM_CHANNEL", default="@sekret_bazi")
ALLOWED_USER_ID = get_env_any("ALLOWED_USER_ID", "ADMIN_ID", "OWNER_ID")

MODEL_NAME = "gemini-3.5-flash-lite"

if not BOT_TOKEN or not GEMINI_API_KEY:
    available_keys = [k for k in os.environ.keys() if not k.startswith("RAILWAY_")]
    logger.error(f"Доступные переменные в Railway: {available_keys}")
    raise RuntimeError("Не заданы BOT_TOKEN или GEMINI_API_KEY в переменных окружения!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

DRAFTS: dict[str, dict] = {}


def is_authorized(user_id: int) -> bool:
    if not ALLOWED_USER_ID:
        return True
    return str(user_id) == str(ALLOWED_USER_ID)


async def ask_gemini(prompt: str) -> str:
    response = await asyncio.to_thread(
        ai_client.models.generate_content,
        model=MODEL_NAME,
        contents=prompt,
    )
    return clean_words(response.text or "")


async def transcribe_audio(file_bytes: bytes, mime_type: str = "audio/ogg") -> str:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name

    try:
        uploaded_file = await asyncio.to_thread(
            ai_client.files.upload,
            file=tmp_path,
            config={"mime_type": mime_type},
        )
        response = await asyncio.to_thread(
            ai_client.models.generate_content,
            model=MODEL_NAME,
            contents=[
                uploaded_file,
                "Сделай точную расшифровку этого голосового сообщения на русском языке. Выдай только распознанный текст.",
            ],
        )
        return clean_words(response.text or "")
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


async def save_to_gsheet(topic: str, script: str, status: str = "Сценарий готов") -> str:
    if not GSHEET_URL:
        return "local"
    payload = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "topic": topic[:250],
        "script": script[:4000],
        "status": status,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                GSHEET_URL,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    return str(data.get("row_id", "ok"))
    except Exception as e:
        logger.warning(f"Ошибка сохранения в Google Sheets: {e}")
    return "err"


def extended_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="💡 Идея: Метафизика"),
                KeyboardButton(text="🤖 Идея: ИИ и бизнес"),
            ],
            [
                KeyboardButton(text="🎲 Случайная тема"),
                KeyboardButton(text="✍️ Как дать своё задание"),
            ],
        ],
        resize_keyboard=True,
        input_field_placeholder="Напишите свою тему, запишите голос или нажмите кнопку...",
    )


def welcome_inline_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💡 Придумать идею (Метафизика)", callback_data="idea_cat:meta")],
            [InlineKeyboardButton(text="🤖 Придумать идею (ИИ и бизнес)", callback_data="idea_cat:ai")],
            [InlineKeyboardButton(text="🎲 Случайная сильная тема", callback_data="idea_cat:any")],
        ]
    )


def script_actions_kb(draft_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ В продакшн (+ обложка)", callback_data=f"prod:{draft_id}")],
            [InlineKeyboardButton(text="🔄 Переписать сценарий", callback_data=f"regen:{draft_id}")],
        ]
    )


def publish_actions_kb(draft_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"🚀 Опубликовать в {TARGET_CHANNEL}", callback_data=f"pub:{draft_id}")],
            [
                InlineKeyboardButton(text="🎨 Другая обложка", callback_data=f"newimg:{draft_id}"),
                InlineKeyboardButton(text="💡 Новая идея", callback_data="idea_cat:any"),
            ],
        ]
    )


async def run_script_pipeline(message: types.Message, topic: str):
    status_msg = await message.answer("⏳ Пишу сценарий и сохраняю в Google Таблицу...")
    script = await ask_gemini(DIRECTOR_PROMPT.format(topic=topic))
    row_id = await save_to_gsheet(topic, script)

    draft_id = str(random.randint(100000, 999999))
    DRAFTS[draft_id] = {"topic": topic, "script": script, "row_id": row_id}

    await status_msg.delete()
    await message.answer(
        f"🎬 **Сценарий готов** (строка в таблице: `{row_id}`)\n\n{script}",
        parse_mode="Markdown",
        reply_markup=script_actions_kb(draft_id),
    )


async def generate_idea_by_category(message: types.Message, category: str = "any"):
    wait_msg = await message.answer("💡 Подбираю сильную тему из базы знаний Светланы Шарновой...")
    if category == "meta":
        extra = "\nСТРОГОЕ УСЛОВИЕ: Придумай тему ТОЛЬКО по китайской метафизике (Фэн-шуй, Ба-цзы, число Гуа, 9 период)."
    elif category == "ai":
        extra = "\nСТРОГОЕ УСЛОВИЕ: Придумай тему ТОЛЬКО по ИИ-агентам, нейросетям и автоматизации для экспертов."
    else:
        extra = ""

    idea = await ask_gemini(IDEA_PROMPT + extra)
    await wait_msg.delete()
    await run_script_pipeline(message, idea)
@dp.message(Command("start", "menu", "help"))
async def cmd_start(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await message.answer(
        "👋 **Контент-завод Светланы Шарновой готов к работе!**\n\n"
        "Выберите любой удобный способ запустить выпуск:\n\n"
        "1️⃣ **Нажмите кнопку ниже**, если хотите, чтобы ИИ сам придумал сильную тему и написал сценарий.\n"
        "2️⃣ **Напишите свою тему текстом** прямо в этот чат (например: _«Как активировать сектор богатства в 9 периоде»_).\n"
        "3️⃣ **Запишите голосовое сообщение** со своими мыслями — я расшифрую его и превращу в сценарий и пост.",
        parse_mode="Markdown",
        reply_markup=extended_menu_kb(),
    )
    await message.answer(
        "👇 **Быстрый старт в одно нажатие:**",
        parse_mode="Markdown",
        reply_markup=welcome_inline_kb(),
    )


@dp.message(F.text == "✍️ Как дать своё задание")
async def cmd_how_to(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await message.answer(
        "✍️ **Как поставить свою задачу боту:**\n\n"
        "• **Короткая тема текстом:**\n"
        "  _«Разбор элемента Огня в 9 периоде для карьеры»_\n\n"
        "• **Идея по ИИ:**\n"
        "  _«Как ИИ-агент экономит эксперту 10 часов в неделю»_\n\n"
        "• **Голосовое сообщение:**\n"
        "  Просто надиктуйте 2–3 мысли своими словами — бот сам структурирует их, напишет сценарий, сделает пост и подберёт обложку 9:16.",
        parse_mode="Markdown",
        reply_markup=extended_menu_kb(),
    )


@dp.message(Command("idea"))
@dp.message(F.text.in_({"💡 Придумать тему и сценарий", "🎲 Случайная тема"}))
async def cmd_idea_any(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await generate_idea_by_category(message, "any")


@dp.message(F.text == "💡 Идея: Метафизика")
async def cmd_idea_meta(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await generate_idea_by_category(message, "meta")


@dp.message(F.text == "🤖 Идея: ИИ и бизнес")
async def cmd_idea_ai(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await generate_idea_by_category(message, "ai")


@dp.callback_query(F.data.startswith("idea_cat:"))
async def cb_idea_category(callback: types.CallbackQuery):
    if not is_authorized(callback.from_user.id):
        return
    category = callback.data.split(":", 1)[1]
    await callback.answer("Генерирую тему...")
    await generate_idea_by_category(callback.message, category)


@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    wait_msg = await message.answer("🎙 Расшифровываю голосовое сообщение...")
    media = message.voice or message.audio
    file_info = await bot.get_file(media.file_id)
    bio = io.BytesIO()
    await bot.download_file(file_info.file_path, bio)
    transcript = await transcribe_audio(bio.getvalue(), media.mime_type or "audio/ogg")
    await wait_msg.edit_text(f"📝 **Распознано:**\n_{transcript}_", parse_mode="Markdown")
    await run_script_pipeline(message, transcript)


@dp.message(F.text)
async def handle_text(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await run_script_pipeline(message, message.text)


@dp.callback_query(F.data.startswith("regen:"))
async def cb_regenerate_script(callback: types.CallbackQuery):
    draft_id = callback.data.split(":", 1)[1]
    draft = DRAFTS.get(draft_id)
    if not draft:
        await callback.answer("Черновик устарел, отправьте тему заново.", show_alert=True)
        return
    await callback.answer("Переписываю сценарий...")
    await run_script_pipeline(callback.message, draft["topic"])


@dp.callback_query(F.data.startswith("prod:"))
async def cb_production(callback: types.CallbackQuery):
    draft_id = callback.data.split(":", 1)[1]
    draft = DRAFTS.get(draft_id)
    if not draft:
        await callback.answer("Черновик не найден, создайте сценарий заново.", show_alert=True)
        return

    await callback.answer("Запускаю продакшн...")
    status_msg = await callback.message.answer(
        "⚙️ Готовлю текст озвучки, видеопромпты, пост для канала и уникальную обложку 9:16..."
    )

    script = draft["script"]
    tech_pack, clean_post = await asyncio.gather(
        ask_gemini(TECH_PROMPT.format(script=script)),
        ask_gemini(POST_PROMPT.format(script=script)),
    )

    if len(clean_post) > 950:
        clean_post = clean_post[:945].rsplit(" ", 1)[0] + "..."

    image_bytes, used_prompt = await generate_cover_image(clean_post, ask_gemini)

    draft["tech_pack"] = tech_pack
    draft["clean_post"] = clean_post
    draft["image_bytes"] = image_bytes

    await status_msg.delete()

    await callback.message.answer(
        f"🎥 **Производственный пакет (TTS и видео 9:16):**\n\n{tech_pack}",
        parse_mode="Markdown",
    )

    photo_file = BufferedInputFile(image_bytes, filename=f"cover_{draft_id}.jpg")
    await callback.message.answer_photo(
        photo=photo_file,
        caption=f"{clean_post}\n\n—\n🎨 *Промпт обложки: {used_prompt[:120]}*",
        parse_mode="Markdown",
        reply_markup=publish_actions_kb(draft_id),
    )


@dp.callback_query(F.data.startswith("newimg:"))
async def cb_new_image(callback: types.CallbackQuery):
    draft_id = callback.data.split(":", 1)[1]
    draft = DRAFTS.get(draft_id)
    if not draft or "clean_post" not in draft:
        await callback.answer("Сначала соберите производственный пакет.", show_alert=True)
        return

    await callback.answer("Рисую новую обложку по смыслу поста...")
    image_bytes, used_prompt = await generate_cover_image(draft["clean_post"], ask_gemini)
    draft["image_bytes"] = image_bytes

    photo_file = BufferedInputFile(image_bytes, filename=f"cover_{draft_id}_v2.jpg")
    await callback.message.answer_photo(
        photo=photo_file,
        caption=f"{draft['clean_post']}\n\n—\n🎨 *Новый промпт: {used_prompt[:120]}*",
        parse_mode="Markdown",
        reply_markup=publish_actions_kb(draft_id),
    )


@dp.callback_query(F.data.startswith("pub:"))
async def cb_publish(callback: types.CallbackQuery):
    draft_id = callback.data.split(":", 1)[1]
    draft = DRAFTS.get(draft_id)
    if not draft or "clean_post" not in draft or "image_bytes" not in draft:
        await callback.answer("Нет готового поста для публикации.", show_alert=True)
        return

    await callback.answer("Публикую в канал...")
    try:
        photo_file = BufferedInputFile(draft["image_bytes"], filename=f"post_{draft_id}.jpg")
        await bot.send_photo(
            chat_id=TARGET_CHANNEL,
            photo=photo_file,
            caption=draft["clean_post"],
        )
        await save_to_gsheet(draft["topic"], draft["script"], status=f"Опубликовано в {TARGET_CHANNEL}")
        await callback.message.answer(
            f"✅ Пост с уникальной обложкой успешно опубликован в {TARGET_CHANNEL}!",
            reply_markup=extended_menu_kb(),
        )
    except Exception as e:
        logger.error(f"Ошибка публикации в канал: {e}")
        await callback.message.answer(f"❌ Ошибка при отправке в канал: `{e}`", parse_mode="Markdown")


async def main():
    logger.info("Запуск контент-завода Светланы Шарновой...")
    await bot.set_my_commands(
        [
            types.BotCommand(command="start", description="Открыть главное меню и кнопки"),
            types.BotCommand(command="idea", description="Придумать новую тему и сценарий"),
            types.BotCommand(command="menu", description="Показать панель кнопок"),
        ]
    )
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
