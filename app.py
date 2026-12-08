import os
import io
import json
import uuid
import time
import subprocess
import zipfile
import threading
import traceback
from flask import Flask, request, jsonify, render_template, send_from_directory, send_file, Response
from werkzeug.utils import secure_filename
from autoclip.pipeline import AutoClipPipeline
from autoclip.downloader import download_online_video
from autoclip.storage import (
    HistoryStorage,
    StudioProjectStore,
    sanitize_filename_in_dir,
    sanitize_id,
    ensure_builtin_music_tracks,
    MUSIC_DIR,
    ALLOWED_VIDEO_EXTS,
    ALLOWED_AUDIO_EXTS,
    ALLOWED_IMAGE_EXTS,
)
from autoclip.telemetry import TelemetryStore
from autoclip.subtitler import SubtitleGenerator
from autoclip.renderer import VideoRenderer
from autoclip.reframer import VideoReframer
from autoclip.gemini_client import GeminiClipperClient

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.config["UPLOAD_FOLDER"] = os.path.join(BASE_DIR, "uploads")
app.config["OUTPUT_FOLDER"] = os.path.join(BASE_DIR, "output")
app.config["DATA_FOLDER"] = os.path.join(BASE_DIR, "data")
app.config["THUMB_FOLDER"] = os.path.join(app.config["OUTPUT_FOLDER"], "thumbs")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB max

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(app.config["OUTPUT_FOLDER"], exist_ok=True)
os.makedirs(app.config["DATA_FOLDER"], exist_ok=True)
os.makedirs(app.config["THUMB_FOLDER"], exist_ok=True)
BUILTIN_MUSIC_TRACKS = ensure_builtin_music_tracks()
studio_render_controls = {}

history_storage = HistoryStorage(os.path.join(app.config["DATA_FOLDER"], "history.json"))
CONFIG_FILE = os.path.join(app.config["DATA_FOLDER"], "config.json")

def load_saved_key() -> str:
    # 1. Environment variable
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ.get("GEMINI_API_KEY").strip()
    # 2. Config file
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("api_key", "").strip()
        except Exception:
            pass
    return ""

def save_persistent_key(key: str):
    data = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass
    data["api_key"] = key.strip()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

api_key_store = {"key": load_saved_key()}
tasks = {}
download_tasks = {}

@app.route("/")
def index():
    return render_template("index.html", has_key=bool(api_key_store["key"]))

@app.route("/history")
def history_page():
    return render_template("history.html")

@app.route("/studio")
def studio_page():
    return render_template("studio.html")

@app.route("/diagnostics")
def diagnostics_page():
    return render_template("diagnostics.html")

@app.route("/api/diagnostics", methods=["GET"])
def get_diagnostics():
    return jsonify(TelemetryStore.get_summary())

@app.route("/api/diagnostics/clear", methods=["POST"])
def clear_diagnostics():
    data = request.json or {}
    target = data.get("target", "all")
    TelemetryStore.clear_logs(target=target)
    return jsonify({"status": "cleared", "target": target})

@app.route("/api/history", methods=["GET"])
def get_history():
    return jsonify(history_storage.get_all_clips())

@app.route("/api/history/<filename>", methods=["DELETE"])
def delete_history_clip(filename):
    safe_name = os.path.basename(filename)
    success = history_storage.delete_clip(safe_name, output_dir=app.config["OUTPUT_FOLDER"])
    return jsonify({"status": "deleted" if success else "failed"})

@app.route("/api/config", methods=["GET", "POST"])
def config():
    if request.method == "POST":
        data = request.json or {}
        key = data.get("api_key", "").strip()
        if key.startswith("http://") or key.startswith("https://") or "youtu" in key:
            return jsonify({"status": "error", "error": "API key cannot be a URL", "has_key": False}), 400
        api_key_store["key"] = key
        save_persistent_key(key)
        return jsonify({
            "status": "ok",
            "has_key": bool(key),
            "masked_key": f"{key[:4]}...{key[-4:]}" if len(key) > 8 else ("✓ Set" if key else "")
        })
    
    current_key = api_key_store["key"]
    if current_key.startswith("http"):
        current_key = ""
        api_key_store["key"] = ""

    return jsonify({
        "has_key": bool(current_key),
        "masked_key": f"{current_key[:4]}...{current_key[-4:]}" if len(current_key) > 8 else ("✓ Set" if current_key else "")
    })

@app.route("/api/fetch_url", methods=["POST"])
@app.route("/api/youtube", methods=["POST"])
def fetch_online_video():
    data = request.json or {}
    url = data.get("url", "").strip()
    live_duration = int(data.get("live_duration", 180))
    is_live_mode = bool(data.get("is_live_mode", False))
    if not url:
        return jsonify({"error": "No video link provided"}), 400

    task_id = f"dl_{uuid.uuid4().hex[:8]}"
    download_tasks[task_id] = {
        "status": "downloading",
        "progress": 10,
        "message": "Connecting to live broadcast..." if is_live_mode else "Resolving video format & metadata...",
        "result": None,
        "error": None
    }

    def run_downloader():
        try:
            def update_dl_progress(msg, pct):
                download_tasks[task_id]["message"] = msg
                download_tasks[task_id]["progress"] = pct

            res = download_online_video(
                url,
                app.config["UPLOAD_FOLDER"],
                live_duration=live_duration,
                progress_callback=update_dl_progress,
                is_live_mode=is_live_mode
            )
            download_tasks[task_id]["status"] = "completed"
            download_tasks[task_id]["progress"] = 100
            download_tasks[task_id]["result"] = res
        except Exception as e:
            download_tasks[task_id]["status"] = "failed"
            download_tasks[task_id]["error"] = str(e)
            TelemetryStore.record_error(
                stage="Live Stream Capture" if is_live_mode else "Video Download",
                message=str(e),
                video_name=url,
                error_type=type(e).__name__,
                details=traceback.format_exc()[-1000:],
            )

    thread = threading.Thread(target=run_downloader)
    thread.daemon = True
    thread.start()

    return jsonify({
        "status": "downloading",
        "task_id": task_id
    })

@app.route("/api/download_status/<task_id>", methods=["GET"])
def download_status(task_id):
    task = download_tasks.get(task_id)
    if not task:
        return jsonify({"error": "Download task not found"}), 404
    return jsonify(task)

@app.route("/api/live/check", methods=["POST"])
def check_live_stream():
    data = request.json or {}
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "No stream link provided"}), 400
    try:
        from autoclip.live_recorder import LiveStreamRecorder
        info = LiveStreamRecorder.inspect_url(url)
        return jsonify(info)
    except Exception as e:
        return jsonify({"error": str(e), "is_live": False}), 500

@app.route("/api/upload", methods=["POST"])
def upload_file():
    if "video" not in request.files:
        return jsonify({"error": "No video file provided"}), 400
    
    file = request.files["video"]
    if file.filename == "":
        return jsonify({"error": "Empty filename"}), 400

    filename = secure_filename(file.filename)
    unique_name = f"{uuid.uuid4().hex[:8]}_{filename}"
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
    file.save(filepath)

    return jsonify({
        "status": "uploaded",
        "video_id": unique_name,
        "filename": filename
    })

@app.route("/api/process", methods=["POST"])
def process():
    data = request.json or {}
    video_id = data.get("video_id")
    reframe_mode = data.get("reframe_mode", "smart_ai")
    aspect_ratio = data.get("aspect_ratio", "9:16")
    dub_language = data.get("dub_language", "none")
    subtitle_preset = data.get("subtitle_preset", "hormozi")
    enable_emojis = data.get("enable_emojis", True)
    length_pref = data.get("length_pref", "auto")
    clip_count = data.get("clip_count", "3")
    caption_language = data.get("caption_language", "auto")
    video_quality = data.get("video_quality", "1080p")
    show_hook_header = data.get("show_hook_header", True)
    enable_dynamic_zoom = data.get("enable_dynamic_zoom", True)
    enable_progress_bar = data.get("enable_progress_bar", True)
    enable_color_pop = data.get("enable_color_pop", True)
    enable_audio_boost = data.get("enable_audio_boost", True)
    enable_hook_sfx = data.get("enable_hook_sfx", True)
    enable_seamless_loop = data.get("enable_seamless_loop", True)

    if not video_id:
        return jsonify({"error": "Missing video_id"}), 400

    safe_video_id = sanitize_filename_in_dir(video_id, app.config["UPLOAD_FOLDER"], ALLOWED_VIDEO_EXTS)
    if not safe_video_id:
        return jsonify({"error": "Invalid video_id filename"}), 400

    video_path = os.path.join(app.config["UPLOAD_FOLDER"], safe_video_id)
    if not os.path.exists(video_path):
        return jsonify({"error": "Video file not found"}), 404

    task_id = uuid.uuid4().hex[:8]
    tasks[task_id] = {
        "status": "processing",
        "progress": 5,
        "message": "Initializing Money Clip AI pipeline...",
        "result": None,
        "error": None
    }

    def run_worker():
        try:
            def update_progress(msg, pct):
                tasks[task_id]["message"] = msg
                tasks[task_id]["progress"] = pct

            pipeline = AutoClipPipeline(
                api_key=api_key_store["key"],
                output_dir=app.config["OUTPUT_FOLDER"]
            )
            result = pipeline.process_video(
                video_path=video_path,
                reframe_mode=reframe_mode,
                aspect_ratio=aspect_ratio,
                dub_language=dub_language,
                subtitle_preset=subtitle_preset,
                enable_emojis=enable_emojis,
                length_pref=length_pref,
                clip_count=clip_count,
                caption_language=caption_language,
                video_quality=video_quality,
                show_hook_header=show_hook_header,
                enable_dynamic_zoom=enable_dynamic_zoom,
                enable_progress_bar=enable_progress_bar,
                enable_color_pop=enable_color_pop,
                enable_audio_boost=enable_audio_boost,
                enable_hook_sfx=enable_hook_sfx,
                enable_seamless_loop=enable_seamless_loop,
                progress_callback=update_progress
            )
            tasks[task_id]["status"] = "completed"
            tasks[task_id]["progress"] = 100
            tasks[task_id]["result"] = result
        except Exception as e:
            tasks[task_id]["status"] = "failed"
            tasks[task_id]["error"] = str(e)
            TelemetryStore.record_error(
                stage="Pipeline",
                message=str(e),
                video_name=video_id,
                error_type=type(e).__name__,
                details=traceback.format_exc()[-1200:],
            )

    thread = threading.Thread(target=run_worker)
    thread.daemon = True
    thread.start()

    return jsonify({"task_id": task_id, "status": "started"})

@app.route("/api/status/<task_id>")
def status(task_id):
    task = tasks.get(task_id)
    if not task:
        return jsonify({"error": "Task not found"}), 404
    return jsonify(task)

@app.route("/stream/<filename>")
def stream_video(filename):
    safe_name = sanitize_filename_in_dir(filename, app.config["OUTPUT_FOLDER"], ALLOWED_VIDEO_EXTS)
    if not safe_name:
        return jsonify({"error": "Invalid filename"}), 400
    ext = os.path.splitext(safe_name.lower())[1]
    mime = "video/webm" if ext == ".webm" else ("video/quicktime" if ext == ".mov" else "video/mp4")
    return send_from_directory(app.config["OUTPUT_FOLDER"], safe_name, mimetype=mime)

@app.route("/stream/thumbs/<filename>")
def stream_thumb(filename):
    safe_name = sanitize_filename_in_dir(filename, app.config["THUMB_FOLDER"], {".jpg", ".jpeg", ".png"})
    if not safe_name:
        return jsonify({"error": "Invalid thumbnail"}), 400
    return send_from_directory(app.config["THUMB_FOLDER"], safe_name, mimetype="image/jpeg")

@app.route("/music/<filename>")
def stream_music(filename):
    safe_name = sanitize_filename_in_dir(filename, MUSIC_DIR, ALLOWED_AUDIO_EXTS)
    if safe_name:
        return send_from_directory(MUSIC_DIR, safe_name, mimetype="audio/wav")
    safe_up = sanitize_filename_in_dir(filename, app.config["UPLOAD_FOLDER"], ALLOWED_AUDIO_EXTS)
    if safe_up:
        return send_from_directory(app.config["UPLOAD_FOLDER"], safe_up)
    return jsonify({"error": "Audio file not found"}), 404

@app.route("/upload/<filename>")
def stream_upload(filename):
    safe_name = sanitize_filename_in_dir(
        filename, app.config["UPLOAD_FOLDER"], ALLOWED_VIDEO_EXTS | ALLOWED_AUDIO_EXTS | ALLOWED_IMAGE_EXTS
    )
    if not safe_name:
        return jsonify({"error": "Invalid filename"}), 400
    return send_from_directory(app.config["UPLOAD_FOLDER"], safe_name)

@app.route("/api/studio/list", methods=["GET"])
def studio_list_clips():
    clips = history_storage.get_all_clips()
    uploads_video, uploads_audio, uploads_image = [], [], []
    if os.path.exists(app.config["UPLOAD_FOLDER"]):
        for fn in sorted(os.listdir(app.config["UPLOAD_FOLDER"])):
            if fn.startswith("snippet_") or fn.endswith(".part"):
                continue
            ext = os.path.splitext(fn.lower())[1]
            if ext in ALLOWED_VIDEO_EXTS:
                uploads_video.append(fn)
            elif ext in ALLOWED_AUDIO_EXTS:
                uploads_audio.append(fn)
            elif ext in ALLOWED_IMAGE_EXTS:
                uploads_image.append(fn)
    return jsonify({
        "clips": clips,
        "uploads": uploads_video,
        "audio_assets": uploads_audio,
        "image_assets": uploads_image,
        "projects": StudioProjectStore.list_projects(),
        "builtin_music": BUILTIN_MUSIC_TRACKS,
        "custom_presets": StudioProjectStore.get_custom_presets(),
    })

@app.route("/api/studio/upload_asset", methods=["POST"])
def studio_upload_asset():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400
    filename = secure_filename(f.filename)
    ext = os.path.splitext(filename.lower())[1]
    allowed_all = ALLOWED_VIDEO_EXTS | ALLOWED_AUDIO_EXTS | ALLOWED_IMAGE_EXTS
    if ext not in allowed_all:
        return jsonify({"error": f"Unsupported file type: {ext}"}), 400
    unique_name = f"st_{uuid.uuid4().hex[:8]}_{filename}"
    fp = os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
    f.save(fp)
    kind = "video" if ext in ALLOWED_VIDEO_EXTS else ("audio" if ext in ALLOWED_AUDIO_EXTS else "image")
    info = VideoReframer.get_video_info(fp) if kind == "video" else {}
    return jsonify({
        "status": "uploaded",
        "filename": unique_name,
        "kind": kind,
        "url": f"/upload/{unique_name}",
        "duration": info.get("duration", 0.0),
    })

@app.route("/api/studio/thumbnails/<source_type>/<filename>", methods=["GET"])
def studio_get_thumbnails(source_type, filename):
    base_dir = app.config["UPLOAD_FOLDER"] if source_type == "upload" else app.config["OUTPUT_FOLDER"]
    safe_name = sanitize_filename_in_dir(filename, base_dir, ALLOWED_VIDEO_EXTS)
    if not safe_name:
        return jsonify({"error": "Invalid video filename", "thumbnails": []}), 400
    fp = os.path.join(base_dir, safe_name)
    if not os.path.exists(fp):
        return jsonify({"error": "Video file not found", "thumbnails": []}), 404
    info = VideoReframer.get_video_info(fp)
    thumbs = VideoRenderer.extract_timeline_thumbnails(
        fp, info.get("duration", 20.0), app.config["THUMB_FOLDER"], count=10
    )
    return jsonify({"thumbnails": thumbs, "duration": info.get("duration", 20.0)})

@app.route("/api/studio/project/open", methods=["POST"])
def studio_open_project():
    data = request.json or {}
    project_id = sanitize_id(data.get("project_id", ""))
    raw_clip = str(data.get("clip_file") or "")
    raw_upload = str(data.get("upload_file") or "")
    clip_file = sanitize_filename_in_dir(raw_clip, app.config["OUTPUT_FOLDER"], ALLOWED_VIDEO_EXTS)
    upload_file = sanitize_filename_in_dir(raw_upload, app.config["UPLOAD_FOLDER"], ALLOWED_VIDEO_EXTS)
    if (raw_clip and not clip_file) or (raw_upload and not upload_file):
        return jsonify({"error": "Invalid filename or unsupported file type"}), 400

    if project_id:
        proj = StudioProjectStore.get_project(project_id)
        if not proj:
            return jsonify({"error": "Project not found"}), 404
    elif clip_file:
        # Check if a saved project already links to this clip unless force_new=True
        existing_id = None
        if not data.get("force_new"):
            for p_meta in StudioProjectStore.list_projects():
                if p_meta.get("linked_clip_file") == clip_file:
                    existing_id = p_meta.get("project_id")
                    break
        if existing_id:
            proj = StudioProjectStore.get_project(existing_id)
        else:
            clip = history_storage.get_clip_by_file(clip_file)
            if not clip:
                return jsonify({"error": "Clip not found"}), 404
            src_name = sanitize_filename_in_dir(clip.get("source_video", ""), app.config["UPLOAD_FOLDER"], ALLOWED_VIDEO_EXTS)
            has_src = bool(src_name and os.path.exists(os.path.join(app.config["UPLOAD_FOLDER"], src_name)))
            if has_src:
                src_fp = os.path.join(app.config["UPLOAD_FOLDER"], src_name)
                src_dur = clip.get("original_duration") or VideoReframer.get_video_info(src_fp).get("duration", 60.0)
                s_t = float(clip.get("start_time", 0.0))
                e_t = float(clip.get("end_time", min(src_dur, s_t + 25.0)))
                src_type = "upload"
                active_fn = src_name
            else:
                clip_fp = os.path.join(app.config["OUTPUT_FOLDER"], clip_file)
                src_dur = float(clip.get("duration") or VideoReframer.get_video_info(clip_fp).get("duration", 20.0))
                s_t, e_t = 0.0, src_dur
                src_type = "clip"
                active_fn = clip_file

            words = clip.get("words") or []
            if not words:
                ass_fp = os.path.join(app.config["OUTPUT_FOLDER"], f"{os.path.splitext(clip_file)[0]}.ass")
                words = SubtitleGenerator.parse_ass_words(ass_fp)

            proj = StudioProjectStore.default_project(
                project_name=clip.get("title") or clip_file,
                source_filename=active_fn,
                source_type=src_type,
                source_duration=src_dur,
                start_time=s_t,
                end_time=e_t,
                words=words,
                hook_headline=clip.get("hook_headline", ""),
                settings=clip.get("settings", {}),
                linked_clip_file=clip_file,
            )
            proj = StudioProjectStore.save_project(proj, create_version_snapshot=True)
    elif upload_file:
        up_fp = os.path.join(app.config["UPLOAD_FOLDER"], upload_file)
        if not os.path.exists(up_fp):
            return jsonify({"error": "Uploaded video not found"}), 404
        src_dur = VideoReframer.get_video_info(up_fp).get("duration", 30.0)
        proj = StudioProjectStore.default_project(
            project_name=os.path.splitext(upload_file)[0][:40],
            source_filename=upload_file,
            source_type="upload",
            source_duration=src_dur,
            start_time=0.0,
            end_time=min(src_dur, 45.0),
        )
        proj = StudioProjectStore.save_project(proj, create_version_snapshot=True)
    else:
        return jsonify({"error": "Provide project_id, clip_file, or upload_file"}), 400

    src_m = proj.get("source_media", {})
    media_url = f"/upload/{src_m['filename']}" if src_m.get("type") == "upload" else f"/stream/{src_m['filename']}"
    return jsonify({"project": proj, "media_url": media_url})

@app.route("/api/studio/project/save", methods=["POST"])
def studio_save_project():
    data = request.json or {}
    raw_proj = data.get("project")
    create_snap = bool(data.get("create_version", False))
    try:
        clean = StudioProjectStore.validate_and_sanitize_project(
            raw_proj, app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]
        )
        saved = StudioProjectStore.save_project(clean, create_version_snapshot=create_snap)
        return jsonify({"status": "saved", "project": saved})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/studio/project/<project_id>/versions", methods=["GET"])
def studio_project_versions(project_id):
    versions = StudioProjectStore.get_versions(project_id)
    summary = [
        {"version": v.get("version"), "updated_at": v.get("updated_at"), "project_name": v.get("project_name")}
        for v in versions
    ]
    return jsonify({"versions": summary})

@app.route("/api/studio/project/<project_id>/restore", methods=["POST"])
def studio_restore_version(project_id):
    data = request.json or {}
    target_ver = int(data.get("version", 0))
    versions = StudioProjectStore.get_versions(project_id)
    for v in versions:
        if int(v.get("version", -1)) == target_ver:
            restored = StudioProjectStore.save_project(v, create_version_snapshot=False)
            src_m = restored.get("source_media", {})
            media_url = f"/upload/{src_m['filename']}" if src_m.get("type") == "upload" else f"/stream/{src_m['filename']}"
            return jsonify({"status": "restored", "project": restored, "media_url": media_url})
    return jsonify({"error": "Version not found"}), 404

@app.route("/api/studio/project/<project_id>/duplicate", methods=["POST"])
def studio_duplicate_project(project_id):
    data = request.json or {}
    dup = StudioProjectStore.duplicate_project(project_id, new_name=data.get("name"))
    if not dup:
        return jsonify({"error": "Project not found"}), 404
    return jsonify({"status": "duplicated", "project": dup})

@app.route("/api/studio/project/<project_id>", methods=["DELETE"])
def studio_delete_project(project_id):
    ok = StudioProjectStore.delete_project(project_id)
    return jsonify({"status": "deleted" if ok else "failed"})

@app.route("/api/studio/presets", methods=["GET", "POST"])
def studio_presets():
    if request.method == "GET":
        return jsonify({"custom_presets": StudioProjectStore.get_custom_presets()})
    data = request.json or {}
    try:
        updated = StudioProjectStore.save_custom_preset(data.get("name", ""), data.get("style", {}))
        return jsonify({"status": "saved", "custom_presets": updated})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/studio/render_project", methods=["POST"])
def studio_render_project():
    data = request.json or {}
    mode = "export" if data.get("mode") == "export" else "preview"
    raw_proj = data.get("project")
    try:
        clean_proj = StudioProjectStore.validate_and_sanitize_project(
            raw_proj, app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]
        )
        StudioProjectStore.save_project(clean_proj, create_version_snapshot=(mode == "export"))
    except Exception as e:
        return jsonify({"error": f"Invalid project data: {e}"}), 400

    task_id = f"str_{uuid.uuid4().hex[:8]}"
    cancel_ev = threading.Event()
    proc_holder = {}
    studio_render_controls[task_id] = {"cancel": cancel_ev, "proc_holder": proc_holder}

    tasks[task_id] = {
        "status": "processing",
        "progress": 5,
        "eta_seconds": None,
        "message": "Starting Money Clip Studio engine...",
        "result": None,
        "error": None,
    }

    def run_nle_worker():
        try:
            pid = clean_proj["project_id"]
            exp_cfg = clean_proj.get("export_settings", {})
            fmt = "mp4" if mode == "preview" else str(exp_cfg.get("format", "mp4")).lower()
            if fmt not in ("mp4", "mov", "webm"):
                fmt = "mp4"

            if mode == "preview":
                out_name = f"studio_preview_{pid}.{fmt}"
            else:
                slug = "".join(c if c.isalnum() or c in "_-" else "_" for c in clean_proj.get("project_name", "clip"))[:24].strip("_") or "edit"
                out_name = f"studio_{slug}_{pid[-6:]}.{fmt}"

            out_path = os.path.join(app.config["OUTPUT_FOLDER"], out_name)

            def on_prog(msg, pct, eta_s):
                tasks[task_id]["message"] = msg
                tasks[task_id]["progress"] = pct
                if eta_s is not None:
                    tasks[task_id]["eta_seconds"] = round(max(0.0, eta_s), 1)

            VideoRenderer.render_studio_project(
                project=clean_proj,
                uploads_dir=app.config["UPLOAD_FOLDER"],
                output_dir=app.config["OUTPUT_FOLDER"],
                music_dir=MUSIC_DIR,
                output_path=out_path,
                mode=mode,
                progress_callback=on_prog,
                cancel_event=cancel_ev,
                proc_holder=proc_holder,
            )

            vcs = clean_proj["tracks"]["video_clips"]
            total_dur = round(sum(float(c["end"]) - float(c["start"]) for c in vcs), 2)
            ar_p = clean_proj["aspect_ratio"]["preset"]
            qual = "720p" if mode == "preview" else exp_cfg.get("resolution", "1080p")
            cache_bust = int(time.time())

            if mode == "export":
                history_storage.upsert_clip({
                    "id": 1,
                    "title": clean_proj["project_name"],
                    "hook_headline": clean_proj["subtitle_style"].get("hook_headline", ""),
                    "start_time": vcs[0]["start"] if vcs else 0.0,
                    "end_time": vcs[-1]["end"] if vcs else total_dur,
                    "duration": total_dur,
                    "quality": qual,
                    "aspect_ratio": ar_p,
                    "virality_score": 95,
                    "hook_score": 95,
                    "flow_score": 95,
                    "engagement_score": 95,
                    "video_file": out_name,
                    "download_url": f"/download/{out_name}",
                    "preview_url": f"/stream/{out_name}",
                    "source_video": clean_proj["source_media"].get("filename", ""),
                    "project_id": pid,
                    "words": clean_proj.get("subtitles", []),
                })

            tasks[task_id]["status"] = "completed"
            tasks[task_id]["progress"] = 100
            tasks[task_id]["eta_seconds"] = 0
            tasks[task_id]["result"] = {
                "mode": mode,
                "project_id": pid,
                "video_file": out_name,
                "preview_url": f"/stream/{out_name}?t={cache_bust}",
                "download_url": f"/download/{out_name}",
                "duration": total_dur,
                "quality": qual,
                "aspect_ratio": ar_p,
                "format": fmt,
            }
        except Exception as e:
            tasks[task_id]["status"] = "cancelled" if cancel_ev.is_set() else "failed"
            tasks[task_id]["error"] = str(e)
            if not cancel_ev.is_set():
                TelemetryStore.record_error(
                    stage="Studio Export",
                    message=str(e),
                    video_name=clean_proj.get("project_name", "Studio Project"),
                    error_type=type(e).__name__,
                    details=traceback.format_exc()[-1000:],
                )
        finally:
            studio_render_controls.pop(task_id, None)

    thread = threading.Thread(target=run_nle_worker)
    thread.daemon = True
    thread.start()
    return jsonify({"task_id": task_id, "status": "started"})

@app.route("/api/studio/cancel/<task_id>", methods=["POST"])
def studio_cancel_render(task_id):
    ctrl = studio_render_controls.get(task_id)
    if not ctrl:
        return jsonify({"status": "not_running"})
    ctrl["cancel"].set()
    proc = ctrl.get("proc_holder", {}).get("proc")
    if proc:
        try:
            proc.kill()
        except Exception:
            pass
    return jsonify({"status": "cancelling"})

@app.route("/api/studio/clip/<filename>", methods=["GET"])
def studio_get_clip(filename):
    safe_name = os.path.basename(filename)
    clip = history_storage.get_clip_by_file(safe_name)
    if not clip:
        return jsonify({"error": "Clip not found in library"}), 404

    clip_data = dict(clip)
    source_name = clip_data.get("source_video", "")
    has_source = bool(source_name and os.path.exists(os.path.join(app.config["UPLOAD_FOLDER"], os.path.basename(source_name))))
    clip_data["has_source"] = has_source
    clip_data["source_url"] = f"/upload/{os.path.basename(source_name)}" if has_source else ""

    # Determine original source duration if available
    if has_source and not clip_data.get("original_duration"):
        info = VideoReframer.get_video_info(os.path.join(app.config["UPLOAD_FOLDER"], os.path.basename(source_name)))
        clip_data["original_duration"] = info.get("duration", max(30.0, float(clip_data.get("end_time", 30.0))))

    # Backfill words from existing .ass file if older clip didn't save words JSON
    if not clip_data.get("words"):
        base, _ = os.path.splitext(safe_name)
        ass_path = os.path.join(app.config["OUTPUT_FOLDER"], f"{base}.ass")
        clip_data["words"] = SubtitleGenerator.parse_ass_words(ass_path)

    clip_data.setdefault("settings", {
        "reframe_mode": "blurred_background",
        "aspect_ratio": clip_data.get("aspect_ratio", "9:16"),
        "subtitle_preset": "hormozi",
        "enable_emojis": True,
        "video_quality": clip_data.get("quality", "1080p"),
        "show_hook_header": True,
        "enable_dynamic_zoom": True,
        "enable_progress_bar": True,
        "enable_color_pop": True,
        "enable_audio_boost": True,
        "enable_hook_sfx": True,
        "enable_seamless_loop": True,
    })
    return jsonify(clip_data)

@app.route("/api/studio/retranscribe", methods=["POST"])
def studio_retranscribe():
    data = request.json or {}
    source_video = sanitize_filename_in_dir(data.get("source_video", ""), app.config["UPLOAD_FOLDER"], ALLOWED_VIDEO_EXTS)
    clip_file = sanitize_filename_in_dir(data.get("video_file", ""), app.config["OUTPUT_FOLDER"], ALLOWED_VIDEO_EXTS)
    start_time = float(data.get("start_time", 0.0))
    end_time = float(data.get("end_time", start_time + 20.0))
    if end_time <= start_time or start_time < 0:
        return jsonify({"error": "Invalid transcription time range"}), 400
    caption_language = data.get("caption_language", "auto")

    src_path = os.path.join(app.config["UPLOAD_FOLDER"], source_video) if source_video else ""
    if not (src_path and os.path.exists(src_path)):
        src_path = os.path.join(app.config["OUTPUT_FOLDER"], clip_file) if clip_file else ""
        start_time = 0.0
        end_time = max(1.0, end_time - float(data.get("orig_start", 0.0)))

    if not src_path or not os.path.exists(src_path):
        return jsonify({"error": "Source video not found on disk"}), 404

    duration = max(1.0, end_time - start_time)
    try:
        client = GeminiClipperClient(api_key=api_key_store["key"], video_context=f"studio:{os.path.basename(src_path)}")
        words = client.transcribe_clip_audio(
            audio_path=src_path,
            start_time=start_time,
            duration=duration,
            caption_language=caption_language,
        )
        return jsonify({"status": "ok", "words": words})
    except Exception as e:
        TelemetryStore.record_error(
            stage="Studio Re-Transcribe",
            message=str(e),
            video_name=os.path.basename(src_path),
            error_type=type(e).__name__,
        )
        return jsonify({"error": str(e)}), 500

@app.route("/api/studio/render", methods=["POST"])
def studio_render():
    data = request.json or {}
    mode = data.get("mode", "preview")  # "preview" or "export"
    video_file = os.path.basename(data.get("video_file", ""))
    source_video = os.path.basename(data.get("source_video", ""))
    start_time = max(0.0, float(data.get("start_time", 0.0)))
    end_time = max(start_time + 1.0, float(data.get("end_time", start_time + 15.0)))
    words = data.get("words", [])
    title = data.get("title", "Edited Clip")
    hook_headline = data.get("hook_headline", "")
    settings = data.get("settings", {})

    src_path = os.path.join(app.config["UPLOAD_FOLDER"], source_video) if source_video else ""
    use_source = bool(src_path and os.path.exists(src_path))

    if not use_source:
        clip_path = os.path.join(app.config["OUTPUT_FOLDER"], video_file)
        if not video_file or not os.path.exists(clip_path):
            return jsonify({"error": "Neither source video nor clip file exists on disk"}), 404
        src_path = clip_path

    task_id = f"st_{uuid.uuid4().hex[:8]}"
    tasks[task_id] = {
        "status": "processing",
        "progress": 10,
        "message": "Preparing Money Clip Studio render...",
        "result": None,
        "error": None
    }

    def run_studio_worker():
        seg_path = ""
        try:
            clip_dur = round(end_time - start_time, 2)
            base_name = os.path.splitext(video_file)[0] if video_file else f"studio_{uuid.uuid4().hex[:6]}"
            if mode == "preview":
                out_name = f"studio_preview_{base_name[:28]}.mp4"
                render_quality = "720p"
            else:
                # Overwrite edited version or create clean exported filename
                clean_base = base_name[:-7] if base_name.endswith("_edited") else base_name
                out_name = f"{clean_base}_edited.mp4"
                render_quality = settings.get("video_quality", "1080p")

            out_path = os.path.join(app.config["OUTPUT_FOLDER"], out_name)
            ass_path = os.path.join(app.config["OUTPUT_FOLDER"], f"{os.path.splitext(out_name)[0]}.ass")
            seg_path = os.path.join(app.config["OUTPUT_FOLDER"], f"{os.path.splitext(out_name)[0]}_seg.mp4")

            tasks[task_id]["progress"] = 25
            tasks[task_id]["message"] = f"Trimming clip ({start_time:.2f}s -> {end_time:.2f}s)..."

            cut_cmd = [
                "ffmpeg", "-y",
                "-accurate_seek",
                "-ss", f"{start_time:.3f}",
                "-t", f"{clip_dur:.3f}",
                "-i", src_path,
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac",
                "-avoid_negative_ts", "make_zero",
                seg_path,
            ]
            cut_res = subprocess.run(cut_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if cut_res.returncode != 0 or not os.path.exists(seg_path):
                render_src = src_path
                r_start = start_time
                r_end = end_time
            else:
                render_src = seg_path
                r_start = 0.0
                r_end = clip_dur

            tasks[task_id]["progress"] = 50
            tasks[task_id]["message"] = "Building edited subtitles & AI emojis..."

            aspect_ratio = settings.get("aspect_ratio", "9:16")
            subtitle_preset = settings.get("subtitle_preset", "hormozi")
            enable_emojis = bool(settings.get("enable_emojis", True))
            show_hook_header = bool(settings.get("show_hook_header", True))

            ass_file, emoji_events = SubtitleGenerator.generate_ass(
                words=words,
                clip_start=0.0,
                clip_end=clip_dur,
                output_ass_path=ass_path,
                preset_name=subtitle_preset,
                aspect_ratio=aspect_ratio,
                enable_emojis=enable_emojis,
                words_per_group=2,
                video_quality=render_quality,
                hook_headline=hook_headline,
                show_hook_header=show_hook_header,
            )

            tasks[task_id]["progress"] = 70
            tasks[task_id]["message"] = f"Rendering {mode} ({render_quality}, {aspect_ratio})..."

            # If trimming an already-rendered clip without source video, avoid double-burning progress/hook
            reframe_mode = settings.get("reframe_mode", "smart_ai") if use_source else "center_crop"

            VideoRenderer.render_clip(
                video_path=render_src,
                start_time=r_start,
                end_time=r_end,
                output_path=out_path,
                reframe_mode=reframe_mode,
                aspect_ratio=aspect_ratio,
                ass_path=ass_file,
                video_quality=render_quality,
                enable_dynamic_zoom=bool(settings.get("enable_dynamic_zoom", True)) if use_source else False,
                enable_progress_bar=bool(settings.get("enable_progress_bar", True)),
                enable_color_pop=bool(settings.get("enable_color_pop", True)) if use_source else False,
                enable_audio_boost=bool(settings.get("enable_audio_boost", True)),
                subtitle_preset=subtitle_preset,
                enable_hook_sfx=bool(settings.get("enable_hook_sfx", True)) if use_source else False,
                enable_seamless_loop=bool(settings.get("enable_seamless_loop", True)),
                emoji_events=emoji_events,
            )

            if seg_path and os.path.exists(seg_path):
                try:
                    os.remove(seg_path)
                except Exception:
                    pass

            cache_bust = int(time.time())
            result_payload = {
                "mode": mode,
                "video_file": out_name,
                "preview_url": f"/stream/{out_name}?t={cache_bust}",
                "download_url": f"/download/{out_name}",
                "duration": clip_dur,
                "start_time": start_time,
                "end_time": end_time,
                "quality": render_quality,
                "aspect_ratio": aspect_ratio,
            }

            if mode == "export":
                orig_clip = history_storage.get_clip_by_file(video_file) or {}
                export_entry = dict(orig_clip)
                export_entry.update({
                    "id": orig_clip.get("id", 1),
                    "title": title,
                    "hook_headline": hook_headline,
                    "start_time": start_time,
                    "end_time": end_time,
                    "duration": clip_dur,
                    "quality": render_quality,
                    "aspect_ratio": aspect_ratio,
                    "video_file": out_name,
                    "download_url": f"/download/{out_name}",
                    "preview_url": f"/stream/{out_name}",
                    "source_video": source_video,
                    "words": words,
                    "settings": settings,
                })
                history_storage.upsert_clip(export_entry)

            tasks[task_id]["status"] = "completed"
            tasks[task_id]["progress"] = 100
            tasks[task_id]["message"] = "Studio render complete!"
            tasks[task_id]["result"] = result_payload
        except Exception as e:
            if seg_path and os.path.exists(seg_path):
                try:
                    os.remove(seg_path)
                except Exception:
                    pass
            tasks[task_id]["status"] = "failed"
            tasks[task_id]["error"] = str(e)
            TelemetryStore.record_error(
                stage="Studio Render",
                message=str(e),
                video_name=video_file or source_video,
                error_type=type(e).__name__,
                details=traceback.format_exc()[-1000:],
            )

    thread = threading.Thread(target=run_studio_worker)
    thread.daemon = True
    thread.start()

    return jsonify({"task_id": task_id, "status": "started"})

@app.route("/download/<filename>")
def download_clip(filename):
    safe_name = sanitize_filename_in_dir(filename, app.config["OUTPUT_FOLDER"], ALLOWED_VIDEO_EXTS)
    if not safe_name:
        return jsonify({"error": "Invalid filename"}), 400
    return send_from_directory(app.config["OUTPUT_FOLDER"], safe_name, as_attachment=True)

@app.route("/health")
def health_check():
    return jsonify({
        "status": "healthy",
        "service": "Money Clip",
        "version": "2.0.0",
        "has_api_key": bool(api_key_store.get("key")),
        "uptime": time.time()
    })

@app.route("/api/cookies", methods=["GET", "POST", "DELETE"])
def manage_cookies():
    cookie_path = os.path.join(app.config["DATA_FOLDER"], "cookies.txt")
    if request.method == "GET":
        exists = os.path.exists(cookie_path) and os.path.getsize(cookie_path) > 10
        size_kb = round(os.path.getsize(cookie_path) / 1024, 1) if exists else 0
        return jsonify({
            "has_cookies": exists,
            "filename": "cookies.txt" if exists else None,
            "size_kb": size_kb
        })
    elif request.method == "POST":
        if "cookies" not in request.files:
            return jsonify({"error": "No cookies file provided"}), 400
        f = request.files["cookies"]
        if not f.filename:
            return jsonify({"error": "Empty file"}), 400
        f.save(cookie_path)
        return jsonify({
            "status": "saved",
            "has_cookies": True,
            "size_kb": round(os.path.getsize(cookie_path) / 1024, 1)
        })
    elif request.method == "DELETE":
        if os.path.exists(cookie_path):
            try:
                os.remove(cookie_path)
            except Exception:
                pass
        return jsonify({"status": "deleted", "has_cookies": False})

@app.route("/api/clean_cache", methods=["POST"])
def clean_cache():
    freed_bytes = 0
    now = time.time()
    # Clean files older than 48 hours or temp snippet audio in uploads/
    cleaned_count = 0
    for folder in [app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"], app.config["THUMB_FOLDER"]]:
        if not os.path.exists(folder):
            continue
        for fn in os.listdir(folder):
            fp = os.path.join(folder, fn)
            if os.path.isdir(fp):
                continue
            # Remove temp snippets/previews or files older than 48 hours
            is_temp = fn.startswith(("snippet_", "test_", "studio_preview_", "st_seg_", "st_gfx_", "st_sub_", "st_track_")) or fn.endswith(".wav")
            is_old = (now - os.path.getmtime(fp)) > (48 * 3600)
            if is_temp or (is_old and not fn.endswith(".json")):
                try:
                    freed_bytes += os.path.getsize(fp)
                    os.remove(fp)
                    cleaned_count += 1
                except Exception:
                    pass
    return jsonify({
        "status": "cleaned",
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "files_removed": cleaned_count
    })

@app.route("/api/download_all/<task_id>")
def download_all_zip(task_id):
    task = tasks.get(task_id)
    if not task or not task.get("result"):
        return jsonify({"error": "Task not found or not completed"}), 404

    clips = task["result"].get("clips", [])
    if not clips:
        return jsonify({"error": "No clips found for this task"}), 404

    memory_zip = io.BytesIO()
    with zipfile.ZipFile(memory_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        # 1. Add each MP4 clip
        for c in clips:
            vf = c.get("video_file")
            if vf:
                vpath = os.path.join(app.config["OUTPUT_FOLDER"], vf)
                if os.path.exists(vpath):
                    zf.write(vpath, arcname=vf)

        # 2. Add complete Social Captions & Hook Strategy doc
        captions_txt = [
            "=" * 60,
            " MONEY CLIP — AI VIRAL HOOKS & SOCIAL POST CAPTIONS",
            "=" * 60,
            ""
        ]
        for c in clips:
            c_id = c.get("id", 1)
            title = c.get("title", f"Clip {c_id}")
            v_score = c.get("virality_score", 95)
            h_score = c.get("hook_score", 95)
            hook_banner = c.get("hook_headline", "")
            hook_text = c.get("hook", "")
            tip = c.get("viral_action_tip", "")
            copy_dict = c.get("social_copy", {})

            captions_txt.extend([
                f"--- [CLIP #{c_id}] {title} ---",
                f"Virality Score: {v_score}/100 | Hook Score: {h_score}/100",
                f"Hook Headline: {hook_banner}",
                f"First 3s Spoken Hook: \"{hook_text}\"",
                f"Viral Action Tip: {tip}",
                "",
                "📱 YOUTUBE SHORTS POST COPY:",
                copy_dict.get("youtube", ""),
                "",
                "⚡ TIKTOK POST COPY:",
                copy_dict.get("tiktok", ""),
                "",
                "📸 INSTAGRAM REELS POST COPY:",
                copy_dict.get("instagram", ""),
                "",
                "=" * 60,
                ""
            ])

        zf.writestr("social_captions.txt", "\n".join(captions_txt))

    memory_zip.seek(0)
    return send_file(
        memory_zip,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"MoneyClip_{task_id}.zip"
    )

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
