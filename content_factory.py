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

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GSHEET_URL = os.getenv("GSHEET_URL", "").strip()
TARGET_CHANNEL = os.getenv("TARGET_CHANNEL", "@sekret_bazi").strip()
ALLOWED_USER_ID = os.getenv("ALLOWED_USER_ID", "").strip()

MODEL_NAME = "gemini-3.5-flash-lite"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

if not BOT_TOKEN or not GEMINI_API_KEY:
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


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="💡 Придумать тему и сценарий")]],
        resize_keyboard=True,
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
            [InlineKeyboardButton(text="🎨 Перегенерировать обложку", callback_data=f"newimg:{draft_id}")],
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


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="💡 Придумать тему и сценарий")]],
        resize_keyboard=True,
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
            [InlineKeyboardButton(text="🎨 Перегенерировать обложку", callback_data=f"newimg:{draft_id}")],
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
