import os
import time
import uuid
import subprocess
from PIL import Image, ImageDraw, ImageFont
from .reframer import VideoReframer
from .subtitler import SubtitleGenerator

QUALITY_PROFILES = {
    "480p": {"crf": "25", "preset": "ultrafast", "audio_bitrate": "96k"},
    "720p": {"crf": "23", "preset": "ultrafast", "audio_bitrate": "128k"},
    "1080p": {"crf": "20", "preset": "veryfast", "audio_bitrate": "192k"},
    "1440p": {"crf": "18", "preset": "veryfast", "audio_bitrate": "256k"},
    "4k": {"crf": "18", "preset": "veryfast", "audio_bitrate": "256k"},
}

ASPECT_DIMENSIONS = {
    "9:16": {"480p": (480, 854), "720p": (720, 1280), "1080p": (1080, 1920), "1440p": (1440, 2560), "4k": (2160, 3840)},
    "1:1":  {"480p": (480, 480), "720p": (720, 720),   "1080p": (1080, 1080), "1440p": (1440, 1440), "4k": (2160, 2160)},
    "16:9": {"480p": (854, 480), "720p": (1280, 720),  "1080p": (1920, 1080), "1440p": (2560, 1440), "4k": (3840, 2160)},
    "4:5":  {"480p": (480, 600), "720p": (720, 900),   "1080p": (1080, 1350), "1440p": (1440, 1800), "4k": (2160, 2700)},
}

PROGRESS_BAR_COLORS = {
    "hormozi": "0x00E6FF",
    "bold_viral": "0x00E6FF",
    "mrbeast": "0x00FF66",
    "karaoke": "0x66FF00",
    "cyberpunk": "0xFFFF00",
    "sunset": "0xFF00C8",
    "devin": "0x00A2FF",
    "minimal_clean": "0xFFA600",
    "modern": "0xF8BD38",
    "minimal": "0xFFFFFF",
    "cinematic": "0x78C3E5",
    "podcast": "0x00D7FF",
    "professional": "0xFFAA00",
    "ali_abdaal": "0x66F0FF",
    "iman_gadzhi": "0x78C3E5",
    "gaming_rgb": "0x00FF33",
    "vhs_retro": "0x008CFF",
    "crimson_urgent": "0x271EFF",
}

class VideoRenderer:
    @staticmethod
    def get_or_create_hook_sfx() -> str:
        """Ensures the cinematic sub-bass whoosh impact SFX asset exists."""
        sfx_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "assets", "hook_whoosh.wav")
        if os.path.exists(sfx_path) and os.path.getsize(sfx_path) > 1000:
            return sfx_path
        os.makedirs(os.path.dirname(sfx_path), exist_ok=True)
        try:
            import wave
            import struct
            import math
            sample_rate = 44100
            duration = 0.45
            n_samples = int(sample_rate * duration)
            with wave.open(sfx_path, 'w') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(sample_rate)
                frames = bytearray()
                for i in range(n_samples):
                    t = i / sample_rate
                    progress = t / duration
                    freq = 320.0 * (1.0 - progress)**1.8 + 45.0
                    if t < 0.04:
                        env = t / 0.04
                    else:
                        env = math.exp(-6.0 * (t - 0.04))
                    val = 0.85 * math.sin(2.0 * math.pi * freq * t) + 0.15 * math.sin(4.0 * math.pi * freq * t)
                    sample = int(val * env * 24000.0)
                    sample = max(-32767, min(32767, sample))
                    frames.extend(struct.pack('<h', sample))
                wav.writeframes(frames)
            return sfx_path
        except Exception:
            return None

    @staticmethod
    def check_audio_stream(video_path: str) -> bool:
        """Checks if input file contains an active audio stream."""
        cmd = [
            "ffprobe", "-v", "error",
            "-select_streams", "a:0",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            video_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return "audio" in res.stdout.decode()

    @classmethod
    def render_clip(
        cls,
        video_path: str,
        start_time: float,
        end_time: float,
        output_path: str,
        reframe_mode: str = "blurred_background",
        aspect_ratio: str = "9:16",
        ass_path: str = None,
        video_quality: str = "1080p",
        enable_dynamic_zoom: bool = True,
        enable_progress_bar: bool = True,
        enable_color_pop: bool = True,
        enable_audio_boost: bool = True,
        subtitle_preset: str = "hormozi",
        audio_override_path: str = None,
        enable_hook_sfx: bool = True,
        enable_seamless_loop: bool = True,
        emoji_events: list = None
    ) -> str:
        """
        Extracts, reframes (to 9:16 vertical, 1:1 square, 16:9 landscape, or 4:5 portrait),
        sharpens foreground, smooths audio transitions / mixes AI voice dubs,
        and renders video at requested quality (720p, 1080p, or 1440p) with viral editing features.
        """
        duration = max(0.5, end_time - start_time)
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        has_audio = cls.check_audio_stream(video_path)

        profile = QUALITY_PROFILES.get(video_quality, QUALITY_PROFILES["1080p"])
        crf = profile["crf"]
        preset = profile["preset"]
        audio_br = profile["audio_bitrate"]

        ar_dict = ASPECT_DIMENSIONS.get(aspect_ratio, ASPECT_DIMENSIONS["9:16"])
        w, h = ar_dict.get(video_quality, ar_dict["1080p"])

        color_filter = ",eq=saturation=1.16:contrast=1.08:brightness=-0.02" if enable_color_pop else ""

        filters = []
        half_h = h // 2
        half_w = w // 2
        sendcmd_track_path = None

        if reframe_mode == "smart_ai":
            # Smart AI Reframing: detects faces & active speakers, follows movement via sendcmd crop
            sendcmd_track_path = os.path.splitext(output_path)[0] + "_track.txt"
            track_info = VideoReframer.generate_smart_crop_track(
                video_path=video_path,
                start_time=start_time,
                duration=duration,
                target_w=w,
                target_h=h,
                sendcmd_path=sendcmd_track_path,
                sample_fps=4.0,
            )
            escaped_cmd = sendcmd_track_path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
            cw = track_info["crop_w"]
            ch = track_info["crop_h"]
            ix = track_info["init_x"]
            iy = track_info["init_y"]
            zoom_expr = (
                f",crop='w=iw*if(lt(mod(t,3.6),2.1),1,0.93)':'h=ih*if(lt(mod(t,3.6),2.1),1,0.93)':x=(iw-ow)/2:y=(ih-oh)/2"
                if enable_dynamic_zoom else ""
            )
            filters.append(
                f"[0:v]sendcmd=f='{escaped_cmd}',crop=w={cw}:h={ch}:x={ix}:y={iy}"
                f"{zoom_expr},scale={w}:{h}:flags=bicubic,unsharp=5:5:0.6:5:5:0.0{color_filter}[v_base]"
            )
        elif reframe_mode == "split_gaming":
            # Gaming Streamer Split:
            # - Facecam cropped from stream top, gameplay screen cropped from action zone
            if w < h:
                # Vertical stacking for portrait/phone formats (9:16, 4:5)
                filters.append(
                    f"[0:v]crop=iw:ih*0.5:0:0,scale={w}:{half_h},unsharp=5:5:0.6:5:5:0.0{color_filter}[cam];"
                    f"[0:v]crop=iw:ih*0.7:0:ih*0.3,scale={w}:{half_h},unsharp=5:5:0.6:5:5:0.0{color_filter}[game];"
                    f"[cam][game]vstack[v_base]"
                )
            else:
                # Horizontal side-by-side for landscape/square (16:9, 1:1)
                filters.append(
                    f"[0:v]crop=iw*0.5:ih:0:0,scale={half_w}:{h},unsharp=5:5:0.6:5:5:0.0{color_filter}[cam];"
                    f"[0:v]crop=iw*0.7:ih:iw*0.3:0,scale={half_w}:{h},unsharp=5:5:0.6:5:5:0.0{color_filter}[game];"
                    f"[cam][game]hstack[v_base]"
                )
        elif reframe_mode == "split_reaction":
            # Equal 50/50 Dual Cam Reaction / Podcast Split
            if w < h:
                filters.append(
                    f"[0:v]scale={w}:{half_h}:force_original_aspect_ratio=increase,crop={w}:{half_h},unsharp=5:5:0.5:5:5:0.0{color_filter}[top_v];"
                    f"[0:v]scale={w}:{half_h}:force_original_aspect_ratio=increase,crop={w}:{half_h},unsharp=5:5:0.5:5:5:0.0{color_filter}[bot_v];"
                    f"[top_v][bot_v]vstack[v_base]"
                )
            else:
                filters.append(
                    f"[0:v]scale={half_w}:{h}:force_original_aspect_ratio=increase,crop={half_w}:{h},unsharp=5:5:0.5:5:5:0.0{color_filter}[left_v];"
                    f"[0:v]scale={half_w}:{h}:force_original_aspect_ratio=increase,crop={half_w}:{h},unsharp=5:5:0.5:5:5:0.0{color_filter}[right_v];"
                    f"[left_v][right_v]hstack[v_base]"
                )
        elif reframe_mode == "cinema_letterbox":
            # Cinematic Letterbox with darkened ambient glow:
            filters.append(
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=40:5,eq=brightness=-0.35:contrast=1.3[bg];"
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,unsharp=5:5:0.7:5:5:0.0{color_filter}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v_base]"
            )
        elif reframe_mode == "center_crop":
            # Universal Dynamic punch-in zoom for center crop (scales and crops center region to target AR)
            if enable_dynamic_zoom:
                crop_expr = f"crop='w=min(iw,ih*({w}/{h}))*if(lt(mod(t,3.6),2.1),1,0.93)':'h=min(ih,iw*({h}/{w}))*if(lt(mod(t,3.6),2.1),1,0.93)':x=(iw-ow)/2:y=(ih-oh)/2"
            else:
                crop_expr = f"crop='w=min(iw,ih*({w}/{h}))':'h=min(ih,iw*({h}/{w}))':x=(iw-ow)/2:y=(ih-oh)/2"
            filters.append(
                f"[0:v]{crop_expr},"
                f"scale={w}:{h}:flags=bicubic,"
                f"unsharp=5:5:0.6:5:5:0.0{color_filter}[v_base]"
            )
        else:
            # Cinematic Blurred Background (Universal default for ANY aspect ratio)
            if enable_dynamic_zoom:
                fg_crop = "crop='w=if(lt(mod(t,3.6),2.1), iw, iw*0.93)':h='if(lt(mod(t,3.6),2.1), ih, ih*0.93)':x=(iw-ow)/2:y=(ih-oh)/2,"
            else:
                fg_crop = ""
            filters.append(
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
                f"crop={w}:{h},boxblur=30:5,eq=brightness=-0.18:contrast=1.15[bg];"
                f"[0:v]{fg_crop}scale={w}:{h}:force_original_aspect_ratio=decrease,unsharp=5:5:0.6:5:5:0.0{color_filter}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v_base]"
            )

        last_v_stream = "[v_base]"

        # Animated bottom retention progress bar (draws underneath subtitles)
        if enable_progress_bar:
            bar_color = PROGRESS_BAR_COLORS.get(subtitle_preset, "0x00E6FF")
            bar_h = max(8, int(12 * (h / 1920)))
            filters.append(
                f"{last_v_stream}drawbox=x=0:y={h}-{bar_h}:w={w}:h={bar_h}:color=black@0.45:t=fill,"
                f"drawbox=x=0:y={h}-{bar_h}:w='min({w},{w}*t/{duration:.2f})':h={bar_h}:color={bar_color}:t=fill[v_prog]"
            )
            last_v_stream = "[v_prog]"

        if ass_path and os.path.exists(ass_path):
            escaped_ass = ass_path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
            filters.append(f"{last_v_stream}ass='{escaped_ass}'[v_sub]")
            last_v_stream = "[v_sub]"
        else:
            filters.append(f"{last_v_stream}null[v_sub]")
            last_v_stream = "[v_sub]"

        # Audio & Emoji extra inputs tracking
        fade_in_dur = 0.04  # Ultra-fast 40ms de-click fade-in
        loop_fade = 0.05 if enable_seamless_loop else 0.15
        fade_out_dur = min(loop_fade, duration / 5.0)
        out_start = max(0.0, duration - fade_out_dur)

        has_override_audio = bool(audio_override_path and os.path.exists(audio_override_path))
        
        extra_inputs = []
        voice_stream = None
        sfx_stream = None
        current_input_idx = 1

        if has_override_audio:
            extra_inputs.extend(["-i", audio_override_path])
            voice_stream = f"[{current_input_idx}:a]"
            current_input_idx += 1
        elif has_audio:
            voice_stream = "[0:a]"

        sfx_path = cls.get_or_create_hook_sfx() if enable_hook_sfx else None
        if enable_hook_sfx and sfx_path and os.path.exists(sfx_path):
            extra_inputs.extend(["-i", sfx_path])
            sfx_stream = f"[{current_input_idx}:a]"
            current_input_idx += 1

        # Full-color PNG Emoji overlays (fixes libass inability to render Android COLRv1 emoji font)
        valid_emoji_events = [
            ev for ev in (emoji_events or [])
            if ev.get("png_path") and os.path.exists(ev["png_path"])
        ][:15]

        if valid_emoji_events:
            scale_ref = min(w, h)
            emoji_px = max(48, int(92 * (scale_ref / 1080)))
            emoji_px -= emoji_px % 2
            margin_ratios = {"9:16": 0.25, "1:1": 0.14, "16:9": 0.12, "4:5": 0.18}
            margin_v = int(h * margin_ratios.get(aspect_ratio, 0.25))
            font_px = int(76 * (scale_ref / 1080))
            caption_emoji_y = max(20, int(h - margin_v - font_px * 2.35 - emoji_px))
            hook_emoji_y = max(12, int(h * 0.038))

            for idx, ev in enumerate(valid_emoji_events):
                extra_inputs.extend(["-i", ev["png_path"]])
                in_idx = current_input_idx
                current_input_idx += 1
                scaled_tag = f"[em_s_{idx}]"
                out_tag = "[v_out]" if idx == len(valid_emoji_events) - 1 else f"[v_em_{idx}]"
                y_pos = hook_emoji_y if ev.get("zone") == "hook" else caption_emoji_y
                s_t = max(0.0, float(ev.get("start", 0.0)))
                e_t = max(s_t + 0.1, float(ev.get("end", s_t + 0.8)))
                filters.append(f"[{in_idx}:v]scale={emoji_px}:{emoji_px}:flags=lanczos{scaled_tag}")
                filters.append(
                    f"{last_v_stream}{scaled_tag}overlay=x=(W-w)/2:y={y_pos}:enable='between(t,{s_t:.2f},{e_t:.2f})'{out_tag}"
                )
                last_v_stream = out_tag
        else:
            filters.append(f"{last_v_stream}null[v_out]")
            last_v_stream = "[v_out]"

        if voice_stream:
            if has_override_audio:
                filters.append(
                    f"{voice_stream}afade=t=in:ss=0:d={fade_in_dur:.2f},afade=t=out:st={out_start:.2f}:d={fade_out_dur:.2f}[a_voice]"
                )
            elif enable_audio_boost:
                filters.append(
                    f"{voice_stream}afade=t=in:ss=0:d={fade_in_dur:.2f},afade=t=out:st={out_start:.2f}:d={fade_out_dur:.2f},"
                    f"acompressor=threshold=-18dB:ratio=3:attack=5:release=50,volume=1.2[a_voice]"
                )
            else:
                filters.append(
                    f"{voice_stream}afade=t=in:ss=0:d={fade_in_dur:.2f},afade=t=out:st={out_start:.2f}:d={fade_out_dur:.2f}[a_voice]"
                )

            if sfx_stream:
                # Mix voice dialogue with punchy opening whoosh impact (attenuated -12dB)
                filters.append(f"{sfx_stream}volume=0.8[a_sfx]")
                filters.append(f"[a_voice][a_sfx]amix=inputs=2:duration=first:dropout_transition=2[a_out]")
                last_a_stream = "[a_out]"
            else:
                last_a_stream = "[a_voice]"
        elif sfx_stream:
            filters.append(f"{sfx_stream}volume=0.8[a_out]")
            last_a_stream = "[a_out]"
        else:
            last_a_stream = None

        filter_str = ";".join(filters)

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(start_time),
            "-t", str(duration),
            "-i", video_path,
        ]
        cmd.extend(extra_inputs)

        cmd.extend([
            "-filter_complex", filter_str,
            "-map", last_v_stream,
        ])

        if last_a_stream:
            cmd.extend(["-map", last_a_stream, "-c:a", "aac", "-b:a", audio_br])

        cmd.extend([
            "-c:v", "libx264",
            "-preset", preset,
            "-crf", crf,
            "-pix_fmt", "yuv420p",
            "-avoid_negative_ts", "make_zero",
            output_path
        ])

        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode != 0:
                raise RuntimeError(f"FFmpeg render error: {res.stderr.decode('utf-8', errors='ignore')}")
        finally:
            if sendcmd_track_path and os.path.exists(sendcmd_track_path):
                try:
                    os.remove(sendcmd_track_path)
                except Exception:
                    pass

        return output_path

    @staticmethod
    def _hex_to_rgba(hex_str: str, opacity: float = 1.0) -> tuple:
        s = (hex_str or "#FFFFFF").strip().lstrip("#")
        if len(s) != 6:
            s = "FFFFFF"
        try:
            r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except ValueError:
            r, g, b = 255, 255, 255
        a = int(round(max(0.0, min(1.0, opacity)) * 255))
        return (r, g, b, a)

    @staticmethod
    def _pick_ttf_font(font_name: str, px_size: int):
        ttf_dir = "/data/data/com.termux/files/usr/share/fonts/TTF"
        mapping = {
            "DejaVuSans-Bold": "DejaVuSans-Bold.ttf",
            "DejaVuSans": "DejaVuSans.ttf",
            "DejaVuSerif-Bold": "DejaVuSerif-Bold.ttf",
            "DejaVuSansMono-Bold": "DejaVuSansMono-Bold.ttf",
            "Arial": "DejaVuSans-Bold.ttf",
        }
        fn = mapping.get(font_name, "DejaVuSans-Bold.ttf")
        fp = os.path.join(ttf_dir, fn)
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, px_size)
            except Exception:
                pass
        return ImageFont.load_default()

    @classmethod
    def _render_graphic_overlay_png(cls, item: dict, frame_w: int, frame_h: int, out_png: str) -> tuple:
        """Renders text/heading/lower_third/callout/shape/watermark into an RGBA PNG and returns (png_path, x_px, y_px)."""
        scale_ref = min(frame_w, frame_h) / 1080.0
        kind = item.get("kind", "text")
        text = str(item.get("text") or "").strip()
        px_size = max(16, int(float(item.get("size", 44)) * scale_ref))
        font = cls._pick_ttf_font(item.get("font", "DejaVuSans-Bold"), px_size)
        fg = cls._hex_to_rgba(item.get("color", "#FFFFFF"), float(item.get("opacity", 1.0)))
        bg = cls._hex_to_rgba(item.get("bg_color", "#000000"), float(item.get("bg_opacity", 0.65)) * float(item.get("opacity", 1.0)))

        if kind == "shape":
            bw = max(60, int(px_size * 4.5))
            bh = max(40, int(px_size * 1.8))
            img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=max(10, bh // 4), fill=bg, outline=fg, width=max(2, int(3 * scale_ref)))
            if text:
                tb = draw.textbbox((0, 0), text, font=font)
                tw, th = tb[2] - tb[0], tb[3] - tb[1]
                draw.text(((bw - tw) // 2, (bh - th) // 2 - 2), text, font=font, fill=fg)
        else:
            if not text:
                text = "MONEY CLIP"
            tmp = Image.new("RGBA", (10, 10))
            td = ImageDraw.Draw(tmp)
            tb = td.textbbox((0, 0), text, font=font)
            tw = max(20, tb[2] - tb[0])
            th = max(20, tb[3] - tb[1])
            pad_x = int(px_size * (0.7 if kind in ("lower_third", "callout", "heading") else 0.45))
            pad_y = int(px_size * (0.45 if kind in ("lower_third", "callout", "heading") else 0.25))
            bw = min(frame_w - 20, tw + pad_x * 2)
            bh = min(frame_h - 20, th + pad_y * 2)
            img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)

            if kind in ("lower_third", "callout", "heading") or float(item.get("bg_opacity", 0.65)) > 0.05:
                rad = 14 if kind != "lower_third" else 8
                draw.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=rad, fill=bg)
                if kind == "lower_third":
                    draw.rectangle((0, 0, max(6, int(8 * scale_ref)), bh - 1), fill=fg)

            # Crisp dark outline + main text
            tx, ty = (bw - tw) // 2, (bh - th) // 2 - tb[1]
            stroke_w = max(1, int(2.5 * scale_ref)) if kind in ("title", "text", "watermark") else 0
            draw.text((tx, ty), text, font=font, fill=fg, stroke_width=stroke_w, stroke_fill=(0, 0, 0, fg[3]))

        os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
        img.save(out_png, "PNG")
        x_px = int((float(item.get("x", 50)) / 100.0) * frame_w - img.width / 2.0)
        y_px = int((float(item.get("y", 20)) / 100.0) * frame_h - img.height / 2.0)
        x_px = max(0, min(max(0, frame_w - img.width), x_px))
        y_px = max(0, min(max(0, frame_h - img.height), y_px))
        return out_png, x_px, y_px

    @staticmethod
    def extract_timeline_thumbnails(video_path: str, duration: float, thumb_dir: str, count: int = 8) -> list:
        """Lazily extracts lightweight 120x68 JPEG thumbnails across a video for the timeline track."""
        os.makedirs(thumb_dir, exist_ok=True)
        safe_base = os.path.splitext(os.path.basename(video_path))[0][:24]
        count = max(2, min(14, int(count)))
        dur = max(1.0, float(duration or 10.0))
        out_urls = []
        for i in range(count):
            t = round((dur * (i + 0.5)) / count, 2)
            fn = f"{safe_base}_th_{i}.jpg"
            fp = os.path.join(thumb_dir, fn)
            if not os.path.exists(fp):
                cmd = [
                    "ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", video_path,
                    "-vframes", "1", "-vf", "scale=120:68:force_original_aspect_ratio=decrease",
                    "-q:v", "6", fp
                ]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.exists(fp):
                out_urls.append(f"/stream/thumbs/{fn}")
        return out_urls

    @classmethod
    def render_studio_project(
        cls,
        project: dict,
        uploads_dir: str,
        output_dir: str,
        music_dir: str,
        output_path: str,
        mode: str = "preview",
        progress_callback=None,
        cancel_event=None,
        proc_holder: dict = None,
    ) -> str:
        """
        Full NLE rendering engine for Money Clip Studio:
        Handles multi-segment trimming/splitting/reordering, custom aspect ratios,
        custom subtitle styling presets, audio mixing/replacement/fades,
        overlay tracks, text/shape/logo graphics, and progress/ETA cancellation.
        """
        def notify(msg: str, pct: int, eta_s: float = None):
            if progress_callback:
                progress_callback(msg, pct, eta_s)

        tracks = project.get("tracks", {})
        video_clips = [c for c in tracks.get("video_clips", []) if c.get("visible", True)]
        if not video_clips:
            raise RuntimeError("No visible video clips on the timeline to render.")

        track_states = tracks.get("track_states", {})
        ar_cfg = project.get("aspect_ratio", {})
        aspect_preset = ar_cfg.get("preset", "9:16")
        reframe_mode = ar_cfg.get("reframe_mode", "smart_ai")

        exp_cfg = project.get("export_settings", {})
        res_key = "720p" if mode == "preview" else exp_cfg.get("resolution", "1080p")
        if res_key not in ("480p", "720p", "1080p", "1440p", "4k"):
            res_key = "1080p"

        if aspect_preset == "custom":
            w = max(240, min(3840, int(ar_cfg.get("custom_w", 1080))))
            h = max(240, min(3840, int(ar_cfg.get("custom_h", 1920))))
            if mode == "preview" and max(w, h) > 1280:
                scale_f = 1280.0 / max(w, h)
                w, h = int(w * scale_f), int(h * scale_f)
            w -= w % 2
            h -= h % 2
            custom_dims = (w, h)
        else:
            ar_map = ASPECT_DIMENSIONS.get(aspect_preset, ASPECT_DIMENSIONS["9:16"])
            w, h = ar_map.get(res_key, ar_map["1080p"])
            custom_dims = None

        fps = int(exp_cfg.get("fps", 30) or 30)
        if fps not in (24, 25, 30, 50, 60):
            fps = 30
        if mode == "preview":
            fps = min(30, fps)

        fmt = "mp4" if mode == "preview" else str(exp_cfg.get("format", "mp4")).lower()
        if fmt not in ("mp4", "mov", "webm"):
            fmt = "mp4"

        qual_key = "low" if mode == "preview" else str(exp_cfg.get("quality", "high")).lower()
        crf_map = {"low": "28", "medium": "23", "high": "18"}
        crf = str(max(14, min(34, int(exp_cfg.get("custom_crf", 20))))) if qual_key == "custom" else crf_map.get(qual_key, "20")
        preset = "ultrafast" if mode == "preview" or qual_key == "low" else "veryfast"

        temp_files = []
        render_succeeded = False
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        try:
            # Step 1: Assemble multi-segment timeline into unified intermediate segment
            notify("Assembling timeline video segments...", 15, None)
            seg_paths = []
            total_dur = 0.0

            for idx, vc in enumerate(video_clips):
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("Export cancelled by user.")
                src_dir = uploads_dir if vc.get("source_type") == "upload" else output_dir
                src_fp = os.path.join(src_dir, os.path.basename(vc["source_file"]))
                if not os.path.exists(src_fp):
                    raise RuntimeError(f"Source file missing: {vc['source_file']}")

                s_t = max(0.0, float(vc["start"]))
                e_t = max(s_t + 0.2, float(vc["end"]))
                seg_dur = e_t - s_t
                total_dur += seg_dur

                seg_fp = os.path.join(output_dir, f"st_seg_{uuid.uuid4().hex[:8]}.mp4")
                temp_files.append(seg_fp)
                has_a = cls.check_audio_stream(src_fp)
                vol = 0.0 if vc.get("muted") else float(vc.get("volume", 1.0))

                c = ["ffmpeg", "-y", "-accurate_seek", "-ss", f"{s_t:.3f}", "-t", f"{seg_dur:.3f}", "-i", src_fp]
                if not has_a:
                    c.extend(["-f", "lavfi", "-t", f"{seg_dur:.3f}", "-i", "anullsrc=r=44100:cl=stereo"])
                c.extend(["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(fps)])
                if has_a:
                    c.extend(["-af", f"volume={vol:.2f}", "-c:a", "aac", "-ar", "44100", "-ac", "2"])
                else:
                    c.extend(["-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-ar", "44100", "-ac", "2"])
                c.extend(["-avoid_negative_ts", "make_zero", seg_fp])

                r = subprocess.run(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if r.returncode != 0:
                    raise RuntimeError(f"Segment trim failed: {r.stderr.decode('utf-8', errors='ignore')[-400:]}")
                seg_paths.append(seg_fp)

            if len(seg_paths) == 1:
                master_seg = seg_paths[0]
            else:
                master_seg = os.path.join(output_dir, f"st_concat_{uuid.uuid4().hex[:8]}.mp4")
                concat_list = os.path.join(output_dir, f"st_list_{uuid.uuid4().hex[:8]}.txt")
                temp_files.extend([master_seg, concat_list])
                with open(concat_list, "w", encoding="utf-8") as lf:
                    for sp in seg_paths:
                        lf.write(f"file '{sp}'\n")
                r = subprocess.run(
                    ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", master_seg],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE
                )
                if r.returncode != 0:
                    raise RuntimeError(f"Segment concat failed: {r.stderr.decode('utf-8', errors='ignore')[-400:]}")

            total_dur = max(0.5, total_dur)

            # Step 2: Build ASS subtitles + emojis if subtitle track visible
            notify("Generating styled subtitles & graphics...", 35, None)
            sub_visible = track_states.get("subtitles", {}).get("visible", True)
            sub_style = project.get("subtitle_style", {})
            ass_path = None
            emoji_events = []

            if sub_visible and (project.get("subtitles") or (sub_style.get("show_hook_header") and sub_style.get("hook_headline"))):
                ass_path = os.path.join(output_dir, f"st_sub_{uuid.uuid4().hex[:8]}.ass")
                temp_files.append(ass_path)
                ass_path, emoji_events = SubtitleGenerator.generate_ass(
                    words=project.get("subtitles", []),
                    clip_start=0.0,
                    clip_end=total_dur,
                    output_ass_path=ass_path,
                    preset_name=sub_style.get("preset", "bold_viral"),
                    aspect_ratio=aspect_preset if aspect_preset != "custom" else "9:16",
                    enable_emojis=bool(sub_style.get("enable_emojis", True)),
                    words_per_group=2,
                    video_quality=res_key,
                    hook_headline=sub_style.get("hook_headline", ""),
                    show_hook_header=bool(sub_style.get("show_hook_header", True)),
                    style_override=sub_style,
                    custom_dims=custom_dims,
                )

            # Step 3: Build filtergraph (reframe -> progress -> ASS -> emojis -> V2 overlay -> Text/Graphics)
            eff = project.get("effects", {})
            color_filter = ",eq=saturation=1.16:contrast=1.08:brightness=-0.02" if eff.get("color_pop", True) else ""
            filters = []
            half_h, half_w = h // 2, w // 2

            if reframe_mode == "smart_ai":
                sendcmd_path = os.path.join(output_dir, f"st_track_{uuid.uuid4().hex[:8]}.txt")
                temp_files.append(sendcmd_path)
                t_info = VideoReframer.generate_smart_crop_track(master_seg, 0.0, total_dur, w, h, sendcmd_path, sample_fps=4.0)
                esc_cmd = sendcmd_path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
                z = f",crop='w=iw*if(lt(mod(t,3.6),2.1),1,0.93)':'h=ih*if(lt(mod(t,3.6),2.1),1,0.93)':x=(iw-ow)/2:y=(ih-oh)/2" if eff.get("dynamic_zoom", True) else ""
                filters.append(f"[0:v]sendcmd=f='{esc_cmd}',crop=w={t_info['crop_w']}:h={t_info['crop_h']}:x={t_info['init_x']}:y={t_info['init_y']}{z},scale={w}:{h}:flags=bicubic,unsharp=5:5:0.6:5:5:0.0{color_filter}[v_base]")
            elif reframe_mode == "center_crop":
                crop_expr = f"crop='w=min(iw,ih*({w}/{h}))':'h=min(ih,iw*({h}/{w}))':x=(iw-ow)/2:y=(ih-oh)/2"
                filters.append(f"[0:v]{crop_expr},scale={w}:{h}:flags=bicubic,unsharp=5:5:0.6:5:5:0.0{color_filter}[v_base]")
            elif reframe_mode == "cinema_letterbox":
                filters.append(
                    f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=40:5,eq=brightness=-0.35:contrast=1.3[bg];"
                    f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,unsharp=5:5:0.7:5:5:0.0{color_filter}[fg];"
                    f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v_base]"
                )
            elif reframe_mode == "split_gaming":
                filters.append(
                    f"[0:v]crop=iw:ih*0.5:0:0,scale={w}:{half_h}{color_filter}[cam];"
                    f"[0:v]crop=iw:ih*0.7:0:ih*0.3,scale={w}:{half_h}{color_filter}[game];"
                    f"[cam][game]vstack[v_base]" if w < h else
                    f"[0:v]crop=iw*0.5:ih:0:0,scale={half_w}:{h}{color_filter}[cam];"
                    f"[0:v]crop=iw*0.7:ih:iw*0.3:0,scale={half_w}:{h}{color_filter}[game];"
                    f"[cam][game]hstack[v_base]"
                )
            else:
                # blurred_background default (never stretches)
                fg_crop = "crop='w=if(lt(mod(t,3.6),2.1), iw, iw*0.93)':h='if(lt(mod(t,3.6),2.1), ih, ih*0.93)':x=(iw-ow)/2:y=(ih-oh)/2," if eff.get("dynamic_zoom", True) else ""
                filters.append(
                    f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=30:5,eq=brightness=-0.18:contrast=1.15[bg];"
                    f"[0:v]{fg_crop}scale={w}:{h}:force_original_aspect_ratio=decrease,unsharp=5:5:0.6:5:5:0.0{color_filter}[fg];"
                    f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v_base]"
                )

            last_v = "[v_base]"
            if eff.get("progress_bar", True):
                bar_color = PROGRESS_BAR_COLORS.get(sub_style.get("preset", "hormozi"), "0x00E6FF")
                bar_h = max(8, int(12 * (h / 1920)))
                filters.append(
                    f"{last_v}drawbox=x=0:y={h}-{bar_h}:w={w}:h={bar_h}:color=black@0.45:t=fill,"
                    f"drawbox=x=0:y={h}-{bar_h}:w='min({w},{w}*t/{total_dur:.2f})':h={bar_h}:color={bar_color}:t=fill[v_prog]"
                )
                last_v = "[v_prog]"

            if ass_path and os.path.exists(ass_path):
                esc_ass = ass_path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
                filters.append(f"{last_v}ass='{esc_ass}'[v_sub]")
                last_v = "[v_sub]"

            extra_inputs = []
            in_idx = 1

            # Emoji PNG overlays
            valid_ems = [ev for ev in emoji_events if ev.get("png_path") and os.path.exists(ev["png_path"])][:12]
            if valid_ems:
                scale_ref = min(w, h)
                e_px = max(44, int(90 * (scale_ref / 1080)))
                e_px -= e_px % 2
                cap_y = max(20, int(h * 0.65))
                hook_y = max(12, int(h * 0.038))
                for i, ev in enumerate(valid_ems):
                    extra_inputs.extend(["-i", ev["png_path"]])
                    filters.append(f"[{in_idx}:v]scale={e_px}:{e_px}:flags=lanczos[ems_{i}]")
                    yp = hook_y if ev.get("zone") == "hook" else cap_y
                    st_t, en_t = float(ev.get("start", 0.0)), float(ev.get("end", 0.8))
                    out_t = f"[vem_{i}]"
                    filters.append(f"{last_v}[ems_{i}]overlay=x=(W-w)/2:y={yp}:enable='between(t,{st_t:.2f},{en_t:.2f})'{out_t}")
                    last_v = out_t
                    in_idx += 1

            # Track 2: Additional video/image overlay clips
            if track_states.get("overlay", {}).get("visible", True):
                for ov in tracks.get("overlay_clips", []):
                    if not ov.get("visible", True):
                        continue
                    ov_fp = os.path.join(uploads_dir, os.path.basename(ov["file"]))
                    if not os.path.exists(ov_fp):
                        continue
                    extra_inputs.extend(["-i", ov_fp])
                    ow = max(40, int(w * (float(ov.get("scale", 28)) / 100.0)))
                    ow -= ow % 2
                    ox = int(w * (float(ov.get("x", 65)) / 100.0))
                    oy = int(h * (float(ov.get("y", 10)) / 100.0))
                    op = float(ov.get("opacity", 1.0))
                    st_t, en_t = float(ov.get("start", 0.0)), float(ov.get("end", total_dur))
                    ov_tag = f"[ovv_{in_idx}]"
                    out_t = f"[vov_{in_idx}]"
                    alpha_flt = f",format=rgba,colorchannelmixer=aa={op:.2f}" if op < 0.99 else ""
                    filters.append(f"[{in_idx}:v]scale={ow}:-2{alpha_flt}{ov_tag}")
                    filters.append(f"{last_v}{ov_tag}overlay=x={ox}:y={oy}:enable='between(t,{st_t:.2f},{en_t:.2f})'{out_t}")
                    last_v = out_t
                    in_idx += 1

            # Track 5: Text & Graphics / Watermark / Logo Overlays
            if track_states.get("graphics", {}).get("visible", True):
                for idx_t, txt in enumerate(tracks.get("text_overlays", [])):
                    st_t, en_t = float(txt.get("start", 0.0)), float(txt.get("end", total_dur))
                    if txt.get("kind") in ("logo", "watermark") and txt.get("image_file"):
                        img_fp = os.path.join(uploads_dir, os.path.basename(txt["image_file"]))
                        if os.path.exists(img_fp):
                            extra_inputs.extend(["-i", img_fp])
                            lw = max(40, int(w * (float(txt.get("size", 22)) / 100.0)))
                            lw -= lw % 2
                            lx = int((float(txt.get("x", 85)) / 100.0) * w - lw / 2)
                            ly = int((float(txt.get("y", 10)) / 100.0) * h - lw / 2)
                            lx = max(0, min(max(0, w - lw), lx))
                            ly = max(0, min(max(0, h - 20), ly))
                            op = float(txt.get("opacity", 0.9))
                            filters.append(f"[{in_idx}:v]scale={lw}:-2,format=rgba,colorchannelmixer=aa={op:.2f}[lg_{idx_t}]")
                            out_t = f"[vlg_{idx_t}]"
                            filters.append(f"{last_v}[lg_{idx_t}]overlay=x={lx}:y={ly}:enable='between(t,{st_t:.2f},{en_t:.2f})'{out_t}")
                            last_v = out_t
                            in_idx += 1
                            continue

                    png_out = os.path.join(output_dir, f"st_gfx_{uuid.uuid4().hex[:8]}.png")
                    temp_files.append(png_out)
                    _, gx, gy = cls._render_graphic_overlay_png(txt, w, h, png_out)
                    extra_inputs.extend(["-i", png_out])
                    out_t = f"[vgfx_{idx_t}]"
                    filters.append(f"{last_v}[{in_idx}:v]overlay=x={gx}:y={gy}:enable='between(t,{st_t:.2f},{en_t:.2f})'{out_t}")
                    last_v = out_t
                    in_idx += 1

            filters.append(f"{last_v}fps={fps}[v_final]")

            # Step 4: Audio editing (original volume/mute/fade/trim + replace or mix BGM + hook SFX)
            aud_cfg = tracks.get("audio", {})
            aud_visible = track_states.get("audio", {}).get("visible", True)
            aud_mode = aud_cfg.get("mode", "original")
            orig_muted = bool(aud_cfg.get("original_muted", False)) or (not aud_visible)
            orig_vol = 0.0 if orig_muted else float(aud_cfg.get("original_volume", 1.0))
            fade_in = max(0.0, float(aud_cfg.get("fade_in", 0.05)))
            fade_out = min(total_dur / 3.0, max(0.0, float(aud_cfg.get("fade_out", 0.15))))
            out_st = max(0.0, total_dur - fade_out)
            a_trim_s = max(0.0, float(aud_cfg.get("audio_trim_start", 0.0)))
            a_trim_e = max(a_trim_s + 0.1, min(total_dur, float(aud_cfg.get("audio_trim_end", total_dur))))

            # Audio processing: replace with valid file OR process original (+ optional BGM)
            fade_flt = ""
            if fade_in > 0.01:
                fade_flt += f",afade=t=in:ss=0:d={fade_in:.2f}"
            if fade_out > 0.01:
                fade_flt += f",afade=t=out:st={out_st:.2f}:d={fade_out:.2f}"

            audio_mix_streams = []
            rep_fp = os.path.join(uploads_dir, os.path.basename(aud_cfg["replacement_file"])) if (aud_mode == "replace" and aud_cfg.get("replacement_file")) else ""
            if rep_fp and os.path.exists(rep_fp):
                sync_off = float(aud_cfg.get("sync_offset", 0.0))
                if sync_off >= 0:
                    extra_inputs.extend(["-itsoffset", f"{sync_off:.2f}", "-stream_loop", "-1", "-i", rep_fp])
                else:
                    extra_inputs.extend(["-ss", f"{abs(sync_off):.2f}", "-stream_loop", "-1", "-i", rep_fp])
                filters.append(f"[{in_idx}:a]aresample=44100,atrim=0:{total_dur:.2f},volume={float(aud_cfg.get('original_volume', 1.0)):.2f}{fade_flt}[a_rep]")
                audio_mix_streams.append("[a_rep]")
                in_idx += 1
            else:
                comp_flt = ",acompressor=threshold=-18dB:ratio=3:attack=5:release=50" if eff.get("audio_boost", True) and orig_vol > 0 else ""
                trim_vol_expr = f",volume='if(between(t,{a_trim_s:.2f},{a_trim_e:.2f}),{orig_vol:.2f},0)':eval=frame"
                filters.append(f"[0:a]aresample=44100{trim_vol_expr}{comp_flt}{fade_flt}[a_orig]")
                audio_mix_streams.append("[a_orig]")

                if aud_mode == "mix_bgm" and aud_cfg.get("bgm_file"):
                    bgm_name = os.path.basename(aud_cfg["bgm_file"])
                    bgm_fp = os.path.join(music_dir, bgm_name)
                    if not os.path.exists(bgm_fp):
                        bgm_fp = os.path.join(uploads_dir, bgm_name)
                    if os.path.exists(bgm_fp):
                        sync_off = float(aud_cfg.get("sync_offset", 0.0))
                        if sync_off >= 0:
                            extra_inputs.extend(["-itsoffset", f"{sync_off:.2f}", "-stream_loop", "-1", "-i", bgm_fp])
                        else:
                            extra_inputs.extend(["-ss", f"{abs(sync_off):.2f}", "-stream_loop", "-1", "-i", bgm_fp])
                        bgm_vol = float(aud_cfg.get("bgm_volume", 0.25))
                        filters.append(f"[{in_idx}:a]aresample=44100,atrim=0:{total_dur:.2f},volume={bgm_vol:.2f}{fade_flt}[a_bgm]")
                        audio_mix_streams.append("[a_bgm]")
                        in_idx += 1

            sfx_path = cls.get_or_create_hook_sfx() if eff.get("hook_sfx", True) else None
            if sfx_path and os.path.exists(sfx_path):
                extra_inputs.extend(["-i", sfx_path])
                filters.append(f"[{in_idx}:a]aresample=44100,volume=0.75[a_sfx]")
                audio_mix_streams.append("[a_sfx]")
                in_idx += 1

            if len(audio_mix_streams) == 1:
                filters.append(f"{audio_mix_streams[0]}anull[a_final]")
            else:
                filters.append(f"{''.join(audio_mix_streams)}amix=inputs={len(audio_mix_streams)}:duration=first:dropout_transition=2:normalize=0[a_final]")

            cmd = ["ffmpeg", "-y", "-progress", "pipe:1", "-loglevel", "warning", "-i", master_seg]
            cmd.extend(extra_inputs)
            cmd.extend(["-filter_complex", ";".join(filters), "-map", "[v_final]", "-map", "[a_final]"])

            if fmt == "webm":
                cmd.extend(["-c:v", "libvpx", "-crf", crf, "-b:v", "0", "-c:a", "libopus", "-b:a", "128k"])
            else:
                cmd.extend(["-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k"])
                if fmt == "mp4":
                    cmd.extend(["-movflags", "+faststart"])

            cmd.extend(["-t", f"{total_dur:.3f}", output_path])

            notify(f"Rendering {w}x{h} @ {fps}fps ({fmt.upper()})...", 45, None)
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
            if proc_holder is not None:
                proc_holder["proc"] = proc

            t_start = time.time()
            last_pct = 45
            stderr_txt = ""
            try:
                while True:
                    if cancel_event and cancel_event.is_set():
                        proc.kill()
                        proc.wait()
                        raise RuntimeError("Export cancelled by user.")
                    line = proc.stdout.readline()
                    if not line:
                        if proc.poll() is not None:
                            break
                        time.sleep(0.05)
                        continue
                    line = line.strip()
                    if line.startswith("out_time_us="):
                        try:
                            us = int(line.split("=", 1)[1])
                            sec = min(total_dur, max(0.0, us / 1_000_000.0))
                            frac = sec / total_dur
                            pct = min(98, 45 + int(frac * 53))
                            elapsed = time.time() - t_start
                            eta_s = (elapsed / frac - elapsed) if frac > 0.08 else None
                            if pct > last_pct:
                                last_pct = pct
                                notify(f"Encoding frame-accurate output ({pct}%)...", pct, eta_s)
                        except ValueError:
                            pass
                    elif line == "progress=end":
                        break

                stderr_txt = proc.stderr.read() if proc.stderr else ""
                rc = proc.wait()
            finally:
                for stream in (proc.stdout, proc.stderr):
                    if stream:
                        try:
                            stream.close()
                        except Exception:
                            pass
            if rc != 0 or not os.path.exists(output_path):
                raise RuntimeError(f"FFmpeg Studio render error: {stderr_txt[-500:]}")

            render_succeeded = True
            notify("Export finished!", 100, 0)
            return output_path
        finally:
            if not render_succeeded and os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            for tf in temp_files:
                if os.path.exists(tf):
                    try:
                        os.remove(tf)
                    except Exception:
                        pass

