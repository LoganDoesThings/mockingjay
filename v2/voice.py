"""Local, opt-in voice adapters. Only terminal commands use these in this release."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from integrations import executable, module_found

MAX_AUDIO = 8 * 1024 * 1024
MAX_WAV = 16 * 1024 * 1024
MAX_TEXT = 2000


def model(setting):
    value = os.environ.get(setting)
    if not value or not Path(value).expanduser().is_file():
        raise ValueError(f"Set {setting} to an installed local model file.")
    return str(Path(value).expanduser().resolve())


def tool(setting, default):
    path = executable(setting, default)
    if not path:
        raise ValueError(f"Install {default} or set {setting} to a trusted executable.")
    return path


def run(args, timeout, data=None):
    try:
        subprocess.run(args, input=data, stdin=subprocess.DEVNULL if data is None else None,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=timeout)
    except (subprocess.SubprocessError, OSError):
        raise RuntimeError("Local voice tool failed or timed out; check the binary and model.") from None


def transcribe(path, runner=run):
    path = Path(path).expanduser()
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_AUDIO:
        raise ValueError("Choose a local audio file no larger than 8 MiB.")
    # Use a fixed, private temporary input name and avoid arbitrary protocol/playlist input.
    with path.open("rb") as src:
        data = src.read(MAX_AUDIO + 1)
    if len(data) > MAX_AUDIO:
        raise ValueError("Audio exceeds 8 MiB.")
    formats = [
        (data[:4] == b"RIFF" and data[8:12] == b"WAVE", "wav"),
        (data[:4] == b"OggS", "ogg"),
        (data[:4] == b"\x1a\x45\xdf\xa3", "matroska"),
        (data[4:8] == b"ftyp", "mov"),
        (data[:3] == b"ID3" or len(data) > 1 and data[0] == 255 and data[1] & 224 == 224, "mp3"),
    ]
    fmt = next((f for ok, f in formats if ok), None)
    if not fmt:
        raise ValueError("Supported audio: WAV, Ogg, WebM, MP4/M4A or MP3.")
    ffmpeg = tool("MOCKINGJAY_FFMPEG_BIN", "ffmpeg")
    whisper = tool("MOCKINGJAY_WHISPER_BIN", "whisper-cli")
    weights = model("MOCKINGJAY_WHISPER_MODEL")
    with tempfile.TemporaryDirectory(prefix="mockingjay-voice-") as directory:
        root = Path(directory)
        source, wav, prefix = root/"input", root/"audio.wav", root/"transcript"
        source.write_bytes(data)
        # CPU-only Whisper keeps the chat model's GPU VRAM available. Limit to 60 seconds.
        runner([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                "-protocol_whitelist", "file,pipe", "-f", fmt, "-i", str(source),
                "-vn", "-sn", "-dn", "-t", "60", "-ar", "16000", "-ac", "1",
                "-c:a", "pcm_s16le", str(wav)], 60)
        runner([whisper, "-m", weights, "-f", str(wav), "-ng", "-t", "4",
                "-otxt", "-of", str(prefix)], 240)
        result = prefix.with_suffix(".txt")
        if not result.is_file() or result.stat().st_size > 64_000:
            raise RuntimeError("Whisper returned no valid transcript.")
        return result.read_text(encoding="utf-8").strip()[:6000]


# Run the documented Piper API in a separate, bounded local subprocess.
# Input is stdin, never interpolated into code or process arguments.
_PIPER = """import sys, wave
from piper_tts import PiperVoice
voice = PiperVoice.load(sys.argv[1])
with wave.open(sys.argv[2], "wb") as wav:
    voice.synthesize_wav(sys.stdin.buffer.read().decode("utf-8"), wav)
"""


def speak(text, output, runner=run):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise ValueError("Provide 1–2000 characters of speech text.")
    if not module_found("piper_tts"):
        raise ValueError("Install piper-tts (1.9 or later, below 2) in your Python environment.")
    weights = model("MOCKINGJAY_PIPER_MODEL")
    output = Path(output).expanduser()
    if output.suffix.lower() != ".wav" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new .wav output file; existing files are not overwritten.")
    with tempfile.TemporaryDirectory(prefix="mockingjay-voice-") as directory:
        wav = Path(directory)/"speech.wav"
        runner([sys.executable, "-c", _PIPER, weights, str(wav)], 180, text.encode("utf-8"))
        if not wav.is_file() or not 44 <= wav.stat().st_size <= MAX_WAV:
            raise RuntimeError("Piper returned no valid WAV or output exceeded 16 MiB.")
        data = wav.read_bytes()
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise RuntimeError("Piper output was not WAV.")
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
