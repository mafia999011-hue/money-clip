import os
import re
import time
import uuid
import shutil
import subprocess
import yt_dlp


def _normalize_live_url(url: str) -> str:
    url = (url or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    # If user pasted a YouTube channel URL without /live or /watch, append /live
    if ("youtube.com/@" in url or "youtube.com/c/" in url or "youtube.com/channel/" in url) and "/live" not in url and "/watch" not in url and "/videos" not in url and "/shorts" not in url:
        url = url.rstrip("/") + "/live"
    return url


def _find_cookies_file() -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    possible_cookies = [
        os.path.join(base_dir, "..", "data", "cookies.txt"),
        os.path.join(base_dir, "..", "cookies.txt"),
        os.path.join(os.path.expanduser("~"), "cookies.txt"),
    ]
    for c_path in possible_cookies:
        if os.path.exists(c_path) and os.path.getsize(c_path) > 10:
            return c_path
    return ""


class LiveStreamRecorder:
    @staticmethod
    def inspect_url(url: str) -> dict:
        """Checks if a URL is currently live and returns channel/stream info."""
        url = _normalize_live_url(url)
        node_path = shutil.which('node')
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'skip_download': True,
            'noplaylist': True,
            'playlist_items': '1',
            'extractor_args': {
                'youtube': {
                    'player_client': ['android', 'web', 'mweb']
                }
            }
        }
        if node_path:
            ydl_opts['js_runtimes'] = {'node': {'path': node_path}}
        cookie_file = _find_cookies_file()
        if cookie_file:
            ydl_opts['cookiefile'] = cookie_file

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            try:
                info = ydl.extract_info(url, download=False)
                if info and 'entries' in info and info['entries']:
                    info = info['entries'][0]
                if not info:
                    return {"is_live": False, "error": "Could not retrieve stream details.", "url": url}

                live_status = info.get('live_status')
                is_live = bool(info.get('is_live') or live_status == 'is_live')
                title = info.get('title') or "Live Stream"
                uploader = info.get('uploader') or info.get('channel') or "Streamer"
                thumbnail = info.get('thumbnail') or ""
                viewers = info.get('concurrent_view_count') or info.get('view_count') or 0
                category = (info.get('categories') or ["Live Streaming"])[0] if info.get('categories') else "Gaming / Entertainment"

                if not is_live:
                    if live_status == 'is_upcoming':
                        err_detail = "Stream is scheduled (upcoming) and has not started broadcasting yet."
                    elif live_status == 'was_live':
                        err_detail = "This live broadcast has ended (now a VOD). Use the YouTube & Twitch URL tab instead."
                    else:
                        err_detail = "Channel is currently offline or this link is a regular VOD."
                    return {
                        "is_live": False,
                        "title": re.sub(r'[\r\n\t]+', ' ', title).strip(),
                        "uploader": uploader,
                        "error": err_detail,
                        "url": url
                    }

                return {
                    "is_live": True,
                    "title": re.sub(r'[\r\n\t]+', ' ', title).strip(),
                    "uploader": uploader,
                    "thumbnail": thumbnail,
                    "viewers": viewers,
                    "category": category,
                    "url": url
                }
            except Exception as e:
                err_text = str(e)
                lower_err = err_text.lower()
                if any(x in lower_err for x in ["not currently live", "offline", "not live", "does not exist"]):
                    clean_msg = "Channel is currently offline."
                elif "live event will begin" in lower_err or "premieres in" in lower_err:
                    clean_msg = "Scheduled broadcast has not started yet."
                else:
                    clean_msg = re.sub(r'ERROR:\s*\[.*?\]\s*', '', err_text).strip()
                return {
                    "is_live": False,
                    "error": clean_msg or "Streamer is currently offline.",
                    "url": url
                }

    @staticmethod
    def _run_ffmpeg_capture(cmd: list, output_filepath: str, duration_seconds: int, progress_callback=None) -> tuple:
        """Runs FFmpeg with real-time progress reporting and a watchdog timeout."""
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        start_wall = time.time()
        max_wait = max(45, int(duration_seconds) + 60)
        last_pct = 30
        stderr_lines = []

        # Read -progress pipe:1 output
        try:
            while True:
                if time.time() - start_wall > max_wait:
                    proc.kill()
                    proc.wait()
                    return -1, "Live stream capture timed out."

                line = proc.stdout.readline()
                if not line:
                    if proc.poll() is not None:
                        break
                    time.sleep(0.1)
                    continue

                line = line.strip()
                if line.startswith("out_time_us="):
                    try:
                        us = int(line.split("=", 1)[1])
                        if us > 0 and duration_seconds > 0:
                            sec = min(float(duration_seconds), us / 1_000_000.0)
                            pct = min(95, 30 + int((sec / duration_seconds) * 65))
                            if pct > last_pct:
                                last_pct = pct
                                if progress_callback:
                                    progress_callback(
                                        f"🔴 Capturing live broadcast: {sec:.0f}s / {duration_seconds}s...",
                                        pct
                                    )
                    except ValueError:
                        pass
                elif line == "progress=end":
                    break
        finally:
            if proc.stderr:
                stderr_lines.append(proc.stderr.read())
            rc = proc.wait()

        return rc, "\n".join(stderr_lines)

    @staticmethod
    def record_live_snippet(url: str, output_dir: str, duration_seconds: int = 180, progress_callback = None) -> dict:
        """
        Connects to an ongoing live stream and captures a snippet of specified duration (in seconds).
        Handles HLS (.m3u8) live streams cleanly without hanging reconnect loops.
        """
        url = _normalize_live_url(url)
        duration_seconds = max(5, int(duration_seconds or 60))
        os.makedirs(output_dir, exist_ok=True)
        if progress_callback:
            progress_callback(f"Connecting to live broadcast: {url}...", 10)

        node_path = shutil.which('node')
        ydl_opts = {
            # Prefer combined HLS/muxed stream up to 1080p first, fallback to split video+audio
            'format': 'best[height<=1080][protocol*=m3u8]/best[height<=1080]/bestvideo[height<=1080]+bestaudio/best',
            'quiet': True,
            'no_warnings': True,
            'noplaylist': True,
            'playlist_items': '1',
            'extractor_args': {
                'youtube': {
                    'player_client': ['android', 'web', 'mweb']
                }
            }
        }
        if node_path:
            ydl_opts['js_runtimes'] = {'node': {'path': node_path}}
        cookie_file = _find_cookies_file()
        if cookie_file:
            ydl_opts['cookiefile'] = cookie_file

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info and 'entries' in info and info['entries']:
                info = info['entries'][0]

            live_status = info.get('live_status')
            if live_status == 'is_upcoming':
                raise RuntimeError("This stream is scheduled and has not started broadcasting yet.")
            if live_status == 'was_live':
                raise RuntimeError("This broadcast has already ended (now a VOD). Use the YouTube & Twitch URL tab instead.")
            if not (info.get('is_live') or live_status == 'is_live'):
                raise RuntimeError("Channel is currently offline or not broadcasting live.")

            stream_urls = []
            http_headers = info.get('http_headers') or {}

            if info.get('url'):
                stream_urls = [info['url']]
                if not http_headers and info.get('http_headers'):
                    http_headers = info['http_headers']
            elif info.get('requested_formats'):
                for rf in info['requested_formats']:
                    if rf.get('url'):
                        stream_urls.append(rf['url'])
                        if not http_headers and rf.get('http_headers'):
                            http_headers = rf['http_headers']
            elif info.get('formats'):
                # Fallback scan for combined HLS or best format
                for f in reversed(info['formats']):
                    if f.get('url') and (f.get('protocol') in ['m3u8', 'm3u8_native'] or 'm3u8' in f.get('url', '')) and f.get('vcodec') != 'none' and f.get('acodec') != 'none':
                        stream_urls = [f['url']]
                        http_headers = f.get('http_headers') or http_headers
                        break
                if not stream_urls:
                    for f in reversed(info['formats']):
                        if f.get('url') and ('m3u8' in f.get('url', '') or f.get('protocol') in ['m3u8', 'm3u8_native']):
                            stream_urls = [f['url']]
                            http_headers = f.get('http_headers') or http_headers
                            break
                if not stream_urls:
                    for f in reversed(info['formats']):
                        if f.get('url'):
                            stream_urls = [f['url']]
                            http_headers = f.get('http_headers') or http_headers
                            break

            title = info.get('title') or "Live Stream"
            uploader = info.get('uploader') or info.get('channel') or "Streamer"

        if not stream_urls:
            raise RuntimeError("Unable to resolve live stream URL. The streamer might be offline.")

        unique_id = uuid.uuid4().hex[:8]
        safe_title = re.sub(r'[^a-zA-Z0-9_-]', '_', title)[:30].strip('_') or "stream"
        output_filename = f"live_{unique_id}_{safe_title}.mp4"
        output_filepath = os.path.join(output_dir, output_filename)

        if progress_callback:
            progress_callback(f"🔴 Recording live snippet ({duration_seconds}s) from {uploader}...", 30)

        def build_ffmpeg_cmd(reencode: bool = False) -> list:
            c = ["ffmpeg", "-y", "-loglevel", "warning", "-progress", "pipe:1"]
            ua = http_headers.get("User-Agent")
            ref = http_headers.get("Referer")

            for s_url in stream_urls:
                is_hls = ".m3u8" in s_url or "m3u8" in s_url or "hls_playlist" in s_url
                if ua:
                    c.extend(["-user_agent", ua])
                if ref:
                    c.extend(["-headers", f"Referer: {ref}\r\n"])
                # Note: Do NOT pass -reconnect_streamed / -reconnect_at_eof on HLS manifests,
                # as FFmpeg's HLS demuxer stalls indefinitely on segment EOF with those HTTP flags.
                if not is_hls:
                    c.extend(["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"])
                c.extend(["-i", s_url])

            c.extend(["-t", str(duration_seconds)])
            if len(stream_urls) >= 2:
                c.extend(["-map", "0:v:0?", "-map", "1:a:0?"])
            else:
                c.extend(["-map", "0:v:0?", "-map", "0:a:0?"])

            if reencode:
                c.extend(["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-c:a", "aac"])
            else:
                c.extend(["-c:v", "copy", "-c:a", "aac"])

            c.extend(["-avoid_negative_ts", "make_zero", "-movflags", "+faststart", output_filepath])
            return c

        rc, err_out = LiveStreamRecorder._run_ffmpeg_capture(
            build_ffmpeg_cmd(reencode=False),
            output_filepath,
            duration_seconds,
            progress_callback=progress_callback
        )

        if rc != 0 or not (os.path.exists(output_filepath) and os.path.getsize(output_filepath) > 1000):
            if progress_callback:
                progress_callback(f"Re-encoding live stream for compatibility...", 35)
            rc, err_out = LiveStreamRecorder._run_ffmpeg_capture(
                build_ffmpeg_cmd(reencode=True),
                output_filepath,
                duration_seconds,
                progress_callback=progress_callback
            )
            if rc != 0 or not (os.path.exists(output_filepath) and os.path.getsize(output_filepath) > 1000):
                raise RuntimeError(f"FFmpeg live recording failed: {err_out[-400:] if err_out else 'Stream interrupted'}")

        if progress_callback:
            progress_callback("Live snippet recorded successfully!", 100)

        return {
            "video_id": output_filename,
            "title": f"🔴 Live: {re.sub(r'[\r\n\t]+', ' ', title).strip()}",
            "duration": duration_seconds,
            "platform": "Live Stream",
            "filepath": output_filepath
        }
