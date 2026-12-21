import asyncio
import io
import json
import logging
import os
import random
import re
import tempfile
from datetime import datetime, timedelta, timezone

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

from content_guard import drop_violations, find_violations, rewrite_prompt
from cover_maker import generate_cover_image
from prompts_kb import (
    CAROUSEL_PROMPT,
    DIRECTOR_PROMPT,
    KEYWORD_PICK_PROMPT,
    THREE_SCRIPTS_PROMPT,
    IDEA_PROMPT,
    POST_PROMPT,
    TECH_PROMPT,
    FACTS_AI,
    FACTS_META,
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


def get_credential(name: str) -> str:
    """Ключ из systemd (LoadCredential) — так завод работает на сервере; на Railway берутся переменные окружения."""
    d = os.getenv("CREDENTIALS_DIRECTORY", "")
    if d:
        path = os.path.join(d, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                return f.read().strip()
    return ""


BOT_TOKEN = get_env_any("FACTORY_BOT_TOKEN", "BOT_TOKEN", "TELEGRAM_BOT_TOKEN") or get_credential("factory_token")
GEMINI_API_KEY = get_env_any("GEMINI_API_KEY", "GOOGLE_API_KEY") or get_credential("gemini_key")
GSHEET_URL = get_env_any("GSHEET_FACTORY_URL", "GSHEET_URL", "SHEET_URL")

# Сервер: темы от Охотника ДЖЕФФА и файлы сценариев для сборки роликов. На Railway эти папки не заданы.
HUNTER_DIR = get_env_any("HUNTER_DIR")
HUNTER_TOPICS_PER_DAY = int(get_env_any("HUNTER_TOPICS_PER_DAY", default="3"))
FACTORY_DATA_DIR = get_env_any("FACTORY_DATA_DIR")
FACTORY_OUT_DIR = get_env_any("FACTORY_OUT_DIR")
TARGET_CHANNEL = get_env_any("TARGET_CHANNEL", "CHANNEL_ID", default="@sekret_bazi")
ALLOWED_USER_ID = get_env_any("ADMIN_CHAT_ID", "ALLOWED_USER_ID", "ADMIN_ID")
if not ALLOWED_USER_ID:
    _ids = re.findall(r"\d+", get_env_any("ALLOWED_CHAT_IDS"))
    ALLOWED_USER_ID = _ids[0] if _ids else ""

MODEL_NAME = "gemini-3.5-flash-lite"

# Автопилот: каждое утро после радара (09:00) завод забирает новые темы из RADAR_INBOX.
HCM_TZ = timezone(timedelta(hours=7))
AUTOPILOT_HOUR = int(get_env_any("AUTOPILOT_HOUR", default="9"))
AUTOPILOT_MINUTE = int(get_env_any("AUTOPILOT_MINUTE", default="20"))
RADAR_TOPICS_PER_DAY = int(get_env_any("RADAR_TOPICS_PER_DAY", default="5"))

if not BOT_TOKEN or not GEMINI_API_KEY:
    raise RuntimeError("Не заданы FACTORY_BOT_TOKEN или GEMINI_API_KEY в переменных окружения!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
ai_client = genai.Client(api_key=GEMINI_API_KEY)

DRAFTS: dict[str, dict] = {}


def is_authorized(user_id: int) -> bool:
    if not ALLOWED_USER_ID:
        return True
    return str(user_id) == str(ALLOWED_USER_ID)


# Запасная модель Gemini (необязательно): имя модели в переменной GEMINI_FALLBACK_MODEL.
# Пусто — запасной модели нет, повторяем только основную.
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "").strip()
GEMINI_RETRY_PAUSES = (10, 30)  # паузы между тремя попытками, секунды (нарастают)

_TEMPORARY_MARKS = ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "OVERLOADED", "HIGH DEMAND",
                    "504", "DEADLINE_EXCEEDED", "TIMEOUT", "TIMED OUT", "500 INTERNAL", "CONNECTION")


def _is_temporary_error(e: Exception) -> bool:
    if isinstance(e, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return True
    text = f"{type(e).__name__} {e}".upper()
    return any(mark in text for mark in _TEMPORARY_MARKS)


def human_error(e: Exception) -> str:
    """Понятное объяснение ошибки по-русски; технические подробности остаются в журнале сервиса."""
    if _is_temporary_error(e):
        return "Gemini сейчас перегружен или не ответил вовремя, три попытки не прошли"
    return "Gemini вернул ошибку, подробности в журнале сервиса"


async def ask_gemini(prompt: str, guard: bool = True) -> str:
    """Запрос к Gemini и проверка текста: обещания результата и сроков, запугивания, цены и
    запрещённые слова сначала переписываются моделью, а то, что осталось, вырезается."""
    text = await _gemini_raw(prompt)
    if not guard:
        return text
    violations = find_violations(text)
    if not violations:
        return text
    logger.warning(f"Проверка текста: нарушений {len(violations)}: {violations[:5]}")
    try:
        fixed = await _gemini_raw(rewrite_prompt(text, violations))
    except Exception as e:
        logger.warning(f"Переписать не удалось: {str(e)[:120]}")
        fixed = text
    if not fixed.strip():
        fixed = text
    left = find_violations(fixed)
    if left:
        logger.warning(f"После переписывания осталось {len(left)}, вырезаю: {left[:5]}")
        fixed = drop_violations(fixed)
    return fixed


async def _gemini_raw(prompt: str) -> str:
    """Запрос к Gemini: при перегрузке (503) или лимите (429) три попытки с паузой, затем запасная модель, если задана."""
    models = [MODEL_NAME] + ([FALLBACK_MODEL] if FALLBACK_MODEL and FALLBACK_MODEL != MODEL_NAME else [])
    last_error: Exception | None = None
    for model in models:
        for attempt in range(len(GEMINI_RETRY_PAUSES) + 1):
            try:
                response = await asyncio.to_thread(
                    ai_client.models.generate_content,
                    model=model,
                    contents=prompt,
                )
                return clean_words(response.text or "")
            except Exception as e:
                last_error = e
                if not _is_temporary_error(e):
                    raise
                logger.warning(f"Gemini {model}: временная ошибка, попытка {attempt + 1}: {str(e)[:120]}")
                if attempt < len(GEMINI_RETRY_PAUSES):
                    await asyncio.sleep(GEMINI_RETRY_PAUSES[attempt])
    raise last_error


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


def sheet_safe(value):
    """Текст для ячейки таблицы. Таблица читает текст, начинающийся с = + - @, как формулу и
    показывает #ERROR!, поэтому такой текст начинается с апострофа (в ячейке он не виден).
    Разделители «=== ВАРИАНТ N ===» заменяются на «ВАРИАНТ N:»."""
    if not isinstance(value, str):
        return value
    text = re.sub(r"=+\s*ВАРИАНТ\s*(\d+)\s*=+", r"ВАРИАНТ \1:", value)
    if text[:1] in ("=", "+", "-", "@"):
        text = "'" + text
    return text


async def sheet_call(params: dict) -> dict:
    """Запрос к скрипту таблицы Content_Factory_Structure (у скрипта есть только doGet)."""
    if not GSHEET_URL:
        return {}
    params = {k: (v if k in ("action", "id", "status") else sheet_safe(v)) for k, v in params.items()}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                GSHEET_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status == 200:
                    return await resp.json(content_type=None) or {}
                logger.warning(f"Таблица ответила {resp.status} на {params.get('action')}")
    except Exception as e:
        logger.warning(f"Ошибка запроса к таблице ({params.get('action')}): {e}")
    return {}


async def save_to_gsheet(topic: str, script: str, status: str = "Сценарий готов",
                         idea_source: str = "Telegram Bot", direction: str = "") -> str:
    """Сохраняет сценарий во вкладку CONTENT_FACTORY через действие save_script.

    Раньше бот отправлял POST с JSON, а скрипт таблицы принимает только GET,
    поэтому запись не проходила. Полный текст остаётся в Telegram, в таблицу
    идёт начало сценария (длинный адрес запроса Google может не принять).
    """
    if not GSHEET_URL:
        return "local"
    data = await sheet_call({
        "action": "save_script",
        "direction": direction,
        "idea_source": idea_source,
        "brief": topic[:300],
        "script": script[:700],
        "editor_status": status,
    })
    return str(data.get("id", "err")) if data.get("status") == "ok" else "err"


async def update_sheet_status(row_id: str, status: str) -> None:
    if row_id and row_id.startswith("SH-"):
        await sheet_call({"action": "update_status", "id": row_id, "status": status})


def _chunks(text: str, size: int = 3900) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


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


def script_actions_kb(draft_id: str, with_skip: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="✅ В продакшн (+ обложка)", callback_data=f"prod:{draft_id}")],
        [InlineKeyboardButton(text="🔄 Переписать сценарий", callback_data=f"regen:{draft_id}")],
    ]
    if with_skip:
        rows.append([InlineKeyboardButton(text="⏭ Пропустить тему", callback_data=f"skip:{draft_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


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
    wait_msg = await message.answer("💡 Подбираю сильную тему из базы знаний...")
    if category == "meta":
        extra = "\nСТРОГОЕ УСЛОВИЕ: Придумай тему ТОЛЬКО по китайской метафизике (Фэн-шуй, Ба-цзы, число Гуа, 9 период)."
    elif category == "ai":
        extra = "\nСТРОГОЕ УСЛОВИЕ: Придумай тему ТОЛЬКО по ИИ-агентам, нейросетям и автоматизации для экспертов."
    else:
        extra = ""

    idea = await ask_gemini(IDEA_PROMPT + extra)
    await wait_msg.delete()
    await run_script_pipeline(message, idea)

KEYWORDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keywords")


def load_keyword_clusters(direction: str) -> dict[str, list[str]]:
    """Кластеры из файла ключевых слов: строка «## Название» начинает кластер."""
    name = "ai.txt" if "ИИ" in (direction or "") else "metaphysics.txt"
    path = os.path.join(KEYWORDS_DIR, name)
    if not os.path.exists(path):
        return {}
    clusters: dict[str, list[str]] = {}
    current = "Общее"
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("##"):
                current = line.lstrip("#").strip() or "Общее"
                clusters.setdefault(current, [])
            elif not line.startswith("#"):
                clusters.setdefault(current, []).append(line)
    return {k: v for k, v in clusters.items() if v}


def load_keywords(direction: str) -> list[str]:
    words: list[str] = []
    for phrases in load_keyword_clusters(direction).values():
        words.extend(phrases)
    return list(dict.fromkeys(words))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip(" -•\t\"«»[]").lower().replace("ё", "е"))


def _fallback_pick(clusters: dict[str, list[str]], text: str) -> dict | None:
    """Если модель ответила не по списку: кластер и фразы по совпадению слов с текстом."""
    t = _norm(text)
    best, best_score = None, -1
    for name, phrases in clusters.items():
        if name == "Общее":
            continue
        score = sum(t.count(_norm(p)) * 3 + sum(1 for w in _norm(p).split() if len(w) > 3 and w in t) for p in phrases)
        if score > best_score:
            best, best_score = name, score
    if best is None or best_score <= 0:
        return None
    ranked = sorted(clusters[best], key=lambda p: -(t.count(_norm(p)) * 3 + sum(1 for w in _norm(p).split() if len(w) > 3 and w in t)))
    return {"cluster": best, "main": ranked[0], "related": ranked[1:4], "checked": False}


def _validate_pick(clusters: dict[str, list[str]], cluster: str, main: str, related: list[str]) -> dict | None:
    by_name = {_norm(k): k for k in clusters}
    name = by_name.get(_norm(cluster))
    if not name or name == "Общее":
        return None
    own = {_norm(p): p for p in clusters[name]}
    common = {_norm(p): p for p in clusters.get("Общее", [])}
    main_ok = own.get(_norm(main))
    if not main_ok:
        return None
    rel: list[str] = []
    used_common = False
    for r in related:
        key = _norm(r)
        if key in own and own[key] != main_ok and own[key] not in rel:
            rel.append(own[key])
        elif key in common and not used_common:
            rel.append(common[key])
            used_common = True
    if len(rel) < 2:
        for p in clusters[name]:
            if p != main_ok and p not in rel:
                rel.append(p)
            if len(rel) >= 2:
                break
    return {"cluster": name, "main": main_ok, "related": rel[:4], "checked": True}


async def pick_keywords_for_scripts(direction: str, scripts: list[str], topic: str = "") -> list[dict | None]:
    """Каждому сценарию: одна главная фраза и 2–4 близкие из одного кластера файла ключевых слов."""
    clusters = load_keyword_clusters(direction)
    if not clusters or not scripts:
        return []
    listing = "\n".join(f"{name}: " + "; ".join(phrases) for name, phrases in clusters.items())
    numbered = "\n\n".join(f"СЦЕНАРИЙ {i}\n{s[:1500]}" for i, s in enumerate(scripts, 1))
    parsed: dict[int, dict] = {}
    try:
        answer = await ask_gemini(KEYWORD_PICK_PROMPT.format(clusters=listing, scripts=numbered), guard=False)
        for block in re.split(r"(?im)^\s*СЦЕНАРИЙ\s+(?=\d)", answer):
            m = re.match(r"(\d+)", block)
            if not m:
                continue
            cl = re.search(r"(?im)^\s*Кластер\s*:\s*(.+)$", block)
            mn = re.search(r"(?im)^\s*Главная\s*:\s*(.+)$", block)
            rl = re.search(r"(?im)^\s*Близкие\s*:\s*(.+)$", block)
            if not (cl and mn):
                continue
            related = [x for x in re.split(r"[;,]", rl.group(1)) if x.strip()] if rl else []
            ok = _validate_pick(clusters, cl.group(1), mn.group(1), related)
            if ok:
                parsed[int(m.group(1))] = ok
    except Exception as e:
        logger.error(f"Подбор ключевых слов: {e}")
    return [parsed.get(i) or _fallback_pick(clusters, f"{topic}\n{s}") for i, s in enumerate(scripts, 1)]


def format_keywords(pick: dict | None) -> str:
    if not pick:
        return ""
    note = "" if pick.get("checked") else " (подобрано по совпадению слов, проверьте)"
    return (f"🔑 Главная фраза — в первую строку подписи: {pick['main']}\n"
            f"Близкие: {', '.join(pick['related'])}\n"
            f"Кластер: {pick['cluster']}{note}")


def load_cta_words() -> list[str]:
    path = os.path.join(KEYWORDS_DIR, "cta_words.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def prompt_hints(direction: str) -> dict:
    """Подсказки для призыва и хештегов: только утверждённые слова, без выдуманных лид-магнитов."""
    cta = load_cta_words()
    cta_hint = (
        "подписка на Telegram-канал @sekret_bazi или кодовое слово в директ, только одно из этих: " + ", ".join(cta)
        if cta else
        "только подписка на Telegram-канал @sekret_bazi; не предлагай кодовых слов и не обещай прислать схему или подарок"
    )
    words = load_keywords(direction)
    hashtag_hint = (
        "только из этого списка ключевых слов, записанных слитно со знаком #: " + ", ".join(words[:60])
        if words else
        "простые понятные русские хештеги по теме, без выдуманных словосочетаний"
    )
    facts = FACTS_AI if "ИИ" in (direction or "") else FACTS_META
    return {"cta_hint": cta_hint, "hashtag_hint": hashtag_hint, "facts": facts}


def _same_case(src: str, dst: str) -> str:
    return dst[:1].upper() + dst[1:] if src[:1].isupper() else dst


def fix_direction(text: str, direction: str) -> str:
    """Решение Светланы 21.12: стаж в автотекстах не упоминаем ни в каком направлении (страховка после проверки)."""
    if not text or not find_violations(text):
        return text
    return drop_violations(text)


def split_variants(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"=+\s*ВАРИАНТ\s*\d+\s*=+", text) if p.strip()]
    return parts[:3] if len(parts) >= 2 else [text.strip()]


async def send_keywords_file(chat_id: int, label: str, topic: str, picks: list[dict]) -> None:
    """Отдельный файл к публикации: по каждому сценарию главная фраза и 2–4 близкие."""
    picks = [p for p in picks if p]
    if not picks:
        return
    lines = [f"Ключевые слова к теме {label}", topic[:300], ""]
    for n, p in enumerate(picks, 1):
        lines += [f"Сценарий {n}", f"Кластер: {p['cluster']}",
                  f"Главная фраза (первая строка подписи): {p['main']}",
                  "Близкие: " + "; ".join(p["related"])]
        if not p.get("checked"):
            lines.append("Подобрано по совпадению слов, проверьте.")
        lines.append("")
    lines.append("Спрос по фразам ещё не проверен (статус «моя оценка»).")
    data = ("\n".join(lines) + "\n").encode("utf-8")
    await bot.send_document(
        chat_id,
        BufferedInputFile(data, filename=f"keywords_{label}.txt"),
        caption="🔑 Ключевые слова к сценариям: главная фраза и близкие",
    )


# ---------------------------------------------------------------- темы от Охотника ДЖЕФФА
def _data_path(name: str) -> str:
    os.makedirs(FACTORY_DATA_DIR, exist_ok=True)
    return os.path.join(FACTORY_DATA_DIR, name)


def _read_json_file(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json_file(path: str, obj) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _fmt_int(n) -> str:
    try:
        return f"{int(n):,}".replace(",", " ")
    except Exception:
        return "?"


def hunter_topics(limit: int) -> list[dict]:
    """Залетевшие ролики из сегодняшнего отчёта Охотника (просмотров ≥ 3 × подписчиков), ещё не взятые заводом."""
    if not HUNTER_DIR or not FACTORY_DATA_DIR or limit <= 0:
        return []
    today = datetime.now(HCM_TZ).date().isoformat()
    report = _read_json_file(os.path.join(HUNTER_DIR, f"{today}.json"), None)
    if not report:
        return []
    directions = {}
    for h in report.get("hashtags") or []:
        m = re.match(r"#(\S+)\s*\((PRO|AI)\b", str(h))
        if m:
            directions[m.group(1).lower()] = "ИИ_Технологии" if m.group(2) == "AI" else "Метафизика"
    done = set(_read_json_file(_data_path("hunter_done.json"), []))
    out = []
    for it in report.get("top") or []:
        url = str(it.get("url") or "")
        if not url or url in done:
            continue
        tag = str(it.get("tag") or "").lower()
        direction = directions.get(tag, "Метафизика")
        age = it.get("age_h")
        stats = f"{_fmt_int(it.get('views'))} просмотров" + (f" за {int(round(age))} ч" if age is not None else "")
        if it.get("followers") is not None:
            stats += f" при {_fmt_int(it.get('followers'))} подписчиках"
        title = re.sub(r"\s+", " ", str(it.get("title") or "")).strip() or "без подписи"
        topic = (f"Залетевший ролик ({it.get('platform', '')}, автор {it.get('author') or '?'}"
                 f"{', #' + tag if tag else ''}): «{title[:200]}». {stats}. "
                 f"Сделай свою версию этой идеи под направление «{direction}», не копируя ролик.")
        out.append({"status": "ok", "id": f"HT-{today[5:7]}{today[8:10]}-{len(out) + 1}", "source": "hunter",
                    "url": url, "direction": direction, "topic": topic,
                    "metrics": f"Охотник ДЖЕФФА | {it.get('platform', '')} | {stats} | {url}"})
        if len(out) >= limit:
            break
    return out


def mark_hunter_done(url: str) -> None:
    if not url or not FACTORY_DATA_DIR:
        return
    path = _data_path("hunter_done.json")
    done = _read_json_file(path, [])
    if url not in done:
        done.append(url)
    _write_json_file(path, done[-2000:])


def _scenes(script: str) -> list[dict]:
    """Строки таблицы сценария → сцены для сборки ролика."""
    scenes = []
    for line in script.splitlines():
        line = line.strip()
        if not line.startswith("|") or re.match(r"^\|[\s:|-]+\|?$", line):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 4 or cells[0].lower().startswith(("тайминг", "секунд", "время")):
            continue
        if len(cells) >= 5:
            timing, block, voice, screen, visual = cells[:5]
        else:
            timing, voice, screen, visual = cells[:4]
            block = ""
        scenes.append({"time": timing, "block": block, "voice": voice, "screen_text": screen, "visual": visual})
    return scenes


def save_scenario_files(item: dict, row_id: str, variants: list[str], carousel: str, picks: list) -> str:
    """Файл для сборки готовых роликов на сервере: FACTORY_OUT_DIR/ГГГГ-ММ-ДД/<номер>.json."""
    if not FACTORY_OUT_DIR:
        return ""
    day = datetime.now(HCM_TZ).date().isoformat()
    folder = os.path.join(FACTORY_OUT_DIR, day)
    os.makedirs(folder, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_-]", "_", row_id if str(row_id).startswith("SH-") else item.get("id", "topic"))
    data = {
        "format": "content-factory/1",
        "id": name, "date": day, "created": datetime.now(HCM_TZ).strftime("%Y-%m-%d %H:%M"),
        "source": item.get("source", "radar"), "source_id": item.get("id", ""), "source_url": item.get("url", ""),
        "sheet_row": row_id if str(row_id).startswith("SH-") else "",
        "direction": item.get("direction", ""), "topic": item.get("topic", ""),
        "faceless": True, "brand_colors": ["золотой", "бирюзовый"], "cta": "Подпишитесь на @sekret_bazi",
        "variants": [
            {"n": n, "text": v, "scenes": _scenes(v),
             "keywords": (picks[n - 1] if picks and n - 1 < len(picks) else None)}
            for n, v in enumerate(variants, 1)
        ],
        "carousel": carousel,
        "chosen": None,
    }
    path = os.path.join(folder, f"{name}.json")
    _write_json_file(path, data)
    return path


def mark_scenario_chosen(draft: dict, n: int) -> None:
    """Отметка в файле сценария, какой вариант Светлана взяла в продакшн."""
    path = draft.get("json_path")
    if not path:
        return
    data = _read_json_file(path, None)
    if data:
        data["chosen"] = n
        _write_json_file(path, data)


# Запасная очередь в памяти бота: если таблица не приняла тему обратно, тема ждёт здесь
# и берётся первой при следующем запуске. После перезапуска сервиса эта очередь пустеет.
RETRY_QUEUE: list[dict] = []
# Последний запуск остановился из-за перегрузки Gemini: утренний автопилот повторит позже.
LAST_RUN = {"overloaded": False}


async def next_radar_item() -> dict:
    if RETRY_QUEUE:
        return RETRY_QUEUE.pop(0)
    return await sheet_call({"action": "pull_radar"})


async def return_topic_to_queue(item: dict) -> str:
    """Скрипт таблицы не умеет возвращать статус строки RADAR_INBOX, поэтому тема добавляется
    заново строкой со статусом «Новый». Возвращает новый номер темы или пустую строку."""
    res = await sheet_call({
        "action": "push_radar",
        "direction": item.get("direction", "Метафизика"),
        "topic": item.get("topic", ""),
        "metrics": item.get("metrics", ""),
    })
    if res.get("status") == "ok" and res.get("id"):
        return str(res["id"])
    if not any(q.get("id") == item.get("id") for q in RETRY_QUEUE):
        RETRY_QUEUE.append(item)
    return ""


async def process_radar_inbox(chat_id: int, limit: int = RADAR_TOPICS_PER_DAY) -> int:
    """Забирает новые темы (Охотник ДЖЕФФА на сервере, затем радар): три сценария Reels на выбор, карусель, ключевые слова."""
    done = 0
    LAST_RUN["overloaded"] = False
    hunter_queue = hunter_topics(min(HUNTER_TOPICS_PER_DAY, max(0, limit)))
    for _ in range(max(0, limit)):
        if RETRY_QUEUE:
            item = RETRY_QUEUE.pop(0)
        elif hunter_queue:
            item = hunter_queue.pop(0)
        else:
            item = await sheet_call({"action": "pull_radar"})
        if item.get("status") != "ok":
            break
        if item.get("source") == "hunter":
            mark_hunter_done(item.get("url", ""))
        rd_id = item.get("id", "")
        topic = item.get("topic", "")
        metrics = item.get("metrics", "")
        direction = item.get("direction", "Метафизика")
        if find_violations(topic):
            topic = drop_violations(topic) or topic  # обещания из карточки не идут ни в подсказку, ни в чат
        try:
            hints = prompt_hints(direction)
            raw = await ask_gemini(THREE_SCRIPTS_PROMPT.format(topic=f"{topic}\nИсточник: {metrics}", **hints))
            variants = [fix_direction(v, direction) for v in split_variants(raw)]
            carousel = fix_direction(await ask_gemini(CAROUSEL_PROMPT.format(script=variants[0], **hints)), direction)
        except Exception as e:
            logger.error(f"Не удалось написать материалы по {rd_id}: {e}")
            short_topic = topic[:120] + ("…" if len(topic) > 120 else "")
            if _is_temporary_error(e):
                new_id = await return_topic_to_queue(item)
                where = (f"Тема снова в очереди со статусом «Новый» под номером {new_id}."
                         if new_id else "Тема сохранена у бота и пойдёт первой при следующем запуске.")
                await bot.send_message(
                    chat_id,
                    f"⏳ Тема {rd_id} не написана: {human_error(e)}.\n«{short_topic}»\n\n"
                    f"{where} Отправьте /radar через 10–15 минут; утренний запуск тоже повторит её сам.",
                )
                LAST_RUN["overloaded"] = True
                break  # Gemini перегружен: остальные темы не трогаем, они остаются «Новый»
            await bot.send_message(
                chat_id,
                f"⚠️ Тема {rd_id} не написана: {human_error(e)}.\n«{short_topic}»\n"
                f"В RADAR_INBOX она осталась со статусом «В_работе».",
            )
            continue
        row_id = await save_to_gsheet(
            topic, raw, status="На согласовании",
            idea_source=(f"Охотник ДЖЕФФА {item.get('url', '')}"[:120] if item.get("source") == "hunter" else f"VIRAL RADAR {rd_id}"),
            direction=direction,
        )
        await bot.send_message(
            chat_id,
            f"📥 {'Тема от Охотника' if item.get('source') == 'hunter' else 'Тема из радара'} {rd_id} (строка в таблице: {row_id})\n{topic[:500]}\n\n{metrics[:300]}\n\n"
            f"Ниже три сценария Reels на выбор, карусель для Instagram и ключевые слова.",
            disable_web_page_preview=True,
        )
        picks = await pick_keywords_for_scripts(direction, variants, topic)
        try:
            json_path = save_scenario_files({**item, "topic": topic, "direction": direction}, row_id, variants, carousel, picks)
        except Exception as e:
            logger.error(f"Файл сценария не записан: {e}")
            json_path = ""
        for n, variant in enumerate(variants, 1):
            draft_id = str(random.randint(100000, 999999))
            pick = picks[n - 1] if n - 1 < len(picks) else None
            DRAFTS[draft_id] = {"topic": topic, "script": variant, "row_id": row_id,
                                "carousel": carousel, "rd_id": rd_id, "direction": direction,
                                "keywords": pick, "json_path": json_path, "variant_n": n}
            kw = format_keywords(pick)
            parts = _chunks(f"🎬 Сценарий {n} из {len(variants)}:\n\n{variant}" + (f"\n\n{kw}" if kw else ""))
            for i, part in enumerate(parts):
                kb = None
                if i == len(parts) - 1:
                    kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=f"✅ Взять сценарий {n} в продакшн", callback_data=f"prod:{draft_id}")],
                    ])
                await bot.send_message(chat_id, part, reply_markup=kb)
        skip_id = str(random.randint(100000, 999999))
        DRAFTS[skip_id] = {"topic": topic, "script": raw, "row_id": row_id, "rd_id": rd_id}
        parts = _chunks(f"🖼 Карусель для Instagram (выкладываете сами):\n\n{carousel}")
        for i, part in enumerate(parts):
            kb = None
            if i == len(parts) - 1:
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔄 Новые три сценария", callback_data=f"regen3:{skip_id}")],
                    [InlineKeyboardButton(text="⏭ Пропустить тему", callback_data=f"skip:{skip_id}")],
                ])
            await bot.send_message(chat_id, part, reply_markup=kb)
        await send_keywords_file(chat_id, rd_id or "post", topic, picks)
        done += 1
    return done


async def regenerate_three(chat_id: int, draft: dict) -> None:
    raw = await ask_gemini(THREE_SCRIPTS_PROMPT.format(topic=draft["topic"], **prompt_hints(draft.get("direction", ""))))
    variants = [fix_direction(v, draft.get("direction", "")) for v in split_variants(raw)]
    picks = await pick_keywords_for_scripts(draft.get("direction", ""), variants, draft.get("topic", ""))
    for n, variant in enumerate(variants, 1):
        draft_id = str(random.randint(100000, 999999))
        pick = picks[n - 1] if n - 1 < len(picks) else None
        DRAFTS[draft_id] = {**draft, "script": variant, "keywords": pick}
        kw = format_keywords(pick)
        for i, part in enumerate(parts := _chunks(f"🎬 Новый сценарий {n}:\n\n{variant}" + (f"\n\n{kw}" if kw else ""))):
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"✅ Взять сценарий {n} в продакшн", callback_data=f"prod:{draft_id}")],
            ]) if i == len(parts) - 1 else None
            await bot.send_message(chat_id, part, reply_markup=kb)


AUTOPILOT_RETRIES = 3          # сколько раз утренний запуск повторяет попытку при перегрузке Gemini
AUTOPILOT_RETRY_MINUTES = 30   # пауза между повторами, минуты


async def radar_autopilot():
    # на сервере темы приходят от Охотника, таблица не обязательна
    if not ALLOWED_USER_ID or not (GSHEET_URL or (HUNTER_DIR and os.path.isdir(HUNTER_DIR))):
        logger.info("Автопилот выключен: нет ADMIN_CHAT_ID или источника тем (таблицы/Охотника)")
        return
    chat_id = int(ALLOWED_USER_ID)
    while True:
        now = datetime.now(HCM_TZ)
        run_at = now.replace(hour=AUTOPILOT_HOUR, minute=AUTOPILOT_MINUTE, second=0, microsecond=0)
        if run_at <= now:
            run_at += timedelta(days=1)
        await asyncio.sleep((run_at - now).total_seconds())
        try:
            count = await process_radar_inbox(chat_id)
            retries = 0
            while LAST_RUN["overloaded"] and retries < AUTOPILOT_RETRIES and count < RADAR_TOPICS_PER_DAY:
                retries += 1
                await asyncio.sleep(AUTOPILOT_RETRY_MINUTES * 60)
                count += await process_radar_inbox(chat_id, limit=RADAR_TOPICS_PER_DAY - count)
            if count == 0 and not LAST_RUN["overloaded"]:
                await bot.send_message(chat_id, "📭 Новых тем сегодня нет.")
        except Exception as e:
            logger.error(f"Ошибка автопилота радара: {e}")


@dp.message(Command("radar"))
async def cmd_radar(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    wait_msg = await message.answer("📥 Забираю новые темы из радара...")
    count = await process_radar_inbox(message.chat.id)
    if count:
        text = f"Готово: тем из радара обработано {count}."
    elif LAST_RUN["overloaded"]:
        text = "⏳ Темы есть, но Gemini сейчас перегружен. Подробности ниже."
    else:
        text = "📭 Новых тем от радара нет."
    await wait_msg.edit_text(text)


@dp.callback_query(F.data.startswith("regen3:"))
async def cb_regen_three(callback: types.CallbackQuery):
    if not is_authorized(callback.from_user.id):
        return
    draft = DRAFTS.get(callback.data.split(":", 1)[1])
    if not draft:
        await callback.answer("Тема устарела, запустите /radar заново.", show_alert=True)
        return
    await callback.answer("Пишу три новых сценария...")
    await regenerate_three(callback.message.chat.id, draft)


@dp.callback_query(F.data.startswith("skip:"))
async def cb_skip(callback: types.CallbackQuery):
    if not is_authorized(callback.from_user.id):
        return
    draft = DRAFTS.pop(callback.data.split(":", 1)[1], None)
    if draft:
        await update_sheet_status(draft.get("row_id", ""), "Пропущено")
    await callback.answer("Тема пропущена")
    await callback.message.edit_reply_markup(reply_markup=None)


@dp.message(Command("start", "menu", "help"))
async def cmd_start(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    await message.answer(
        "👋 **Контент-завод готов к работе!**\n\n"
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


VOICE_TAG = re.compile(r"\[voice:([A-Za-z0-9_-]{1,64})\]")


def voice_reply_id(message: types.Message) -> str:
    """ID ролика, если голосовое — ответ на просьбу Монтажёра «🎙 Прочитаете текст ролика…» со строкой [voice:ID]."""
    reply = message.reply_to_message
    if not reply or not reply.from_user or not reply.from_user.is_bot:
        return ""
    m = VOICE_TAG.search((reply.text or reply.caption or ""))
    return m.group(1) if m else ""


async def save_montage_voice(message: types.Message, vid: str) -> None:
    """Голос Светланы для ролика: сохраняется в папку, которую раз в минуту читает Монтажёр."""
    folder = os.path.join(os.path.dirname(FACTORY_OUT_DIR.rstrip("/")) if FACTORY_OUT_DIR else "", "voice")
    if not FACTORY_OUT_DIR:
        await message.answer("⚠️ Голос не сохранён: Монтажёр работает только на сервере.")
        return
    os.makedirs(folder, mode=0o750, exist_ok=True)
    media = message.voice or message.audio
    if (media.file_size or 0) > 20 * 1024 * 1024:
        await message.answer("⚠️ Файл больше 20 МБ — бот такие не скачивает. Запишите голосовое покороче.")
        return
    file_info = await bot.get_file(media.file_id)
    tmp = os.path.join(folder, f".{vid}.part")
    await bot.download_file(file_info.file_path, tmp)
    os.replace(tmp, os.path.join(folder, f"{vid}.ogg"))
    await message.answer("Голос получен, ролик с вашим голосом соберу и пришлю.")


@dp.message(F.voice | F.audio)
async def handle_voice(message: types.Message):
    if not is_authorized(message.from_user.id):
        return
    vid = voice_reply_id(message)
    if vid:
        try:
            await save_montage_voice(message, vid)
        except Exception as e:
            logger.error(f"Голос для ролика {vid}: {e}")
            await message.answer("⚠️ Не получилось сохранить голос, попробуйте отправить ещё раз.")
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

    try:
        mark_scenario_chosen(draft, int(draft.get("variant_n") or 0))
    except Exception as e:
        logger.warning(f"Отметка выбора в файле сценария: {e}")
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
        if str(draft.get("row_id", "")).startswith("SH-"):
            await update_sheet_status(draft["row_id"], f"Опубликовано в {TARGET_CHANNEL}")
        else:
            await save_to_gsheet(draft["topic"], draft["script"], status=f"Опубликовано в {TARGET_CHANNEL}")
        await callback.message.answer(
            f"✅ Пост с уникальной обложкой успешно опубликован в {TARGET_CHANNEL}!",
            reply_markup=extended_menu_kb(),
        )
    except Exception as e:
        logger.error(f"Ошибка публикации в канал: {e}")
        await callback.message.answer("❌ Пост не отправлен в канал. Подробности в журнале сервиса; попробуйте ещё раз через несколько минут.")


@dp.errors()
async def on_error(event):
    """Любая необработанная ошибка: в журнал подробно, Светлане — коротко по-русски."""
    err = getattr(event, "exception", None)
    logger.error(f"Необработанная ошибка: {err}")
    if ALLOWED_USER_ID and err is not None:
        try:
            await bot.send_message(int(ALLOWED_USER_ID), f"⚠️ Не получилось выполнить действие: {human_error(err)}. Попробуйте ещё раз через несколько минут.")
        except Exception:
            pass
    return True


async def main():
    logger.info("Запуск контент-завода...")
    await bot.set_my_commands(
        [
            types.BotCommand(command="start", description="Открыть главное меню и кнопки"),
            types.BotCommand(command="idea", description="Придумать новую тему и сценарий"),
            types.BotCommand(command="menu", description="Показать панель кнопок"),
            types.BotCommand(command="radar", description="Забрать новые темы из радара"),
        ]
    )
    asyncio.create_task(radar_autopilot())
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
