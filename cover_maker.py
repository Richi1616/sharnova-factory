import io
import logging
import random
import re
import textwrap
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageDraw, ImageFont

from prompts_kb import IMAGE_PROMPT_MAKER

logger = logging.getLogger(__name__)


def validate_and_normalize_jpeg(raw_bytes: bytes) -> bytes | None:
    """Проверяет байты через Pillow и пересохраняет в чистый JPEG."""
    try:
        if not raw_bytes or len(raw_bytes) < 4096:
            return None
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()

        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        w, h = img.size
        if w < 300 or h < 300:
            return None

        out = io.BytesIO()
        img.save(out, format="JPEG", quality=90, optimize=True)
        return out.getvalue()
    except Exception as e:
        logger.warning(f"Картинка не прошла валидацию Pillow: {e}")
        return None


def build_fallback_brand_cover(post_text: str) -> bytes:
    """Резервная обложка 9:16 (1080x1920) с заголовком конкретного поста в стиле SHARNOVA."""
    width, height = 1080, 1920
    palettes = [
        ((28, 34, 48), (212, 175, 55), (245, 240, 230)),
        ((42, 28, 34), (225, 165, 110), (250, 245, 238)),
        ((24, 44, 38), (198, 168, 92), (242, 246, 242)),
        ((48, 36, 28), (230, 185, 105), (252, 248, 240)),
    ]
    bg_color, accent_color, text_color = random.choice(palettes)

    img = Image.new("RGB", (width, height), color=bg_color)
    draw = ImageDraw.Draw(img)

    draw.rectangle([60, 60, width - 60, height - 60], outline=accent_color, width=4)
    draw.rectangle([85, 85, width - 85, height - 85], outline=accent_color, width=1)
    draw.ellipse([width // 2 - 260, 220, width // 2 + 260, 740], outline=accent_color, width=3)

    lines = [line.strip() for line in post_text.splitlines() if line.strip()]
    first_line = lines[0] if lines else "Секреты гармонии и энергии"
    headline = re.sub(r"[^\w\sа-яА-ЯёЁ.,!?—–-]", "", first_line).strip()
    if not headline:
        headline = "Секреты гармонии и энергии"
    if len(headline) > 95:
        headline = headline[:92].rsplit(" ", 1)[0] + "..."

    try:
        font_brand = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
        font_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 58)
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
    except Exception:
        font_brand = ImageFont.load_default()
        font_title = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.text((width // 2, 480), "@sekret_bazi", fill=accent_color, font=font_brand, anchor="mm")

    wrapped = textwrap.fill(headline, width=24)
    draw.multiline_text(
        (width // 2, 1020),
        wrapped,
        fill=text_color,
        font=font_title,
        anchor="mm",
        align="center",
        spacing=22,
    )

    draw.line([(width // 2 - 140, 1480), (width // 2 + 140, 1480)], fill=accent_color, width=3)
    draw.text((width // 2, 1550), "@sekret_bazi", fill=accent_color, font=font_sub, anchor="mm")

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=92)
    return out.getvalue()


async def generate_cover_image(post_text: str, ask_gemini_fn) -> tuple[bytes, str]:
    """Генерирует уникальную обложку 9:16 строго по смыслу поста."""
    visual_prompt = await ask_gemini_fn(IMAGE_PROMPT_MAKER.format(post_text=post_text))
    if not visual_prompt:
        visual_prompt = (
            "luxury warm minimalist living space, golden sunlight, indoor plants, "
            "serene harmony, vertical 9:16, 8k, no text"
        )

    seed = random.randint(10000, 9999999)
    encoded_prompt = quote(visual_prompt)
    url = (
        f"https://pollinations.ai{encoded_prompt}"
        f"?width=1080&height=1920&seed={seed}&nologo=true&model=flux"
    )

    logger.info(f"Запрос генерации обложки (seed={seed}): {visual_prompt}")

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=45),
                headers={"User-Agent": "Mozilla/5.0"},
            ) as resp:
                content_type = resp.headers.get("Content-Type", "").lower()
                if resp.status == 200 and "image/" in content_type:
                    raw_bytes = await resp.read()
                    valid_jpeg = validate_and_normalize_jpeg(raw_bytes)
                    if valid_jpeg:
                        return valid_jpeg, visual_prompt
                else:
                    logger.warning(f"Pollinations статус {resp.status}, Content-Type: {content_type}")
    except Exception as e:
        logger.warning(f"Ошибка загрузки от Pollinations: {e}")

    logger.info("Использую резервный генератор обложки SHARNOVA на Pillow")
    fallback_bytes = build_fallback_brand_cover(post_text)
    return fallback_bytes, f"Brand card: {visual_prompt}"
