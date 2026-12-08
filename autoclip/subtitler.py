import os
import re
from .emoji_assets import strip_emojis, extract_first_emoji, get_emoji_png

EMOJI_KEYWORDS = {
    # Finance / Wealth / Crypto
    "MONEY": "💰", "CASH": "💵", "RICH": "🤑", "PROFIT": "📈", "DOLLAR": "💵", "DOLLARS": "💵",
    "BILLION": "💎", "BILLIONAIRE": "🤑", "MILLION": "💎", "MILLIONS": "💎", "CRYPTO": "🪙",
    "BITCOIN": "🪙", "HEIST": "💸", "STOLE": "💸", "STEAL": "💸", "BANK": "🏦", "PAY": "💵",
    # Fire / Action / Impact
    "FIRE": "🔥", "LIT": "🔥", "HOT": "🔥", "BURN": "🔥", "EXPLODE": "💥", "BOOM": "💥", "VIRAL": "🔥",
    "ROCKET": "🚀", "GROWTH": "🚀", "SUCCESS": "🏆", "WIN": "🏆", "WINNER": "🏆", "BEST": "🥇", "TOP": "🔝",
    # Mystery / Secrets / Hacking
    "SECRET": "🤫", "HIDDEN": "🤫", "HACK": "⚡", "HACKER": "💻", "HACKERS": "💻", "HACKED": "💻",
    "TRICK": "🎯", "CHALLENGE": "🎯", "GOAL": "🎯", "LOCK": "🔒", "BROKE": "🔓", "CRACK": "🔓",
    "POLICE": "🚨", "CRIME": "🚨", "ARREST": "🚨", "PRISON": "⛓️", "JAIL": "⛓️", "DRUGS": "⚠️", "WEAPONS": "🔫",
    # Mind / Ideas / Shock
    "MIND": "🧠", "BRAIN": "🧠", "THINK": "💡", "IDEA": "💡", "KNOW": "💡", "TRUTH": "💯",
    "CRAZY": "🤯", "INSANE": "🤯", "SHOCKING": "😱", "SCARY": "😱", "WOW": "😲", "UNBELIEVABLE": "🤯",
    "NEVER": "🚫", "ALWAYS": "💯", "MASSIVE": "🤯", "BIGGEST": "🔥", "HUGE": "🔥",
    # Time / Speed
    "TIME": "⏳", "CLOCK": "⏰", "WAIT": "⏱️", "NOW": "⚡", "FAST": "⚡", "SPEED": "🏎️",
    # Emotion / Social
    "LOVE": "❤️", "HEART": "❤️", "PASSION": "❤️", "CARE": "❤️", "LAUGH": "😂", "CRY": "😭",
    # Warnings / Danger
    "WARNING": "⚠️", "DANGER": "🚨", "MISTAKE": "❌", "STOP": "🛑", "WRONG": "❌", "ALERT": "🚨", "FAIL": "❌",
    "QUESTION": "❓", "WHY": "❓", "HOW": "❓", "WHAT": "❓",
    # Strength / Gaming / Tech / World
    "STRONG": "💪", "POWER": "⚡", "ENERGY": "⚡", "BEAST": "🦁",
    "KILL": "💀", "KILLER": "💀", "DEAD": "💀", "DEATH": "💀",
    "GAME": "🎮", "GAMES": "🎮", "GAMING": "🎮", "GAMER": "🎮", "CONTROLLER": "🎮", "PLAY": "🎮",
    "PHONE": "📱", "MOBILE": "📱", "COMPUTER": "💻", "PC": "💻", "SOFTWARE": "💻", "CODE": "💻",
    "CAMERA": "📸", "MIC": "🎙️", "VIDEO": "🎬", "WORLD": "🌍", "EARTH": "🌍", "COUNTRY": "🌍",
    "FREE": "🎁", "GIFT": "🎁", "LUCK": "🍀", "CAR": "🚗",

    # Hinglish & Hindi Keywords
    "PAISA": "💰", "PAISE": "💰", "AMEER": "🤑", "DAULAT": "💵", "LAKH": "💰", "CRORE": "💰",
    "AAG": "🔥", "DHAMAKA": "💥", "BOMB": "💣", "KHATARNAK": "⚡",
    "JEET": "🏆", "JEETA": "🏆", "KAMIYAB": "🚀", "NUMBER1": "🥇", "BAAP": "👑", "KING": "👑", "RAJA": "👑",
    "RAAZ": "🤫", "CHHUPA": "🤫", "CHORI": "🕵️",
    "DIMAG": "🧠", "SOCH": "💡", "SAMJH": "💡",
    "PAGAL": "🤯", "GAJAB": "🤯", "BAWAL": "💥", "SHANDAR": "✨", "JADU": "🪄",
    "WAQT": "⏳", "SAMAY": "⏰", "ROKO": "🛑", "JALDI": "⚡", "TURANT": "⚡",
    "DIL": "❤️", "PYAR": "❤️", "JAAN": "❤️", "DOST": "🤝", "YAAR": "🤝",
    "GALTI": "❌", "KHATRA": "⚠️", "KHARAB": "❌", "MAT": "🛑", "DHOKA": "⚠️", "JHUTH": "🤥",
    "SACH": "💯", "ASLI": "💎", "NAQLI": "🤡",
    "KYU": "❓", "KYA": "❓", "KAISE": "❓", "KAB": "❓", "KAUN": "❓",
    "TAQAT": "💪", "DUM": "💪", "MAZA": "🥳", "HASI": "😂", "ROYA": "😭"
}

def match_emoji_for_word(clean_word: str) -> str:
    if not clean_word:
        return ""
    if clean_word in EMOJI_KEYWORDS:
        return EMOJI_KEYWORDS[clean_word]
    # Simple plural/suffix normalization
    if clean_word.endswith("S") and clean_word[:-1] in EMOJI_KEYWORDS:
        return EMOJI_KEYWORDS[clean_word[:-1]]
    if clean_word.endswith("ED") and clean_word[:-2] in EMOJI_KEYWORDS:
        return EMOJI_KEYWORDS[clean_word[:-2]]
    if clean_word.endswith("ING") and clean_word[:-3] in EMOJI_KEYWORDS:
        return EMOJI_KEYWORDS[clean_word[:-3]]
    return ""

STYLE_PRESETS = {
    "hormozi": {
        "name": "Hormozi Yellow",
        "highlight": "&H0000FFFF&", # Yellow (\c&H0000FFFF&)
        "base": "&H00FFFFFF&",      # White (\c&H00FFFFFF&)
        "outline": "&H00000000&",   # Black
        "font_size": 76,
        "outline_w": 8
    },
    "mrbeast": {
        "name": "MrBeast Neon Green",
        "highlight": "&H0000FF00&", # Neon Green
        "base": "&H00FFFFFF&",
        "outline": "&H00000000&",
        "font_size": 76,
        "outline_w": 8
    },
    "cyberpunk": {
        "name": "Cyberpunk Cyan",
        "highlight": "&H00FFFF00&", # Cyan
        "base": "&H00FFFFFF&",
        "outline": "&H004A0080&",   # Dark purple
        "font_size": 74,
        "outline_w": 8
    },
    "sunset": {
        "name": "Sunset Pink",
        "highlight": "&H00FF00FF&", # Magenta
        "base": "&H00FFFFFF&",
        "outline": "&H00000000&",
        "font_size": 74,
        "outline_w": 8
    },
    "devin": {
        "name": "Devin Viral Gold & Red",
        "highlight": "&H0000D7FF&", # Gold
        "base": "&H00FFFFFF&",
        "outline": "&H001111B3&",   # Deep Red
        "font_size": 76,
        "outline_w": 8
    },
    "minimal_clean": {
        "name": "Clean White & Electric Blue",
        "highlight": "&H00FFAA00&", # Electric Blue
        "base": "&H00FFFFFF&",
        "outline": "&H001A1A1A&",   # Deep Charcoal
        "font_size": 74,
        "outline_w": 8
    },
    "ali_abdaal": {
        "name": "Ali Abdaal Minimalist",
        "highlight": "&H0066F0FF&", # Pastel Butter Yellow
        "base": "&H00F8FAFC&",      # Soft Off-White
        "outline": "&H001E293B&",   # Slate Gray
        "font_size": 72,
        "outline_w": 6
    },
    "iman_gadzhi": {
        "name": "Iman Gadzhi Luxury Gold",
        "highlight": "&H0078C3E5&", # Champagne Luxury Gold
        "base": "&H00FFFFFF&",      # Crisp White
        "outline": "&H00000000&",   # Deep Obsidian Black
        "font_size": 74,
        "outline_w": 8
    },
    "gaming_rgb": {
        "name": "Gaming Neon RGB",
        "highlight": "&H0000FFFF&", # Electric Neon Yellow
        "base": "&H0000FF00&",      # Neon Green Base
        "outline": "&H00000000&",   # Pitch Black
        "font_size": 78,
        "outline_w": 9
    },
    "vhs_retro": {
        "name": "Retro 90s VHS Synthwave",
        "highlight": "&H00008CFF&", # Amber Orange
        "base": "&H0000FFFF&",      # Yellow Base
        "outline": "&H00800040&",   # Dark Teal
        "font_size": 76,
        "outline_w": 8
    },
    "crimson_urgent": {
        "name": "Crimson Urgency Red",
        "highlight": "&H00271EFF&", # Vibrant Crimson Red
        "base": "&H00FFFFFF&",      # Pure White
        "outline": "&H00000000&",   # Pitch Black
        "font_size": 78,
        "outline_w": 9
    },
    # Money Clip Studio Named Presets
    "modern": {
        "name": "Modern Clean",
        "highlight": "&H00F8BD38&",
        "base": "&H00FFFFFF&",
        "outline": "&H001E293B&",
        "font_size": 70,
        "outline_w": 6,
        "font": "DejaVu Sans",
    },
    "minimal": {
        "name": "Minimal",
        "highlight": "&H00FFFFFF&",
        "base": "&H00E2E8F0&",
        "outline": "&H00000000&",
        "font_size": 60,
        "outline_w": 4,
        "font": "DejaVu Sans",
    },
    "cinematic": {
        "name": "Cinematic",
        "highlight": "&H0078C3E5&",
        "base": "&H00F8FAFC&",
        "outline": "&H00000000&",
        "font_size": 64,
        "outline_w": 5,
        "font": "DejaVu Serif",
    },
    "bold_viral": {
        "name": "Bold Viral Captions",
        "highlight": "&H0000FFFF&",
        "base": "&H00FFFFFF&",
        "outline": "&H00000000&",
        "font_size": 78,
        "outline_w": 9,
        "font": "Arial",
    },
    "karaoke": {
        "name": "Karaoke",
        "highlight": "&H0000FF66&",
        "base": "&H00FFFFFF&",
        "outline": "&H00000000&",
        "font_size": 74,
        "outline_w": 8,
        "font": "Arial",
    },
    "podcast": {
        "name": "Podcast",
        "highlight": "&H0000D7FF&",
        "base": "&H00FFFFFF&",
        "outline": "&H00111827&",
        "font_size": 68,
        "outline_w": 6,
        "font": "DejaVu Sans",
    },
    "professional": {
        "name": "Professional",
        "highlight": "&H00FFAA00&",
        "base": "&H00FFFFFF&",
        "outline": "&H000F172A&",
        "font_size": 64,
        "outline_w": 5,
        "font": "DejaVu Sans",
    },
}

ASPECT_RESOLUTIONS = {
    "9:16": {"480p": (480, 854), "720p": (720, 1280), "1080p": (1080, 1920), "1440p": (1440, 2560), "4k": (2160, 3840), "margin_ratio": 0.25},
    "1:1":  {"480p": (480, 480), "720p": (720, 720),   "1080p": (1080, 1080), "1440p": (1440, 1440), "4k": (2160, 2160), "margin_ratio": 0.14},
    "16:9": {"480p": (854, 480), "720p": (1280, 720),  "1080p": (1920, 1080), "1440p": (2560, 1440), "4k": (3840, 2160), "margin_ratio": 0.12},
    "4:5":  {"480p": (480, 600), "720p": (720, 900),   "1080p": (1080, 1350), "1440p": (1440, 1800), "4k": (2160, 2700), "margin_ratio": 0.18},
}


def hex_to_ass_color(hex_str: str, opacity: float = 1.0) -> str:
    """Converts #RRGGBB + opacity (0..1) into ASS &HAABBGGRR& color."""
    s = (hex_str or "#FFFFFF").strip().lstrip("#")
    if len(s) != 6:
        s = "FFFFFF"
    try:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
    except ValueError:
        r, g, b = 255, 255, 255
    alpha = int(round((1.0 - max(0.0, min(1.0, opacity))) * 255))
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}&"


class SubtitleGenerator:
    @staticmethod
    def format_ass_time(seconds: float) -> str:
        seconds = max(0.0, seconds)
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = seconds % 60
        return f"{hours}:{minutes:02d}:{secs:05.2f}"

    @classmethod
    def generate_ass(
        cls,
        words: list,
        clip_start: float,
        clip_end: float,
        output_ass_path: str,
        preset_name: str = "hormozi",
        aspect_ratio: str = "9:16",
        enable_emojis: bool = True,
        words_per_group: int = 2,
        video_quality: str = "1080p",
        hook_headline: str = None,
        show_hook_header: bool = True,
        style_override: dict = None,
        custom_dims: tuple = None,
    ) -> tuple:
        preset = STYLE_PRESETS.get(preset_name, STYLE_PRESETS["hormozi"])
        ov = style_override or {}

        highlight_color = hex_to_ass_color(ov["highlight_color"]) if ov.get("highlight_color") else preset["highlight"]
        base_color = hex_to_ass_color(ov["color"]) if ov.get("color") else preset["base"]
        outline_color = hex_to_ass_color(ov["outline_color"]) if ov.get("outline_color") else preset["outline"]

        if custom_dims and len(custom_dims) == 2:
            res_x, res_y = int(custom_dims[0]), int(custom_dims[1])
            margin_ratio = 0.18 if res_x >= res_y else 0.24
        else:
            ar_cfg = ASPECT_RESOLUTIONS.get(aspect_ratio, ASPECT_RESOLUTIONS["9:16"])
            res_x, res_y = ar_cfg.get(video_quality, ar_cfg["1080p"])
            margin_ratio = ar_cfg.get("margin_ratio", 0.25)

        scale_ref = min(res_x, res_y)
        base_font_sz = int(ov.get("font_size") or preset.get("font_size", 76))
        base_out_w = int(ov.get("outline_width") if ov.get("outline_width") is not None else preset.get("outline_w", 8))
        shadow_val = int(ov.get("shadow") if ov.get("shadow") is not None else 4)
        font_name = str(ov.get("font") or preset.get("font") or "Arial")

        bg_opacity = float(ov.get("bg_opacity", 0.0))
        border_style = 3 if bg_opacity > 0.05 else 1
        back_color = hex_to_ass_color(ov.get("bg_color", "#000000"), bg_opacity) if bg_opacity > 0.05 else "&H80000000&"

        pos = str(ov.get("position", "bottom")).lower()
        align_h = str(ov.get("alignment", "center")).lower()
        row_base = {"bottom": 1, "middle": 4, "top": 7}.get(pos, 1)
        col_off = {"left": 0, "center": 1, "right": 2}.get(align_h, 1)
        ass_alignment = row_base + col_off

        if pos == "middle":
            margin_v = int(res_y * 0.05)
        elif pos == "top":
            margin_v = int(res_y * 0.14)
        else:
            margin_v = int(res_y * margin_ratio)

        animation = str(ov.get("animation", "karaoke_pop")).lower()

        font_size = max(18, int(base_font_sz * (scale_ref / 1080)))
        outline_w = max(0, int(base_out_w * (scale_ref / 1080)))

        hook_font_size = max(18, int(font_size * 0.72))
        hook_margin_v = int(res_y * 0.10)

        valid_words = []
        for w in words:
            try:
                raw_s = float(w.get("start", 0.0))
                raw_e = float(w.get("end", raw_s + 0.3))
            except (ValueError, TypeError):
                continue

            w_start = raw_s - clip_start
            w_end = raw_e - clip_start
            raw_word = strip_emojis(str(w.get("word", ""))).strip().upper()
            if not raw_word:
                continue

            clean_word = re.sub(r'[^A-Z0-9]', '', raw_word)
            word_emoji = ""
            if enable_emojis:
                ai_emoji = extract_first_emoji(str(w.get("emoji", "")))
                word_emoji = ai_emoji or match_emoji_for_word(clean_word)

            if w_end >= 0 and w_start <= (clip_end - clip_start):
                valid_words.append({
                    "word": raw_word,
                    "clean_word": clean_word,
                    "emoji": word_emoji,
                    "start": max(0.0, w_start),
                    "end": min(clip_end - clip_start, max(0.05, w_end))
                })

        # Group words into punchy 2-word chunks (Opus Clip / Hormozi pacing)
        chunks = []
        for i in range(0, len(valid_words), words_per_group):
            chunks.append(valid_words[i:i + words_per_group])

        # Modern high-impact vertical subtitle styling matching target resolution
        ass_content = [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {res_x}",
            f"PlayResY: {res_y}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{font_name},{font_size},{base_color},&H000000FF&,{outline_color},{back_color},-1,0,0,0,100,100,2,0,{border_style},{outline_w},{shadow_val},{ass_alignment},60,60,{margin_v},1",
            f"Style: HookHeader,{font_name},{hook_font_size},{highlight_color},&H000000FF&,{outline_color},&H90000000&,-1,0,0,0,100,100,2,0,1,{max(3, int(outline_w*0.85))},4,8,60,60,{hook_margin_v},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
        ]

        emoji_events = []

        # Top Hook Banner: displays for the opening 4.5 seconds with explosive scale-pop entrance
        if show_hook_header and hook_headline:
            hook_emoji = extract_first_emoji(hook_headline) or "🔥"
            clean_headline = strip_emojis(hook_headline).upper() or hook_headline.strip().upper()
            hook_duration = min(4.5, max(1.5, clip_end - clip_start))
            end_time_str = cls.format_ass_time(hook_duration)
            ass_content.append(
                f"Dialogue: 1,0:00:00.00,{end_time_str},HookHeader,,0,0,0,,{{\\fad(60,300)\\fscx135\\fscy135\\t(0,220,\\fscx100\\fscy100)\\b1}}{clean_headline}"
            )
            if enable_emojis and hook_emoji:
                png_path = get_emoji_png(hook_emoji)
                if png_path:
                    emoji_events.append({
                        "emoji": hook_emoji,
                        "png_path": png_path,
                        "start": 0.0,
                        "end": round(hook_duration, 2),
                        "zone": "hook",
                    })

        last_caption_emoji_end = -1.0
        caption_emoji_count = 0

        for c_idx, chunk in enumerate(chunks):
            next_chunk_start = chunks[c_idx + 1][0]["start"] if c_idx + 1 < len(chunks) else clip_end - clip_start
            for active_idx, target_word in enumerate(chunk):
                w_start = target_word["start"]
                if active_idx + 1 < len(chunk):
                    # Keep dialogue visible until next word in chunk begins (smooth continuous flow)
                    w_end = chunk[active_idx + 1]["start"]
                else:
                    # Last word in chunk: keep on screen until next chunk starts for continuous flow
                    # If there is a natural pause (> 1.0s), hold word for 0.5s before fading
                    gap = next_chunk_start - target_word["start"]
                    if gap <= 1.0:
                        w_end = next_chunk_start
                    else:
                        w_end = max(target_word["end"] if target_word["end"] is not None else 0.0, target_word["start"] + 0.5)
                if w_end <= w_start:
                    w_end = w_start + 0.3

                # Register timed full-color floating emoji popup above active caption
                if enable_emojis and target_word.get("emoji") and caption_emoji_count < 14:
                    if w_start >= last_caption_emoji_end + 0.05:
                        pop_end = min(clip_end - clip_start, max(w_start + 0.65, w_end))
                        png_path = get_emoji_png(target_word["emoji"])
                        if png_path:
                            emoji_events.append({
                                "emoji": target_word["emoji"],
                                "png_path": png_path,
                                "start": round(w_start, 2),
                                "end": round(pop_end, 2),
                                "zone": "caption",
                            })
                            last_caption_emoji_end = pop_end
                            caption_emoji_count += 1

                line_parts = []
                for idx, item in enumerate(chunk):
                    if idx == active_idx:
                        clean_w = item.get("clean_word", "")
                        is_power = bool(item.get("emoji")) or clean_w in EMOJI_KEYWORDS or clean_w in {"NEVER", "ALWAYS", "SECRET", "MISTAKE", "CRAZY", "STOP", "INSANE", "WAIT", "SHOCKING", "DANGER", "MONEY"}
                        if animation == "none":
                            line_parts.append(item["word"])
                        elif animation == "fade":
                            line_parts.append(rf"{{\fad(120,80)\c{highlight_color}\b1}}{item['word']}{{\c{base_color}\b1}}")
                        elif animation == "slide":
                            line_parts.append(rf"{{\fscx112\fscy112\t(0,110,\fscx100\fscy100)\c{highlight_color}\b1}}{item['word']}{{\c{base_color}\b1}}")
                        else:
                            # karaoke_pop
                            scale = "130" if is_power else "122"
                            line_parts.append(
                                rf"{{\fscx{scale}\fscy{scale}\c{highlight_color}\b1}}" +
                                item["word"] +
                                rf"{{\fscx100\fscy100\c{base_color}\b1}}"
                            )
                    else:
                        line_parts.append(item["word"])

                text_str = " ".join(line_parts)
                start_str = cls.format_ass_time(w_start)
                end_str = cls.format_ass_time(w_end)

                ass_content.append(
                    f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{text_str}"
                )

        # Guarantee at least 2 caption emoji pops if enabled and no keywords matched in a short clip
        if enable_emojis and caption_emoji_count == 0 and valid_words:
            mid_word = valid_words[min(len(valid_words) - 1, len(valid_words) // 2)]
            png_path = get_emoji_png("🤯")
            if png_path:
                emoji_events.append({
                    "emoji": "🤯",
                    "png_path": png_path,
                    "start": round(mid_word["start"], 2),
                    "end": round(min(clip_end - clip_start, mid_word["start"] + 1.2), 2),
                    "zone": "caption",
                })

        os.makedirs(os.path.dirname(os.path.abspath(output_ass_path)), exist_ok=True)
        with open(output_ass_path, "w", encoding="utf-8") as f:
            f.write("\n".join(ass_content))

        return output_ass_path, emoji_events

    @staticmethod
    def parse_ass_time(time_str: str) -> float:
        parts = (time_str or "").strip().split(":")
        if len(parts) != 3:
            return 0.0
        try:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        except ValueError:
            return 0.0

    @classmethod
    def parse_ass_words(cls, ass_path: str) -> list:
        """Extracts editable word timings back out of an existing .ass file."""
        if not ass_path or not os.path.exists(ass_path):
            return []
        words = []
        try:
            with open(ass_path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.startswith("Dialogue: 0,"):
                        continue
                    parts = line.split(",", 9)
                    if len(parts) < 10:
                        continue
                    s_t = round(cls.parse_ass_time(parts[1]), 2)
                    e_t = round(cls.parse_ass_time(parts[2]), 2)
                    raw_text = parts[9].strip()
                    # Match active highlighted word
                    m = re.search(r'\{\\fscx1[23]\d[^}]*\}(.*?)\{\\fscx100', raw_text)
                    word_txt = m.group(1) if m else re.sub(r'\{[^}]*\}', '', raw_text)
                    em = extract_first_emoji(word_txt)
                    clean_w = strip_emojis(word_txt).strip()
                    if not clean_w:
                        continue
                    if not em:
                        em = match_emoji_for_word(re.sub(r'[^A-Z0-9]', '', clean_w.upper()))
                    words.append({
                        "word": clean_w,
                        "start": s_t,
                        "end": max(s_t + 0.1, e_t),
                        "emoji": em,
                    })
        except Exception:
            pass
        return words
