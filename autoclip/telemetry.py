import os
import json
import uuid
import threading
from datetime import datetime


class TelemetryStore:
    """Thread-safe persistent store for Gemini API calls, token usage, and video processing errors."""

    _lock = threading.Lock()
    _default_file = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data",
        "telemetry.json",
    )

    @classmethod
    def _empty_state(cls) -> dict:
        return {
            "totals": {
                "total_calls": 0,
                "success_calls": 0,
                "failed_calls": 0,
                "prompt_tokens": 0,
                "candidates_tokens": 0,
                "total_tokens": 0,
                "cached_tokens": 0,
            },
            "by_model": {},
            "by_stage": {},
            "api_calls": [],
            "errors": [],
        }

    @classmethod
    def _load(cls, filepath: str = None) -> dict:
        path = filepath or cls._default_file
        if not os.path.exists(path):
            return cls._empty_state()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            base = cls._empty_state()
            base["totals"].update(data.get("totals", {}))
            base["by_model"] = data.get("by_model", {})
            base["by_stage"] = data.get("by_stage", {})
            base["api_calls"] = data.get("api_calls", [])
            base["errors"] = data.get("errors", [])
            return base
        except Exception:
            return cls._empty_state()

    @classmethod
    def _save(cls, data: dict, filepath: str = None):
        path = filepath or cls._default_file
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, path)

    @classmethod
    def record_api_call(
        cls,
        stage: str,
        model: str,
        status: str,
        http_status: int = 0,
        duration_ms: int = 0,
        prompt_tokens: int = 0,
        candidates_tokens: int = 0,
        total_tokens: int = 0,
        cached_tokens: int = 0,
        video_context: str = "",
        error_message: str = "",
    ):
        with cls._lock:
            data = cls._load()
            totals = data["totals"]
            totals["total_calls"] += 1
            is_ok = status == "success"
            if is_ok:
                totals["success_calls"] += 1
            else:
                totals["failed_calls"] += 1

            p_tok = int(prompt_tokens or 0)
            c_tok = int(candidates_tokens or 0)
            t_tok = int(total_tokens or (p_tok + c_tok))
            ca_tok = int(cached_tokens or 0)

            totals["prompt_tokens"] += p_tok
            totals["candidates_tokens"] += c_tok
            totals["total_tokens"] += t_tok
            totals["cached_tokens"] += ca_tok

            m_stats = data["by_model"].setdefault(
                model,
                {
                    "calls": 0,
                    "success": 0,
                    "failed": 0,
                    "prompt_tokens": 0,
                    "candidates_tokens": 0,
                    "total_tokens": 0,
                },
            )
            m_stats["calls"] += 1
            if is_ok:
                m_stats["success"] += 1
            else:
                m_stats["failed"] += 1
            m_stats["prompt_tokens"] += p_tok
            m_stats["candidates_tokens"] += c_tok
            m_stats["total_tokens"] += t_tok

            s_stats = data["by_stage"].setdefault(
                stage,
                {"calls": 0, "success": 0, "failed": 0, "total_tokens": 0},
            )
            s_stats["calls"] += 1
            if is_ok:
                s_stats["success"] += 1
            else:
                s_stats["failed"] += 1
            s_stats["total_tokens"] += t_tok

            entry = {
                "id": uuid.uuid4().hex[:8],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "stage": stage,
                "model": model,
                "status": status,
                "http_status": int(http_status or 0),
                "duration_ms": int(duration_ms or 0),
                "prompt_tokens": p_tok,
                "candidates_tokens": c_tok,
                "total_tokens": t_tok,
                "video_context": (video_context or "")[:80],
                "error_message": (error_message or "")[:300],
            }
            data["api_calls"].insert(0, entry)
            data["api_calls"] = data["api_calls"][:500]
            cls._save(data)

    @classmethod
    def record_error(
        cls,
        stage: str,
        message: str,
        video_name: str = "",
        model: str = "",
        error_type: str = "RuntimeError",
        details: str = "",
    ):
        with cls._lock:
            data = cls._load()
            entry = {
                "id": uuid.uuid4().hex[:8],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "stage": stage,
                "video_name": (video_name or "Unknown Video")[:100],
                "model": model or "-",
                "error_type": error_type,
                "message": (message or "Unknown error")[:400],
                "details": (details or "")[:1500],
            }
            data["errors"].insert(0, entry)
            data["errors"] = data["errors"][:300]
            cls._save(data)

    @classmethod
    def get_summary(cls) -> dict:
        with cls._lock:
            data = cls._load()
            return {
                "totals": data["totals"],
                "by_model": data["by_model"],
                "by_stage": data["by_stage"],
                "api_calls": data["api_calls"],
                "errors": data["errors"],
                "error_count": len(data["errors"]),
            }

    @classmethod
    def clear_logs(cls, target: str = "all"):
        with cls._lock:
            data = cls._load()
            if target in ("all", "calls"):
                data["totals"] = cls._empty_state()["totals"]
                data["by_model"] = {}
                data["by_stage"] = {}
                data["api_calls"] = []
            if target in ("all", "errors"):
                data["errors"] = []
            cls._save(data)
