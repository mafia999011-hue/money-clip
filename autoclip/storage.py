import os
import re
import json
import uuid
import math
import wave
import struct
import threading
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
PROJECTS_DIR = os.path.join(DATA_DIR, "projects")
PRESETS_FILE = os.path.join(DATA_DIR, "custom_presets.json")
MUSIC_DIR = os.path.join(DATA_DIR, "assets", "music")

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".aac", ".m4a", ".ogg"}
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def sanitize_id(raw_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(raw_id or ""))[:48]


def sanitize_filename_in_dir(filename: str, base_dir: str, allowed_exts: set = None) -> str:
    """Validates a filename without allowing directory traversal or unsafe paths."""
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return ""
    safe = os.path.basename(filename).strip()
    if not safe or safe.startswith("."):
        return ""
    if allowed_exts:
        _, ext = os.path.splitext(safe.lower())
        if ext not in allowed_exts:
            return ""
    full_path = os.path.abspath(os.path.join(base_dir, safe))
    base_abs = os.path.abspath(base_dir)
    if not full_path.startswith(base_abs + os.sep):
        return ""
    return safe


def ensure_builtin_music_tracks() -> list:
    """Synthesizes compact procedural royalty-free background music loops if missing."""
    os.makedirs(MUSIC_DIR, exist_ok=True)
    tracks = [
        {"id": "chill_lofi.wav", "label": "🎧 Chill Lo-Fi Groove", "freq": 220.0, "tempo": 1.5, "mode": "lofi"},
        {"id": "energetic_synth.wav", "label": "⚡ Viral Synth Drive", "freq": 330.0, "tempo": 2.4, "mode": "synth"},
        {"id": "cinematic_pulse.wav", "label": "🎬 Cinematic Tension Pulse", "freq": 110.0, "tempo": 1.0, "mode": "pulse"},
    ]
    sr = 22050
    dur = 12.0
    n_samples = int(sr * dur)

    for tr in tracks:
        p = os.path.join(MUSIC_DIR, tr["id"])
        if os.path.exists(p) and os.path.getsize(p) > 10000:
            continue
        frames = bytearray()
        f0 = tr["freq"]
        tempo = tr["tempo"]
        mode = tr["mode"]
        for i in range(n_samples):
            t = i / sr
            beat = (t * tempo) % 1.0
            env = math.exp(-3.5 * beat)
            if mode == "lofi":
                chord = (
                    0.45 * math.sin(2 * math.pi * f0 * t)
                    + 0.30 * math.sin(2 * math.pi * (f0 * 1.2) * t)
                    + 0.25 * math.sin(2 * math.pi * (f0 * 1.5) * t)
                )
                sample = int(chord * (0.4 + 0.6 * env) * 6500)
            elif mode == "synth":
                arp = [1.0, 1.25, 1.5, 1.875][int(t * tempo * 2) % 4]
                bass = 0.5 * math.sin(2 * math.pi * (f0 * 0.5) * t)
                lead = 0.5 * math.sin(2 * math.pi * (f0 * arp) * t) * env
                sample = int((bass + lead) * 7000)
            else:
                sub = math.sin(2 * math.pi * f0 * t) * (0.45 + 0.55 * env)
                harm = 0.3 * math.sin(2 * math.pi * (f0 * 2.0) * t) * math.exp(-5.0 * beat)
                sample = int((sub + harm) * 7500)
            sample = max(-32767, min(32767, sample))
            frames.extend(struct.pack("<h", sample))

        with wave.open(p, "w") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(frames)

    return [{"file": t["id"], "label": t["label"]} for t in tracks]

class HistoryStorage:
    def __init__(self, data_file: str = "data/history.json"):
        self.data_file = data_file
        os.makedirs(os.path.dirname(os.path.abspath(self.data_file)), exist_ok=True)
        if not os.path.exists(self.data_file):
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump([], f)

    def get_all_clips(self) -> list:
        try:
            with open(self.data_file, "r", encoding="utf-8") as f:
                clips = json.load(f)
                return sorted(clips, key=lambda x: x.get("created_at", ""), reverse=True)
        except Exception:
            return []

    def save_clips(self, new_clips: list):
        current = self.get_all_clips()
        existing_files = {c.get("video_file") for c in current}
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        for clip in new_clips:
            v_file = clip.get("video_file")
            if v_file and v_file not in existing_files:
                clip_copy = dict(clip)
                clip_copy["created_at"] = now_str
                current.append(clip_copy)

        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)

    def delete_clip(self, video_file: str, output_dir: str = "output") -> bool:
        clips = self.get_all_clips()
        updated = [c for c in clips if c.get("video_file") != video_file]
        
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(updated, f, indent=2)

        # Remove video file and associated ASS file if they exist
        video_path = os.path.join(output_dir, video_file)
        if os.path.exists(video_path):
            try:
                os.remove(video_path)
            except Exception:
                pass

        base, _ = os.path.splitext(video_file)
        ass_path = os.path.join(output_dir, f"{base}.ass")
        if os.path.exists(ass_path):
            try:
                os.remove(ass_path)
            except Exception:
                pass

        return True

    def get_clip_by_file(self, video_file: str) -> dict:
        clips = self.get_all_clips()
        for c in clips:
            if c.get("video_file") == video_file:
                return c
        return None

    def upsert_clip(self, clip_data: dict):
        v_file = clip_data.get("video_file")
        if not v_file:
            return
        clips = self.get_all_clips()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        found = False
        for idx, c in enumerate(clips):
            if c.get("video_file") == v_file:
                merged = dict(c)
                merged.update(clip_data)
                merged.setdefault("created_at", now_str)
                clips[idx] = merged
                found = True
                break
        if not found:
            new_c = dict(clip_data)
            new_c["created_at"] = now_str
            clips.insert(0, new_c)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(clips, f, indent=2)


class StudioProjectStore:
    """Thread-safe persistence for Money Clip Studio projects, versions, and custom subtitle presets."""

    _lock = threading.Lock()

    @staticmethod
    def default_project(
        project_name: str = "Untitled Edit",
        source_filename: str = "",
        source_type: str = "upload",
        source_duration: float = 20.0,
        start_time: float = 0.0,
        end_time: float = None,
        words: list = None,
        hook_headline: str = "",
        settings: dict = None,
        linked_clip_file: str = "",
    ) -> dict:
        s_t = max(0.0, float(start_time or 0.0))
        src_dur = max(1.0, float(source_duration or 20.0))
        e_t = float(end_time) if end_time is not None else min(src_dur, s_t + 25.0)
        e_t = max(s_t + 0.5, min(src_dur, e_t))
        cfg = settings or {}
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        pid = f"proj_{uuid.uuid4().hex[:10]}"

        return {
            "project_id": pid,
            "project_name": (project_name or "Untitled Edit")[:80],
            "version": 1,
            "created_at": now_str,
            "updated_at": now_str,
            "linked_clip_file": linked_clip_file or "",
            "source_media": {
                "type": source_type,
                "filename": source_filename,
                "duration": round(src_dur, 2),
            },
            "tracks": {
                "video_clips": [
                    {
                        "id": f"vc_{uuid.uuid4().hex[:6]}",
                        "label": "Main Clip",
                        "source_file": source_filename,
                        "source_type": source_type,
                        "start": round(s_t, 2),
                        "end": round(e_t, 2),
                        "volume": 1.0,
                        "muted": False,
                        "visible": True,
                    }
                ],
                "overlay_clips": [],
                "audio": {
                    "mode": "original",
                    "original_volume": 1.0,
                    "original_muted": False,
                    "fade_in": 0.05,
                    "fade_out": 0.15,
                    "audio_trim_start": 0.0,
                    "audio_trim_end": round(e_t - s_t, 2),
                    "bgm_file": "",
                    "bgm_volume": 0.25,
                    "replacement_file": "",
                    "sync_offset": 0.0,
                },
                "text_overlays": [],
                "track_states": {
                    "video": {"visible": True, "locked": False},
                    "overlay": {"visible": True, "locked": False},
                    "subtitles": {"visible": True, "locked": False},
                    "audio": {"visible": True, "locked": False},
                    "graphics": {"visible": True, "locked": False},
                },
            },
            "subtitles": words or [],
            "subtitle_style": {
                "preset": cfg.get("subtitle_preset", "bold_viral"),
                "font": "Arial",
                "font_size": 76,
                "color": "#FFFFFF",
                "highlight_color": "#FFE600",
                "outline_color": "#000000",
                "outline_width": 8,
                "shadow": 4,
                "bg_color": "#000000",
                "bg_opacity": 0.0,
                "position": "bottom",
                "alignment": "center",
                "animation": "karaoke_pop",
                "enable_emojis": bool(cfg.get("enable_emojis", True)),
                "hook_headline": hook_headline or "",
                "show_hook_header": bool(cfg.get("show_hook_header", True)),
            },
            "aspect_ratio": {
                "preset": cfg.get("aspect_ratio", "9:16"),
                "custom_w": 1080,
                "custom_h": 1920,
                "reframe_mode": cfg.get("reframe_mode", "smart_ai"),
            },
            "effects": {
                "dynamic_zoom": bool(cfg.get("enable_dynamic_zoom", True)),
                "progress_bar": bool(cfg.get("enable_progress_bar", True)),
                "color_pop": bool(cfg.get("enable_color_pop", True)),
                "audio_boost": bool(cfg.get("enable_audio_boost", True)),
                "hook_sfx": bool(cfg.get("enable_hook_sfx", True)),
                "seamless_loop": bool(cfg.get("enable_seamless_loop", True)),
            },
            "export_settings": {
                "resolution": cfg.get("video_quality", "1080p"),
                "fps": 30,
                "format": "mp4",
                "quality": "high",
                "custom_crf": 20,
            },
        }

    @classmethod
    def validate_and_sanitize_project(cls, proj: dict, uploads_dir: str, output_dir: str) -> dict:
        if not isinstance(proj, dict):
            raise ValueError("Invalid project payload")

        pid = sanitize_id(proj.get("project_id", "")) or f"proj_{uuid.uuid4().hex[:10]}"
        proj["project_id"] = pid
        proj["project_name"] = str(proj.get("project_name") or "Untitled Edit")[:80]
        proj["version"] = max(1, int(proj.get("version") or 1))
        proj["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if proj.get("linked_clip_file"):
            proj["linked_clip_file"] = sanitize_filename_in_dir(proj["linked_clip_file"], output_dir, ALLOWED_VIDEO_EXTS)

        src_media = proj.get("source_media") or {}
        src_type = "upload" if src_media.get("type") == "upload" else "clip"
        base_dir = uploads_dir if src_type == "upload" else output_dir
        safe_src = sanitize_filename_in_dir(src_media.get("filename", ""), base_dir, ALLOWED_VIDEO_EXTS)
        src_dur = max(1.0, float(src_media.get("duration") or 60.0))
        proj["source_media"] = {
            "type": src_type,
            "filename": safe_src,
            "duration": round(src_dur, 2),
        }

        def _finite_float(val, name: str) -> float:
            try:
                num = float(val)
            except (TypeError, ValueError):
                raise ValueError(f"Invalid numeric timestamp for {name}")
            if not math.isfinite(num):
                raise ValueError(f"Non-finite timestamp for {name}")
            return num

        def _parse_range(item: dict, default_end: float, label: str, max_dur: float = None, min_len: float = 0.05) -> tuple:
            s = _finite_float(item.get("start", 0.0), f"{label}.start")
            e = _finite_float(item.get("end", default_end), f"{label}.end")
            if s < 0 or e < 0:
                raise ValueError(f"Negative timestamps are not allowed in {label}")
            if e <= s:
                raise ValueError(f"Invalid range in {label}: end ({e}) must be greater than start ({s})")
            if max_dur is not None:
                if s >= max_dur:
                    raise ValueError(f"Start timestamp ({s}) exceeds media duration ({max_dur}) in {label}")
                if e > max_dur + 0.5:
                    raise ValueError(f"End timestamp ({e}) exceeds media duration ({max_dur}) in {label}")
                e = min(max_dur, e)
            if e - s < min_len:
                raise ValueError(f"Duration too short in {label} (minimum {min_len}s)")
            return s, e

        if src_media.get("filename") and not safe_src:
            raise ValueError("Invalid or unsupported source video filename")

        tracks = proj.get("tracks") or {}
        raw_vcs = tracks.get("video_clips") or []
        clean_vcs = []
        total_tl_dur = 0.0
        for vc in raw_vcs[:30]:
            vc_type = "upload" if vc.get("source_type") == "upload" else "clip"
            vc_dir = uploads_dir if vc_type == "upload" else output_dir
            vc_file = sanitize_filename_in_dir(vc.get("source_file", "") or safe_src, vc_dir, ALLOWED_VIDEO_EXTS)
            if not vc_file:
                raise ValueError("Invalid or disallowed video clip filename")
            s, e = _parse_range(vc, src_dur, "video_clip", max_dur=src_dur, min_len=0.2)
            total_tl_dur += (e - s)
            clean_vcs.append({
                "id": sanitize_id(vc.get("id", "")) or f"vc_{uuid.uuid4().hex[:6]}",
                "label": str(vc.get("label") or "Clip")[:40],
                "source_file": vc_file,
                "source_type": vc_type,
                "start": round(s, 3),
                "end": round(e, 3),
                "volume": max(0.0, min(3.0, _finite_float(vc.get("volume", 1.0), "video_clip.volume"))),
                "muted": bool(vc.get("muted", False)),
                "visible": bool(vc.get("visible", True)),
            })
        tracks["video_clips"] = clean_vcs

        clean_overlays = []
        for ov in (tracks.get("overlay_clips") or [])[:15]:
            ov_file = sanitize_filename_in_dir(ov.get("file", ""), uploads_dir, ALLOWED_VIDEO_EXTS | ALLOWED_IMAGE_EXTS)
            if not ov_file:
                raise ValueError("Invalid or disallowed overlay clip filename")
            s, e = _parse_range(ov, 3.0, "overlay_clip", max_dur=None, min_len=0.1)
            clean_overlays.append({
                "id": sanitize_id(ov.get("id", "")) or f"ov_{uuid.uuid4().hex[:6]}",
                "label": str(ov.get("label") or ov_file)[:40],
                "file": ov_file,
                "start": round(s, 2),
                "end": round(e, 2),
                "x": max(0, min(95, int(ov.get("x", 65)))),
                "y": max(0, min(95, int(ov.get("y", 10)))),
                "scale": max(10, min(100, int(ov.get("scale", 28)))),
                "opacity": max(0.05, min(1.0, float(ov.get("opacity", 1.0)))),
                "visible": bool(ov.get("visible", True)),
            })
        tracks["overlay_clips"] = clean_overlays

        aud = tracks.get("audio") or {}
        mode = aud.get("mode", "original")
        if mode not in ("original", "replace", "mix_bgm"):
            mode = "original"
        bgm_file = str(aud.get("bgm_file") or "")
        safe_bgm = (
            sanitize_filename_in_dir(bgm_file, MUSIC_DIR, ALLOWED_AUDIO_EXTS)
            or sanitize_filename_in_dir(bgm_file, uploads_dir, ALLOWED_AUDIO_EXTS)
        )
        if bgm_file and not safe_bgm:
            raise ValueError("Invalid or disallowed background music filename")
        raw_repl = str(aud.get("replacement_file") or "")
        safe_repl = sanitize_filename_in_dir(raw_repl, uploads_dir, ALLOWED_AUDIO_EXTS)
        if raw_repl and not safe_repl:
            raise ValueError("Invalid or disallowed replacement audio filename")
        a_trim_s = _finite_float(aud.get("audio_trim_start", 0.0), "audio.trim_start")
        a_trim_e = _finite_float(aud.get("audio_trim_end", max(1.0, total_tl_dur)), "audio.trim_end")
        if a_trim_s < 0 or a_trim_e < 0 or a_trim_e <= a_trim_s:
            raise ValueError("Invalid audio trim range: end must be greater than start and non-negative")
        tracks["audio"] = {
            "mode": mode,
            "original_volume": max(0.0, min(3.0, _finite_float(aud.get("original_volume", 1.0), "audio.volume"))),
            "original_muted": bool(aud.get("original_muted", False)),
            "fade_in": max(0.0, min(5.0, _finite_float(aud.get("fade_in", 0.05), "audio.fade_in"))),
            "fade_out": max(0.0, min(5.0, _finite_float(aud.get("fade_out", 0.15), "audio.fade_out"))),
            "audio_trim_start": round(a_trim_s, 2),
            "audio_trim_end": round(a_trim_e, 2),
            "bgm_file": safe_bgm,
            "bgm_volume": max(0.0, min(2.0, _finite_float(aud.get("bgm_volume", 0.25), "audio.bgm_volume"))),
            "replacement_file": safe_repl,
            "sync_offset": max(-5.0, min(5.0, _finite_float(aud.get("sync_offset", 0.0), "audio.sync_offset"))),
        }

        clean_texts = []
        for txt in (tracks.get("text_overlays") or [])[:30]:
            kind = txt.get("kind", "text")
            if kind not in ("title", "heading", "lower_third", "text", "callout", "shape", "watermark", "logo"):
                kind = "text"
            raw_img = str(txt.get("image_file") or "")
            img_file = sanitize_filename_in_dir(raw_img, uploads_dir, ALLOWED_IMAGE_EXTS)
            if raw_img and not img_file:
                raise ValueError("Invalid or disallowed graphic image filename")
            s, e = _parse_range(txt, 3.0, "text_overlay", max_dur=None, min_len=0.1)
            clean_texts.append({
                "id": sanitize_id(txt.get("id", "")) or f"tx_{uuid.uuid4().hex[:6]}",
                "kind": kind,
                "text": str(txt.get("text") or "")[:140],
                "image_file": img_file,
                "x": max(0, min(100, float(txt.get("x", 50)))),
                "y": max(0, min(100, float(txt.get("y", 20)))),
                "size": max(12, min(140, int(txt.get("size", 42)))),
                "font": str(txt.get("font") or "DejaVuSans-Bold")[:40],
                "color": str(txt.get("color") or "#FFFFFF")[:16],
                "bg_color": str(txt.get("bg_color") or "#000000")[:16],
                "bg_opacity": max(0.0, min(1.0, float(txt.get("bg_opacity", 0.6)))),
                "opacity": max(0.05, min(1.0, float(txt.get("opacity", 1.0)))),
                "start": round(s, 2),
                "end": round(e, 2),
                "animation": str(txt.get("animation") or "fade")[:20],
            })
        tracks["text_overlays"] = clean_texts
        proj["tracks"] = tracks

        clean_subs = []
        for sub in (proj.get("subtitles") or [])[:1200]:
            w_txt = str(sub.get("word", "")).strip()
            if not w_txt:
                continue
            s, e = _parse_range(sub, 0.3, "subtitle", max_dur=None, min_len=0.05)
            clean_subs.append({
                "word": w_txt[:60],
                "start": round(s, 3),
                "end": round(e, 3),
                "emoji": str(sub.get("emoji") or "")[:8],
            })
        proj["subtitles"] = clean_subs
        return proj

    @classmethod
    def list_projects(cls) -> list:
        os.makedirs(PROJECTS_DIR, exist_ok=True)
        items = []
        with cls._lock:
            for fn in os.listdir(PROJECTS_DIR):
                if not fn.endswith(".json") or fn.endswith("_versions.json"):
                    continue
                fp = os.path.join(PROJECTS_DIR, fn)
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    items.append({
                        "project_id": d.get("project_id"),
                        "project_name": d.get("project_name"),
                        "version": d.get("version", 1),
                        "updated_at": d.get("updated_at", ""),
                        "source_media": d.get("source_media", {}),
                        "linked_clip_file": d.get("linked_clip_file", ""),
                    })
                except Exception:
                    pass
        return sorted(items, key=lambda x: x.get("updated_at", ""), reverse=True)

    @classmethod
    def get_project(cls, project_id: str) -> dict:
        pid = sanitize_id(project_id)
        if not pid:
            return None
        fp = os.path.join(PROJECTS_DIR, f"{pid}.json")
        if not os.path.exists(fp):
            return None
        with cls._lock:
            with open(fp, "r", encoding="utf-8") as f:
                return json.load(f)

    @classmethod
    def save_project(cls, proj: dict, create_version_snapshot: bool = False) -> dict:
        os.makedirs(PROJECTS_DIR, exist_ok=True)
        pid = sanitize_id(proj.get("project_id", ""))
        if not pid:
            raise ValueError("Invalid project_id")
        fp = os.path.join(PROJECTS_DIR, f"{pid}.json")
        vfp = os.path.join(PROJECTS_DIR, f"{pid}_versions.json")

        with cls._lock:
            if create_version_snapshot:
                proj["version"] = int(proj.get("version", 1)) + 1
                versions = []
                if os.path.exists(vfp):
                    try:
                        with open(vfp, "r", encoding="utf-8") as vf:
                            versions = json.load(vf)
                    except Exception:
                        versions = []
                versions.insert(0, dict(proj))
                versions = versions[:12]
                tmp_v = f"{vfp}.tmp"
                with open(tmp_v, "w", encoding="utf-8") as vf:
                    json.dump(versions, vf, indent=2)
                os.replace(tmp_v, vfp)

            tmp = f"{fp}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(proj, f, indent=2)
            os.replace(tmp, fp)
        return proj

    @classmethod
    def get_versions(cls, project_id: str) -> list:
        pid = sanitize_id(project_id)
        if not pid:
            return []
        vfp = os.path.join(PROJECTS_DIR, f"{pid}_versions.json")
        if not os.path.exists(vfp):
            return []
        with cls._lock:
            try:
                with open(vfp, "r", encoding="utf-8") as vf:
                    return json.load(vf)
            except Exception:
                return []

    @classmethod
    def duplicate_project(cls, project_id: str, new_name: str = None) -> dict:
        orig = cls.get_project(project_id)
        if not orig:
            return None
        dup = json.loads(json.dumps(orig))
        dup["project_id"] = f"proj_{uuid.uuid4().hex[:10]}"
        dup["project_name"] = (new_name or f"{orig.get('project_name', 'Edit')} (Copy)")[:80]
        dup["version"] = 1
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dup["created_at"] = now_str
        dup["updated_at"] = now_str
        return cls.save_project(dup, create_version_snapshot=True)

    @classmethod
    def delete_project(cls, project_id: str) -> bool:
        pid = sanitize_id(project_id)
        if not pid:
            return False
        with cls._lock:
            for suffix in (".json", "_versions.json"):
                fp = os.path.join(PROJECTS_DIR, f"{pid}{suffix}")
                if os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
        return True

    @classmethod
    def get_custom_presets(cls) -> dict:
        os.makedirs(DATA_DIR, exist_ok=True)
        if not os.path.exists(PRESETS_FILE):
            return {}
        with cls._lock:
            try:
                with open(PRESETS_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}

    @classmethod
    def save_custom_preset(cls, name: str, style_cfg: dict) -> dict:
        clean_name = re.sub(r"[^a-zA-Z0-9 _-]", "", str(name or "")).strip()[:40]
        if not clean_name:
            raise ValueError("Preset name required")
        key = clean_name.lower().replace(" ", "_")
        os.makedirs(DATA_DIR, exist_ok=True)
        with cls._lock:
            presets = {}
            if os.path.exists(PRESETS_FILE):
                try:
                    with open(PRESETS_FILE, "r", encoding="utf-8") as f:
                        presets = json.load(f)
                except Exception:
                    presets = {}
            presets[key] = {"name": clean_name, "style": style_cfg}
            tmp = f"{PRESETS_FILE}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(presets, f, indent=2)
            os.replace(tmp, PRESETS_FILE)
        return presets
