"""Optional integration discovery. No downloads, model loads or network calls."""
import importlib.util
import os
from pathlib import Path
import shutil


def module_found(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def executable(setting, default):
    return shutil.which(os.path.expanduser(os.environ.get(setting, default)))


def model_found(setting):
    value = os.environ.get(setting)
    return bool(value and Path(value).expanduser().is_file())


def doctor():
    return {
        "ollama_cli": bool(shutil.which("ollama")),
        "searxng_configured": bool(os.environ.get("MOCKINGJAY_SEARCH_URL")),
        "whisper_cpp": bool(executable("MOCKINGJAY_WHISPER_BIN", "whisper-cli")),
        "whisper_model": model_found("MOCKINGJAY_WHISPER_MODEL"),
        "ffmpeg": bool(executable("MOCKINGJAY_FFMPEG_BIN", "ffmpeg")),
        "piper_tts": module_found("piper_tts"),
        "piper_model": model_found("MOCKINGJAY_PIPER_MODEL"),
        "mcp_sdk": module_found("mcp"),
        "sqlite_vec": module_found("sqlite_vec"),
        "sqlite_vec_selected": os.environ.get("MOCKINGJAY_VECTOR_BACKEND") == "sqlite-vec",
        "aider_cli": bool(shutil.which("aider")),
        "peft": module_found("peft"),
    }
