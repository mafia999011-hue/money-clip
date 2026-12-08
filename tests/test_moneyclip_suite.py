import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
import uuid
from PIL import Image

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

import app as flask_app  # noqa: E402
from autoclip.reframer import VideoReframer  # noqa: E402
from autoclip.renderer import VideoRenderer  # noqa: E402
from autoclip.storage import MUSIC_DIR, PROJECTS_DIR, StudioProjectStore, sanitize_filename_in_dir  # noqa: E402
from autoclip.subtitler import SubtitleGenerator  # noqa: E402


def probe_media(path: str) -> dict:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", path,
    ]
    out = subprocess.check_output(cmd).decode("utf-8")
    return json.loads(out)


def measure_max_volume_db(path: str) -> float:
    cmd = ["ffmpeg", "-i", path, "-af", "volumedetect", "-f", "null", "-"]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    txt = res.stderr.decode("utf-8", errors="ignore")
    for line in txt.splitlines():
        if "max_volume:" in line:
            val_str = line.split("max_volume:")[-1].strip().split()[0]
            return float(val_str)
    return -91.0


def count_studio_temp_files(output_dir: str) -> list:
    prefixes = ("st_seg_", "st_concat_", "st_list_", "st_sub_", "st_track_", "st_gfx_")
    if not os.path.isdir(output_dir):
        return []
    return [fn for fn in os.listdir(output_dir) if fn.startswith(prefixes)]


class MoneyClipAndStudioTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = flask_app.app.test_client()
        cls.uploads_dir = flask_app.app.config["UPLOAD_FOLDER"]
        cls.output_dir = flask_app.app.config["OUTPUT_FOLDER"]
        cls.thumb_dir = flask_app.app.config["THUMB_FOLDER"]
        os.makedirs(cls.uploads_dir, exist_ok=True)
        os.makedirs(cls.output_dir, exist_ok=True)
        cls.created_files = []
        cls.created_projects = []

        # 1. Short horizontal 16:9 test video (~2.4s, 640x360, with 440Hz tone)
        cls.vid_short = f"_ut_short_{uuid.uuid4().hex[:6]}.mp4"
        cls.vid_short_path = os.path.join(cls.uploads_dir, cls.vid_short)
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2.4:size=640x360:rate=25",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2.4",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-shortest", cls.vid_short_path,
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cls.created_files.append(cls.vid_short_path)

        # 2. Longer vertical test video (~5.5s, 360x640, with 550Hz tone + moving box for reframer)
        cls.vid_long = f"_ut_long_{uuid.uuid4().hex[:6]}.mp4"
        cls.vid_long_path = os.path.join(cls.uploads_dir, cls.vid_long)
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=360x640:d=5.5:r=25,drawbox=x='mod(t*40,200)':y=200:w=80:h=80:color=yellow:t=fill",
            "-f", "lavfi", "-i", "sine=frequency=550:duration=5.5",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-shortest", cls.vid_long_path,
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cls.created_files.append(cls.vid_long_path)

        # 3. Synthetic replacement WAV audio + PNG logo asset
        cls.repl_wav = f"_ut_audio_{uuid.uuid4().hex[:6]}.wav"
        cls.repl_wav_path = os.path.join(cls.uploads_dir, cls.repl_wav)
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=880:duration=3.0",
            cls.repl_wav_path,
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        cls.created_files.append(cls.repl_wav_path)

        cls.logo_png = f"_ut_logo_{uuid.uuid4().hex[:6]}.png"
        cls.logo_png_path = os.path.join(cls.uploads_dir, cls.logo_png)
        img = Image.new("RGBA", (64, 64), (255, 80, 0, 220))
        img.save(cls.logo_png_path, "PNG")
        cls.created_files.append(cls.logo_png_path)

    @classmethod
    def tearDownClass(cls):
        for pid in cls.created_projects:
            try:
                StudioProjectStore.delete_project(pid)
            except Exception:
                pass
        for fp in cls.created_files:
            if os.path.exists(fp):
                try:
                    os.remove(fp)
                except Exception:
                    pass
        if os.path.isdir(cls.thumb_dir):
            for fn in os.listdir(cls.thumb_dir):
                if fn.startswith("_ut_"):
                    try:
                        os.remove(os.path.join(cls.thumb_dir, fn))
                    except Exception:
                        pass
        # Clean test custom preset if left behind
        try:
            presets = StudioProjectStore.get_custom_presets()
            if "_ut_preset" in presets:
                from autoclip.storage import PRESETS_FILE
                presets.pop("_ut_preset", None)
                with open(PRESETS_FILE, "w", encoding="utf-8") as f:
                    json.dump(presets, f, indent=2)
        except Exception:
            pass

    def _base_project(self, filename, duration):
        return StudioProjectStore.default_project(
            project_name="UT Studio Proj",
            source_filename=filename,
            source_type="upload",
            source_duration=duration,
            start_time=0.0,
            end_time=duration,
            words=[
                {"word": "Money", "start": 0.1, "end": 0.7, "emoji": "💰"},
                {"word": "Clip", "start": 0.8, "end": 1.4, "emoji": "🔥"},
            ],
        )

    def test_01_original_money_clip_pages_and_regression(self):
        for route in ("/", "/history", "/diagnostics", "/studio", "/health"):
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} failed")

        for api in ("/api/history", "/api/diagnostics", "/api/config", "/api/studio/list"):
            resp = self.client.get(api)
            self.assertEqual(resp.status_code, 200, f"API {api} failed")

        # Original SubtitleGenerator.generate_ass + emoji mapping
        ass_out = os.path.join(self.output_dir, f"_ut_orig_{uuid.uuid4().hex[:6]}.ass")
        self.created_files.append(ass_out)
        path_res, emoji_evs = SubtitleGenerator.generate_ass(
            words=[{"word": "Money", "start": 0.1, "end": 0.9}, {"word": "fire", "start": 1.0, "end": 1.8}],
            clip_start=0.0,
            clip_end=2.0,
            output_ass_path=ass_out,
            preset_name="hormozi",
            aspect_ratio="9:16",
            enable_emojis=True,
            video_quality="480p",
            hook_headline="BIG WIN",
            show_hook_header=True,
        )
        self.assertTrue(os.path.exists(path_res))
        with open(path_res, "r", encoding="utf-8") as f:
            ass_txt = f.read()
        self.assertIn("BIG WIN", ass_txt)
        self.assertIn("MONEY", ass_txt.upper())
        self.assertGreaterEqual(len(emoji_evs), 1)

        # Original Smart AI Reframer + render_clip regression
        clip_out = os.path.join(self.output_dir, f"_ut_orig_clip_{uuid.uuid4().hex[:6]}.mp4")
        self.created_files.append(clip_out)
        VideoRenderer.render_clip(
            video_path=self.vid_short_path,
            start_time=0.0,
            end_time=2.0,
            output_path=clip_out,
            reframe_mode="smart_ai",
            aspect_ratio="9:16",
            ass_path=path_res,
            video_quality="480p",
            enable_dynamic_zoom=True,
            enable_progress_bar=True,
            enable_color_pop=True,
            enable_audio_boost=True,
            subtitle_preset="hormozi",
            enable_hook_sfx=True,
            emoji_events=emoji_evs,
        )
        self.assertTrue(os.path.exists(clip_out))
        info = probe_media(clip_out)
        v_streams = [s for s in info["streams"] if s["codec_type"] == "video"]
        self.assertEqual((v_streams[0]["width"], v_streams[0]["height"]), (480, 854))
        self.assertFalse(os.path.exists(os.path.splitext(clip_out)[0] + "_track.txt"))

    def test_02_video_loading_and_thumbnails(self):
        resp = self.client.post("/api/studio/project/open", json={"upload_file": self.vid_short})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        pid = data["project"]["project_id"]
        self.created_projects.append(pid)
        self.assertEqual(data["media_url"], f"/upload/{self.vid_short}")

        th = self.client.get(f"/api/studio/thumbnails/upload/{self.vid_short}")
        self.assertEqual(th.status_code, 200)
        th_json = th.get_json()
        self.assertGreaterEqual(len(th_json["thumbnails"]), 2)

        stream_resp = self.client.get(f"/upload/{self.vid_short}")
        self.assertEqual(stream_resp.status_code, 200)
        stream_resp.close()

    def test_03_invalid_file_and_path_traversal_handling(self):
        self.assertEqual(sanitize_filename_in_dir("../app.py", self.uploads_dir), "")
        self.assertEqual(sanitize_filename_in_dir("sub/test.mp4", self.uploads_dir), "")
        self.assertEqual(sanitize_filename_in_dir("bad.exe", self.uploads_dir, {".mp4"}), "")

        # Bad upload_file / clip_file on open
        r1 = self.client.post("/api/studio/project/open", json={"upload_file": "../app.py"})
        self.assertEqual(r1.status_code, 400)
        r2 = self.client.post("/api/studio/project/open", json={"upload_file": "nonexistent_999.mp4"})
        self.assertEqual(r2.status_code, 404)
        r3 = self.client.post("/api/studio/project/open", json={})
        self.assertEqual(r3.status_code, 400)

        # Bad thumbnails & retranscribe & process inputs
        self.assertIn(self.client.get("/api/studio/thumbnails/upload/..%2Fapp.py").status_code, (400, 404))
        self.assertEqual(self.client.get("/api/studio/thumbnails/upload/bad.exe").status_code, 400)
        self.assertEqual(self.client.get("/stream/..%2Fapp.py").status_code, 404)
        self.assertEqual(self.client.post("/api/process", json={"video_id": "../app.py"}).status_code, 400)
        self.assertEqual(self.client.post("/api/process", json={"video_id": "missing_123.mp4"}).status_code, 404)

    def test_04_invalid_timestamp_handling(self):
        base = self._base_project(self.vid_short, 2.4)
        invalid_cases = [
            # Negative start
            lambda p: p["tracks"]["video_clips"][0].update({"start": -1.5, "end": 1.5}),
            # Inverted range (end < start)
            lambda p: p["tracks"]["video_clips"][0].update({"start": 1.8, "end": 0.5}),
            # Start >= source duration
            lambda p: p["tracks"]["video_clips"][0].update({"start": 5.0, "end": 6.0}),
            # End wildly > source duration
            lambda p: p["tracks"]["video_clips"][0].update({"start": 0.0, "end": 25.0}),
            # NaN timestamp
            lambda p: p["tracks"]["video_clips"][0].update({"start": "nan", "end": 1.5}),
            # Invalid subtitle range
            lambda p: p["subtitles"][0].update({"start": 2.0, "end": 1.0}),
            # Invalid audio trim range
            lambda p: p["tracks"]["audio"].update({"audio_trim_start": 3.0, "audio_trim_end": 1.0}),
            # Invalid graphic overlay range
            lambda p: p["tracks"]["text_overlays"].append({"kind": "text", "text": "X", "start": -2.0, "end": 1.0}),
        ]
        for idx, mutate in enumerate(invalid_cases):
            p = json.loads(json.dumps(base))
            mutate(p)
            resp = self.client.post("/api/studio/project/save", json={"project": p})
            self.assertEqual(resp.status_code, 400, f"Invalid timestamp case #{idx} was NOT rejected: {resp.get_json()}")

    def test_05_project_saving_reopening_versions_and_presets(self):
        p = self._base_project(self.vid_short, 2.4)
        p["project_name"] = "Saved Versioned Edit"
        p["aspect_ratio"]["preset"] = "16:9"
        p["subtitle_style"]["preset"] = "cinematic"
        save_r = self.client.post("/api/studio/project/save", json={"project": p, "create_version": True})
        self.assertEqual(save_r.status_code, 200)
        pid = save_r.get_json()["project"]["project_id"]
        self.created_projects.append(pid)

        # Modify & save snapshot 2
        p2 = save_r.get_json()["project"]
        p2["project_name"] = "Edited v2"
        save_r2 = self.client.post("/api/studio/project/save", json={"project": p2, "create_version": True})
        self.assertEqual(save_r2.status_code, 200)

        # Reopen by project_id preserves edits
        reopen = self.client.post("/api/studio/project/open", json={"project_id": pid})
        self.assertEqual(reopen.status_code, 200)
        self.assertEqual(reopen.get_json()["project"]["project_name"], "Edited v2")
        self.assertEqual(reopen.get_json()["project"]["aspect_ratio"]["preset"], "16:9")

        # List versions & restore v1 (versions list is newest-first)
        vers = self.client.get(f"/api/studio/project/{pid}/versions").get_json()["versions"]
        self.assertGreaterEqual(len(vers), 2)
        rest = self.client.post(f"/api/studio/project/{pid}/restore", json={"version": vers[-1]["version"]})
        self.assertEqual(rest.status_code, 200)
        self.assertEqual(rest.get_json()["project"]["project_name"], "Saved Versioned Edit")

        # Duplicate & Delete
        dup = self.client.post(f"/api/studio/project/{pid}/duplicate", json={"name": "Cloned Project"})
        self.assertEqual(dup.status_code, 200)
        dup_id = dup.get_json()["project"]["project_id"]
        self.created_projects.append(dup_id)
        d_res = self.client.delete(f"/api/studio/project/{dup_id}")
        self.assertEqual(d_res.status_code, 200)
        self.created_projects.remove(dup_id)

        # Custom presets
        pr = self.client.post("/api/studio/presets", json={"name": "_ut_preset", "style": {"font_size": 52, "color": "#11EECC"}})
        self.assertEqual(pr.status_code, 200)
        self.assertIn("_ut_preset", self.client.get("/api/studio/presets").get_json()["custom_presets"])

    def test_06_trim_split_render_aspect_ratios_and_subtitle_sync(self):
        # A. 2-segment split + trim on short 2.4s video -> expected ~1.6s output in 9:16 with text, shape & logo PNG overlays
        p = self._base_project(self.vid_short, 2.4)
        p["tracks"]["video_clips"] = [
            {"id": "s1", "label": "Seg1", "source_file": self.vid_short, "source_type": "upload", "start": 0.1, "end": 0.9, "volume": 1.0, "muted": False, "visible": True},
            {"id": "s2", "label": "Seg2", "source_file": self.vid_short, "source_type": "upload", "start": 1.4, "end": 2.2, "volume": 1.0, "muted": False, "visible": True},
        ]
        p["tracks"]["text_overlays"] = [
            {"id": "g1", "kind": "lower_third", "text": "SPEAKER", "x": 50, "y": 80, "size": 34, "color": "#FFFFFF", "bg_color": "#111827", "bg_opacity": 0.8, "opacity": 0.95, "start": 0.1, "end": 1.4, "animation": "fade"},
            {"id": "g2", "kind": "logo", "text": "", "image_file": self.logo_png, "x": 85, "y": 12, "size": 16, "opacity": 0.85, "start": 0.0, "end": 1.5, "animation": "none"},
        ]
        p["aspect_ratio"] = {"preset": "9:16", "custom_w": 1080, "custom_h": 1920, "reframe_mode": "blurred_background"}
        p["subtitle_style"]["preset"] = "podcast"
        p["export_settings"] = {"resolution": "480p", "fps": 24, "format": "mp4", "quality": "low", "custom_crf": 26}

        out1 = os.path.join(self.output_dir, f"_ut_split916_{uuid.uuid4().hex[:6]}.mp4")
        self.created_files.append(out1)
        VideoRenderer.render_studio_project(p, self.uploads_dir, self.output_dir, MUSIC_DIR, out1, mode="export")
        self.assertTrue(os.path.exists(out1))
        info1 = probe_media(out1)
        vs1 = [s for s in info1["streams"] if s["codec_type"] == "video"][0]
        dur1 = float(info1["format"]["duration"])
        self.assertEqual((vs1["width"], vs1["height"]), (480, 854))
        self.assertAlmostEqual(dur1, 1.6, delta=0.35, msg=f"Expected trimmed split duration ~1.6s, got {dur1}")
        self.assertEqual(count_studio_temp_files(self.output_dir), [])

        # B. Test longer 5.5s video trimmed to 3.0s across 16:9, 1:1, 4:5, and custom (600x800) aspect ratios
        ar_expectations = [
            ("16:9", "480p", None, None, (854, 480)),
            ("1:1", "480p", None, None, (480, 480)),
            ("4:5", "480p", None, None, (480, 600)),
            ("custom", "480p", 600, 800, (600, 800)),
        ]
        for ar_name, res_name, cw, ch, expected_wh in ar_expectations:
            p_ar = self._base_project(self.vid_long, 5.5)
            p_ar["tracks"]["video_clips"][0]["end"] = 3.0
            p_ar["aspect_ratio"] = {
                "preset": ar_name,
                "custom_w": cw or 1080,
                "custom_h": ch or 1920,
                "reframe_mode": "center_crop",
            }
            p_ar["export_settings"] = {"resolution": res_name, "fps": 25, "format": "mp4", "quality": "low", "custom_crf": 26}
            out_ar = os.path.join(self.output_dir, f"_ut_ar_{ar_name.replace(':', '')}_{uuid.uuid4().hex[:5]}.mp4")
            self.created_files.append(out_ar)
            VideoRenderer.render_studio_project(p_ar, self.uploads_dir, self.output_dir, MUSIC_DIR, out_ar, mode="export")
            info_ar = probe_media(out_ar)
            vs_ar = [s for s in info_ar["streams"] if s["codec_type"] == "video"][0]
            self.assertEqual((vs_ar["width"], vs_ar["height"]), expected_wh, f"Aspect ratio {ar_name} mismatch")
            self.assertEqual(count_studio_temp_files(self.output_dir), [])

    def test_07_audio_synchronization_mute_replace_and_bgm(self):
        # 1. Original muted -> silent audio track
        p_mute = self._base_project(self.vid_short, 2.4)
        p_mute["tracks"]["video_clips"][0]["end"] = 1.8
        p_mute["tracks"]["audio"].update({"mode": "original", "original_muted": True})
        p_mute["effects"]["hook_sfx"] = False
        p_mute["export_settings"] = {"resolution": "480p", "fps": 24, "format": "mp4", "quality": "low", "custom_crf": 28}
        out_m = os.path.join(self.output_dir, f"_ut_amute_{uuid.uuid4().hex[:6]}.mp4")
        self.created_files.append(out_m)
        VideoRenderer.render_studio_project(p_mute, self.uploads_dir, self.output_dir, MUSIC_DIR, out_m, mode="preview")
        self.assertLess(measure_max_volume_db(out_m), -55.0, "Muted audio should be silent")

        # 2. Replaced audio with sync_offset & fades
        p_rep = self._base_project(self.vid_short, 2.4)
        p_rep["tracks"]["video_clips"][0]["end"] = 1.8
        p_rep["tracks"]["audio"].update({
            "mode": "replace",
            "replacement_file": self.repl_wav,
            "sync_offset": 0.25,
            "fade_in": 0.1,
            "fade_out": 0.2,
        })
        out_r = os.path.join(self.output_dir, f"_ut_arep_{uuid.uuid4().hex[:6]}.mp4")
        self.created_files.append(out_r)
        VideoRenderer.render_studio_project(p_rep, self.uploads_dir, self.output_dir, MUSIC_DIR, out_r, mode="preview")
        self.assertGreater(measure_max_volume_db(out_r), -25.0, "Replaced audio should have active sound")

        # 3. Mix BGM + trim window
        p_bgm = self._base_project(self.vid_short, 2.4)
        p_bgm["tracks"]["video_clips"][0]["end"] = 1.8
        p_bgm["tracks"]["audio"].update({
            "mode": "mix_bgm",
            "bgm_file": "chill_lofi.wav",
            "bgm_volume": 0.4,
            "audio_trim_start": 0.2,
            "audio_trim_end": 1.6,
            "sync_offset": -0.2,
        })
        out_b = os.path.join(self.output_dir, f"_ut_abgm_{uuid.uuid4().hex[:6]}.mp4")
        self.created_files.append(out_b)
        VideoRenderer.render_studio_project(p_bgm, self.uploads_dir, self.output_dir, MUSIC_DIR, out_b, mode="preview")
        self.assertGreater(measure_max_volume_db(out_b), -35.0, "BGM mixed track should have active sound")
        self.assertEqual(count_studio_temp_files(self.output_dir), [])

    def test_08_export_cancellation_and_temp_file_cleanup(self):
        p = self._base_project(self.vid_long, 5.5)
        p["aspect_ratio"]["reframe_mode"] = "smart_ai"
        p["export_settings"] = {"resolution": "720p", "fps": 30, "format": "mp4", "quality": "medium", "custom_crf": 23}
        out_c = os.path.join(self.output_dir, f"_ut_cancel_{uuid.uuid4().hex[:6]}.mp4")
        self.created_files.append(out_c)
        cancel_ev = threading.Event()
        proc_holder = {}
        err_holder = []

        def run_render():
            try:
                VideoRenderer.render_studio_project(
                    p, self.uploads_dir, self.output_dir, MUSIC_DIR, out_c,
                    mode="export", cancel_event=cancel_ev, proc_holder=proc_holder,
                )
            except Exception as e:
                err_holder.append(str(e))

        t = threading.Thread(target=run_render)
        t.start()
        time.sleep(0.35)
        cancel_ev.set()
        if proc_holder.get("proc"):
            try:
                proc_holder["proc"].kill()
            except Exception:
                pass
        t.join(timeout=15)
        self.assertTrue(err_holder, "Cancelled render must abort cleanly with exception")
        self.assertFalse(os.path.exists(out_c), "Cancelled incomplete output file must be cleaned up")
        self.assertEqual(count_studio_temp_files(self.output_dir), [], "No temp files may leak after cancel")

        # Also test HTTP /api/studio/cancel/<task_id> on a real HTTP render request
        start_r = self.client.post("/api/studio/render_project", json={"project": p, "mode": "preview"})
        self.assertEqual(start_r.status_code, 200)
        tid = start_r.get_json()["task_id"]
        time.sleep(0.25)
        can_r = self.client.post(f"/api/studio/cancel/{tid}", json={})
        self.assertEqual(can_r.status_code, 200)
        for _ in range(40):
            st = self.client.get(f"/api/status/{tid}").get_json()
            if st.get("status") in ("cancelled", "failed", "completed"):
                break
            time.sleep(0.25)
        self.assertIn(st.get("status"), ("cancelled", "completed"))
        self.assertEqual(count_studio_temp_files(self.output_dir), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
