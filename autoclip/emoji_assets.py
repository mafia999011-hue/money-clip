import os
import re
import requests
from PIL import Image, ImageDraw, ImageFont

EMOJI_ASSET_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "assets",
    "emojis",
)

# Regex covering common Unicode emoji blocks (used to strip unrenderable glyphs from libass lines)
EMOJI_REGEX = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U00002300-\U000023FF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "]+",
    flags=re.UNICODE,
)


def strip_emojis(text: str) -> str:
    if not text:
        return ""
    cleaned = EMOJI_REGEX.sub("", text)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def extract_first_emoji(text: str) -> str:
    if not text:
        return ""
    m = EMOJI_REGEX.search(text)
    return m.group(0) if m else ""


def emoji_to_codepoint(emoji_char: str, strip_vs16: bool = True) -> str:
    cps = [f"{ord(ch):x}" for ch in emoji_char]
    if strip_vs16 and "200d" not in cps:
        cps = [c for c in cps if c != "fe0f"]
    return "-".join(cps)


def _create_fallback_badge(emoji_char: str, out_path: str) -> str:
    """Creates a clean colored pill badge PNG if Twemoji CDN download is unavailable."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Bright amber/gold viral spark circle
    draw.ellipse((4, 4, 68, 68), fill=(255, 196, 0, 240), outline=(255, 255, 255, 255), width=3)
    draw.polygon([(38, 12), (24, 38), (35, 38), (30, 60), (48, 32), (37, 32)], fill=(220, 38, 38, 255))
    img.save(out_path, "PNG")
    return out_path


def get_emoji_png(emoji_char: str) -> str:
    """Returns local path to a 72x72 full-color Twemoji PNG for the given emoji."""
    if not emoji_char:
        return ""
    os.makedirs(EMOJI_ASSET_DIR, exist_ok=True)
    cp_clean = emoji_to_codepoint(emoji_char, strip_vs16=True)
    if not cp_clean:
        return ""

    out_path = os.path.join(EMOJI_ASSET_DIR, f"{cp_clean}.png")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 150:
        return out_path

    candidates = [cp_clean]
    cp_full = emoji_to_codepoint(emoji_char, strip_vs16=False)
    if cp_full != cp_clean:
        candidates.append(cp_full)
    # If cluster contains multiple emojis, also try first character alone
    first_cp = f"{ord(emoji_char[0]):x}"
    if first_cp not in candidates:
        candidates.append(first_cp)

    for cp in candidates:
        url = f"https://cdn.jsdelivr.net/gh/jdecked/twemoji@latest/assets/72x72/{cp}.png"
        try:
            r = requests.get(url, timeout=4)
            if r.status_code == 200 and len(r.content) > 150:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return out_path
        except Exception:
            pass

    return _create_fallback_badge(emoji_char, out_path)
