import os
import json
import subprocess

try:
    import cv2
    import numpy as np
    HAS_OPENCV = True
except Exception:
    cv2 = None
    np = None
    HAS_OPENCV = False


def _find_cascade_path(filename: str) -> str:
    candidates = []
    if HAS_OPENCV and getattr(getattr(cv2, "data", None), "haarcascades", None):
        candidates.append(os.path.join(cv2.data.haarcascades, filename))
    candidates.extend([
        os.path.join("/data/data/com.termux/files/usr/share/opencv5/haarcascades", filename),
        os.path.join("/data/data/com.termux/files/usr/share/opencv4/haarcascades", filename),
        os.path.join("/usr/share/opencv4/haarcascades", filename),
        os.path.join("/usr/share/opencv/haarcascades", filename),
    ])
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return ""


class VideoReframer:
    @staticmethod
    def get_video_info(video_path: str) -> dict:
        """Fetch video duration, width, height using ffprobe."""
        cmd = [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height,duration:format=duration",
            "-of", "json",
            video_path,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0:
            return {"width": 1920, "height": 1080, "duration": 60.0}

        try:
            data = json.loads(res.stdout.decode())
            streams = data.get("streams", [{}])[0]
            fmt = data.get("format", {})
            width = int(streams.get("width", 1920))
            height = int(streams.get("height", 1080))
            dur_str = streams.get("duration") or fmt.get("duration") or "60.0"
            duration = float(dur_str)
            return {"width": width, "height": height, "duration": duration}
        except Exception:
            return {"width": 1920, "height": 1080, "duration": 60.0}

    @staticmethod
    def get_filter_complex(mode: str = "blurred_background", width: int = 1080, height: int = 1920) -> str:
        """Returns a simple fallback FFmpeg filter_complex string for vertical 9:16."""
        if mode == "center_crop":
            return f"[0:v]crop=ih*(9/16):ih:(iw-ow)/2:0,scale={width}:{height}:flags=bicubic[v_reframed]"
        return (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},boxblur=25:5[bg];"
            f"[0:v]scale={width}:-2[fg];"
            f"[bg][fg]overlay=0:({height}-overlay_h)/2[v_reframed]"
        )

    @classmethod
    def generate_smart_crop_track(
        cls,
        video_path: str,
        start_time: float,
        duration: float,
        target_w: int,
        target_h: int,
        sendcmd_path: str,
        sample_fps: float = 4.0,
    ) -> dict:
        """
        Smart AI Reframing:
        Detects faces and measures per-face mouth motion energy to identify the active
        speaker, falls back to visual motion tracking when no faces appear, smooths the
        camera trajectory (with deadband & speaker-switch cuts), and emits an FFmpeg
        `sendcmd` script for dynamic crop coordinates.
        """
        info = cls.get_video_info(video_path)
        src_w = max(2, int(info.get("width", 1920)))
        src_h = max(2, int(info.get("height", 1080)))
        target_ar = target_w / max(1, target_h)
        src_ar = src_w / max(1, src_h)

        if src_ar >= target_ar:
            crop_h = src_h - (src_h % 2)
            crop_w = int(round(crop_h * target_ar))
            crop_w -= crop_w % 2
            crop_w = max(2, min(src_w - (src_w % 2), crop_w))
        else:
            crop_w = src_w - (src_w % 2)
            crop_h = int(round(crop_w / target_ar))
            crop_h -= crop_h % 2
            crop_h = max(2, min(src_h - (src_h % 2), crop_h))

        max_x = max(0, src_w - crop_w)
        max_y = max(0, src_h - crop_h)
        default_x = max_x // 2
        default_y = max_y // 2

        if not HAS_OPENCV or (max_x < 4 and max_y < 4):
            # Already matching aspect ratio or OpenCV unavailable -> clean center fallback
            os.makedirs(os.path.dirname(os.path.abspath(sendcmd_path)), exist_ok=True)
            with open(sendcmd_path, "w", encoding="utf-8") as f:
                f.write(f"0.00 [enter] crop x {default_x};\n0.00 [enter] crop y {default_y};\n")
            return {
                "sendcmd_path": sendcmd_path,
                "crop_w": crop_w,
                "crop_h": crop_h,
                "init_x": default_x,
                "init_y": default_y,
                "faces_detected": 0,
                "speaker_switches": 0,
            }

        frontal_xml = _find_cascade_path("haarcascade_frontalface_alt2.xml") or _find_cascade_path("haarcascade_frontalface_default.xml")
        profile_xml = _find_cascade_path("haarcascade_profileface.xml")
        frontal_det = cv2.CascadeClassifier(frontal_xml) if frontal_xml else None
        profile_det = cv2.CascadeClassifier(profile_xml) if profile_xml else None

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            with open(sendcmd_path, "w", encoding="utf-8") as f:
                f.write(f"0.00 [enter] crop x {default_x};\n0.00 [enter] crop y {default_y};\n")
            return {
                "sendcmd_path": sendcmd_path,
                "crop_w": crop_w,
                "crop_h": crop_h,
                "init_x": default_x,
                "init_y": default_y,
                "faces_detected": 0,
                "speaker_switches": 0,
            }

        native_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        if native_fps <= 1.0 or native_fps > 120.0:
            native_fps = 30.0
        step_frames = max(1, int(round(native_fps / sample_fps)))

        if start_time > 0.1:
            cap.set(cv2.CAP_PROP_POS_MSEC, start_time * 1000.0)

        ana_w = min(640, src_w)
        scale = ana_w / float(src_w)
        ana_h = max(2, int(round(src_h * scale)))

        prev_gray = None
        prev_faces = []  # [{"cx", "cy", "mouth"}]
        locked_cx = src_w / 2.0
        locked_cy = src_h / 2.0
        jump_streak = 0
        speaker_switches = 0
        total_faces = 0

        raw_samples = []  # [(rel_t, target_cx, target_cy, is_jump)]
        frame_idx = 0
        max_frames = int(duration * native_fps) + 2

        try:
            while frame_idx < max_frames:
                ret = cap.grab()
                if not ret:
                    break

                if frame_idx % step_frames == 0:
                    ok, frame = cap.retrieve()
                    if not ok or frame is None:
                        frame_idx += 1
                        continue

                    rel_t = round(frame_idx / native_fps, 2)
                    small = cv2.resize(frame, (ana_w, ana_h), interpolation=cv2.INTER_AREA)
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                    eq_gray = cv2.equalizeHist(gray)

                    detected = []
                    min_sz = max(18, int(ana_h * 0.06))
                    if frontal_det is not None and not frontal_det.empty():
                        rects = frontal_det.detectMultiScale(
                            gray, scaleFactor=1.12, minNeighbors=4, minSize=(min_sz, min_sz)
                        )
                        if len(rects) == 0:
                            rects = frontal_det.detectMultiScale(
                                eq_gray, scaleFactor=1.12, minNeighbors=4, minSize=(min_sz, min_sz)
                            )
                        for (x, y, w, h) in rects:
                            detected.append((int(x), int(y), int(w), int(h)))

                    # Try profile detector (left & flipped right) if no frontal faces found
                    if not detected and profile_det is not None and not profile_det.empty():
                        p_rects = profile_det.detectMultiScale(
                            eq_gray, scaleFactor=1.15, minNeighbors=4, minSize=(min_sz, min_sz)
                        )
                        for (x, y, w, h) in p_rects:
                            detected.append((int(x), int(y), int(w), int(h)))
                        if not detected:
                            flipped = cv2.flip(eq_gray, 1)
                            fp_rects = profile_det.detectMultiScale(
                                flipped, scaleFactor=1.15, minNeighbors=4, minSize=(min_sz, min_sz)
                            )
                            for (x, y, w, h) in fp_rects:
                                detected.append((ana_w - int(x) - int(w), int(y), int(w), int(h)))

                    curr_faces_state = []
                    target_cx = locked_cx
                    target_cy = locked_cy
                    is_jump = False

                    if detected:
                        total_faces += len(detected)
                        best_score = -1.0
                        best_face = None

                        for (fx, fy, fw, fh) in detected:
                            cx_src = (fx + fw * 0.5) / scale
                            cy_src = (fy + fh * 0.45) / scale

                            # Lower-third mouth region ROI for active speaker detection
                            mx1 = max(0, fx + int(fw * 0.22))
                            mx2 = min(ana_w, fx + int(fw * 0.78))
                            my1 = max(0, fy + int(fh * 0.58))
                            my2 = min(ana_h, fy + int(fh * 0.96))

                            mouth_roi = None
                            mouth_energy = 0.0
                            if mx2 > mx1 + 4 and my2 > my1 + 4:
                                mouth_roi = cv2.resize(gray[my1:my2, mx1:mx2], (32, 20))
                                # Match with closest face in previous sample
                                best_prev = None
                                best_dist = 1e9
                                for pf in prev_faces:
                                    d = abs(pf["cx"] - cx_src) + abs(pf["cy"] - cy_src)
                                    if d < best_dist and abs(pf["cx"] - cx_src) < src_w * 0.14:
                                        best_dist = d
                                        best_prev = pf
                                if best_prev is not None and best_prev["mouth"] is not None:
                                    mouth_energy = float(np.mean(cv2.absdiff(mouth_roi, best_prev["mouth"])))

                            area_ratio = (fw * fh) / float(ana_w * ana_h)
                            sticky_bonus = 6.0 if abs(cx_src - locked_cx) < src_w * 0.12 else 0.0
                            score = mouth_energy * 2.5 + (area_ratio ** 0.5) * 18.0 + sticky_bonus

                            curr_faces_state.append({"cx": cx_src, "cy": cy_src, "mouth": mouth_roi})
                            if score > best_score:
                                best_score = score
                                best_face = (cx_src, cy_src)

                        if best_face is not None:
                            cand_cx, cand_cy = best_face
                            if abs(cand_cx - locked_cx) > src_w * 0.22:
                                jump_streak += 1
                                if jump_streak >= 2 or not raw_samples:
                                    target_cx, target_cy = cand_cx, cand_cy
                                    is_jump = True
                                    speaker_switches += 1
                                    jump_streak = 0
                            else:
                                jump_streak = 0
                                target_cx, target_cy = cand_cx, cand_cy
                    else:
                        # No face visible -> track primary visual motion centroid
                        jump_streak = 0
                        if prev_gray is not None:
                            diff = cv2.absdiff(prev_gray, gray)
                            _, mask = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)
                            motion_pixels = int(np.count_nonzero(mask))
                            if motion_pixels > (ana_w * ana_h * 0.008):
                                moments = cv2.moments(mask)
                                if moments["m00"] > 0:
                                    mx = (moments["m10"] / moments["m00"]) / scale
                                    my = (moments["m01"] / moments["m00"]) / scale
                                    target_cx = 0.7 * locked_cx + 0.3 * mx
                                    target_cy = 0.7 * locked_cy + 0.3 * my

                    prev_faces = curr_faces_state
                    prev_gray = gray

                    # Apply deadband & smooth tracking
                    if not raw_samples or is_jump:
                        locked_cx, locked_cy = target_cx, target_cy
                    else:
                        if abs(target_cx - locked_cx) > src_w * 0.025:
                            locked_cx = locked_cx + 0.42 * (target_cx - locked_cx)
                        if abs(target_cy - locked_cy) > src_h * 0.025:
                            locked_cy = locked_cy + 0.35 * (target_cy - locked_cy)

                    crop_x = int(max(0, min(max_x, round(locked_cx - crop_w / 2.0))))
                    crop_y = int(max(0, min(max_y, round(locked_cy - crop_h / 2.0))))
                    # Make even integers for clean YUV420 alignment
                    crop_x -= crop_x % 2
                    crop_y -= crop_y % 2
                    raw_samples.append((rel_t, crop_x, crop_y, is_jump))

                frame_idx += 1
        finally:
            cap.release()

        if not raw_samples:
            raw_samples = [(0.0, default_x, default_y, False)]

        # Smoothly interpolate between consecutive non-jump keyframes at ~10Hz
        cmd_lines = []
        init_x = raw_samples[0][1]
        init_y = raw_samples[0][2]
        last_written = None

        for i, (t_curr, x_curr, y_curr, jump_flag) in enumerate(raw_samples):
            if i == 0:
                cmd_lines.append(f"{t_curr:.2f} [enter] crop x {x_curr};")
                cmd_lines.append(f"{t_curr:.2f} [enter] crop y {y_curr};")
                last_written = (x_curr, y_curr)
                continue

            t_prev, x_prev, y_prev, _ = raw_samples[i - 1]
            dt = t_curr - t_prev
            if jump_flag or dt <= 0.11 or (x_curr == x_prev and y_curr == y_prev):
                if (x_curr, y_curr) != last_written:
                    cmd_lines.append(f"{t_curr:.2f} [enter] crop x {x_curr};")
                    cmd_lines.append(f"{t_curr:.2f} [enter] crop y {y_curr};")
                    last_written = (x_curr, y_curr)
            else:
                steps = max(1, min(4, int(round(dt / 0.1))))
                for s in range(1, steps + 1):
                    alpha = s / float(steps)
                    t_sub = t_prev + dt * alpha
                    x_sub = int(round(x_prev + (x_curr - x_prev) * alpha))
                    y_sub = int(round(y_prev + (y_curr - y_prev) * alpha))
                    x_sub -= x_sub % 2
                    y_sub -= y_sub % 2
                    if (x_sub, y_sub) != last_written:
                        cmd_lines.append(f"{t_sub:.2f} [enter] crop x {x_sub};")
                        cmd_lines.append(f"{t_sub:.2f} [enter] crop y {y_sub};")
                        last_written = (x_sub, y_sub)

        os.makedirs(os.path.dirname(os.path.abspath(sendcmd_path)), exist_ok=True)
        with open(sendcmd_path, "w", encoding="utf-8") as f:
            f.write("\n".join(cmd_lines) + "\n")

        return {
            "sendcmd_path": sendcmd_path,
            "crop_w": crop_w,
            "crop_h": crop_h,
            "init_x": init_x,
            "init_y": init_y,
            "faces_detected": total_faces,
            "speaker_switches": speaker_switches,
        }
