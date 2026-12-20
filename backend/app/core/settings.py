"""Central filesystem and application configuration."""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Load environment variables from .env
ENV_FILE = PROJECT_ROOT / ".env"
if ENV_FILE.exists():
    load_dotenv(dotenv_path=ENV_FILE)

# Directory configurations
FRONTEND_DIR = PROJECT_ROOT / "frontend"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
ASSETS_DIR = FRONTEND_DIR / "assets"
UPLOAD_DIR = FRONTEND_DIR / "static" / "uploads"
CROPS_DIR = UPLOAD_DIR / "crops"
MODEL_DIR = PROJECT_ROOT / "backend" / "resources" / "models"
DATABASE_DIR = PROJECT_ROOT / "database"

for directory in (UPLOAD_DIR, CROPS_DIR, MODEL_DIR, DATABASE_DIR):
    directory.mkdir(parents=True, exist_ok=True)

# Database settings
SQLITE_FALLBACK_FILE = DATABASE_DIR / "english_learning_app.db"
DEFAULT_SQLITE_URL = f"sqlite:///{SQLITE_FALLBACK_FILE.as_posix()}"

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL or not DATABASE_URL.strip():
    DATABASE_URL = DEFAULT_SQLITE_URL

DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "3"))

# AI Model & External Service Credentials
API_KEY_GEMINI = os.getenv("API_KEY_GEMINI", "")
HF_TOKEN = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN", "")
HF_CHAT_SPACE_ID = os.getenv("HF_CHAT_SPACE_ID", "DeeplearningVN/VVA")
HF_CHAT_TIMEOUT = float(os.getenv("HF_CHAT_TIMEOUT", "6.0"))

DEFAULT_GEMINI_MODEL = os.getenv("DEFAULT_GEMINI_MODEL", "gemini-2.5-flash")
DEFAULT_YOLO_MODEL = os.getenv("DEFAULT_YOLO_MODEL", "yolo11n.onnx")
YOLO_CPU_THREADS = max(1, int(os.getenv("YOLO_CPU_THREADS", "4")))
PRONUNCIATION_CPU_THREADS = max(1, int(os.getenv("PRONUNCIATION_CPU_THREADS", "2")))
VISION_AGENT_AUTO_ENABLED = os.getenv("VISION_AGENT_AUTO_ENABLED", "").strip().lower() in {
    "1", "true", "yes", "on",
}

# CPU-First Multi-Agent Runtime & Model Configuration
AI_RUNTIME_MODE = os.getenv("AI_RUNTIME_MODE", "local_cpu").strip().lower()
MAX_LOADED_LLMS = max(1, int(os.getenv("MAX_LOADED_LLMS", "1")))
LLM_CPU_THREADS = max(1, int(os.getenv("LLM_CPU_THREADS", "4")))

# VoiceAgent CPU Models (Primary & Fallback)
VOICE_ASR_PRIMARY = os.getenv("VOICE_ASR_PRIMARY", "openpronounce")
VOICE_ASR_FALLBACK = os.getenv("VOICE_ASR_FALLBACK", "faster-whisper")
VOICE_WHISPER_MODEL = os.getenv("VOICE_WHISPER_MODEL", "tiny.en")
VOICE_TTS_PRIMARY = os.getenv("VOICE_TTS_PRIMARY", "piper")
VOICE_TTS_FALLBACK = os.getenv("VOICE_TTS_FALLBACK", "gtts")
PIPER_VOICE_MODEL = os.getenv("PIPER_VOICE_MODEL", "piper/en_US-lessac-medium.onnx")

# TeacherAgent & ChatAgent Local GGUF Models (for upcoming phases)
TEACHER_GGUF_REPO = os.getenv("TEACHER_GGUF_REPO", "Qwen/Qwen2.5-3B-Instruct-GGUF")
TEACHER_GGUF_FILE = os.getenv("TEACHER_GGUF_FILE", "qwen2.5-3b-instruct-q4_k_m.gguf")
TEACHER_FALLBACK_FILE = os.getenv("TEACHER_FALLBACK_FILE", "qwen/qwen2.5-1.5b-instruct-q4_k_m.gguf")
CHAT_GGUF_REPO = os.getenv("CHAT_GGUF_REPO", "bartowski/gemma-2-2b-it-GGUF")
CHAT_GGUF_FILE = os.getenv("CHAT_GGUF_FILE", "gemma-2-2b-it-Q4_K_M.gguf")
CHAT_FALLBACK_FILE = os.getenv("CHAT_FALLBACK_FILE", "qwen2.5-0.5b-instruct-q4_k_m.gguf")
