import os
import shutil
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')


class Config:

    IG_ACCESS_TOKEN: str = os.getenv('IG_ACCESS_TOKEN', '')
    IG_USER_ID: str = os.getenv('IG_USER_ID', '')
    IG_GRAPH_URL: str = 'https://graph.facebook.com/v20.0'
    GMAIL_APP_PASSWORD: str = os.getenv('GMAIL_APP_PASSWORD', '')
    EMAIL_FROM: str = 'albertalsegundo@gmail.com'
    EMAIL_TO: str = os.getenv('EMAIL_TO', 'albertalsegundo@gmail.com')
    SMTP_HOST: str = 'smtp.gmail.com'
    SMTP_PORT: int = 587
    YOUTUBE_CHANNEL_ID: str = 'UCulzKEqyE73gXCUqTimbP4A'
    YOUTUBE_CHANNEL_URL: str = 'https://www.youtube.com/@ParenLaMano/videos'
    MIN_VIDEO_DURATION_SEC: int = 180
    CLIP_DURATION_SEC: int = 60
    CLIP_START_OFFSET_SEC: int = 120
    MAX_CLIPS_PER_VIDEO: int = 4
    TARGET_WIDTH: int = 1080
    TARGET_HEIGHT: int = 1920
    CRF: int = 23
    PRESET: str = 'fast'
    CLIPS_DIR: Path = BASE_DIR / 'clips'
    LOGS_DIR: Path = BASE_DIR / 'logs'
    STATE_DB: Path = BASE_DIR / 'state.db'
    FFMPEG_PATH: str = os.getenv('FFMPEG_PATH', r'C:\ffmpeg-bin\ffmpeg-master-latest-win64-gpl\bin\ffmpeg.exe')
    FFPROBE_PATH: str = os.getenv('FFPROBE_PATH', r'C:\ffmpeg-bin\ffmpeg-master-latest-win64-gpl\bin\ffprobe.exe')
    HASHTAGS: str = '#viral #plm #parenlamano'
    TIMEZONE: str = 'America/Argentina/Buenos_Aires'
    R2_ACCOUNT_ID: str = os.getenv('R2_ACCOUNT_ID', '')
    R2_ACCESS_KEY_ID: str = os.getenv('R2_ACCESS_KEY_ID', '')
    R2_SECRET_ACCESS_KEY: str = os.getenv('R2_SECRET_ACCESS_KEY', '')
    R2_BUCKET_NAME: str = os.getenv('R2_BUCKET_NAME', '')
    R2_PUBLIC_URL: str = os.getenv('R2_PUBLIC_URL', '')
    R2_ENABLED: bool = bool(R2_ACCOUNT_ID and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_BUCKET_NAME and R2_PUBLIC_URL)

    # Turso (libSQL) - para GitHub Actions
    TURSO_DATABASE_URL: str = os.getenv('TURSO_DATABASE_URL', '')
    TURSO_AUTH_TOKEN: str = os.getenv('TURSO_AUTH_TOKEN', '')
    TURSO_ENABLED: bool = bool(TURSO_DATABASE_URL and TURSO_AUTH_TOKEN)

    # Cookies de YouTube (opcional, requerido en GitHub Actions para evitar el bot check)
    YOUTUBE_COOKIES: str = os.getenv('YOUTUBE_COOKIES', '')

    # Detectar si estamos en GitHub Actions
    GITHUB_ACTIONS: bool = os.getenv('GITHUB_ACTIONS', 'false').lower() == 'true'

    @classmethod
    def validate(cls):
        errors = []
        if not cls.IG_ACCESS_TOKEN: errors.append('IG_ACCESS_TOKEN no configurado')
        if not cls.IG_USER_ID: errors.append('IG_USER_ID no configurado')
        if not cls.GMAIL_APP_PASSWORD: errors.append('GMAIL_APP_PASSWORD no configurado')
        # En GitHub Actions, FFmpeg viene preinstalado
        if not cls.GITHUB_ACTIONS:
            if not cls.FFMPEG_PATH or not os.path.exists(cls.FFMPEG_PATH): errors.append('FFmpeg no encontrado en ' + cls.FFMPEG_PATH)
            if not cls.FFPROBE_PATH or not os.path.exists(cls.FFPROBE_PATH): errors.append('FFprobe no encontrado en ' + cls.FFPROBE_PATH)
        # En GitHub Actions el runner es efimero: Turso y R2 son obligatorios
        if cls.GITHUB_ACTIONS:
            if not shutil.which('ffmpeg'):
                errors.append('ffmpeg no encontrado en el runner')
            if not shutil.which('ffprobe'):
                errors.append('ffprobe no encontrado en el runner')
            if not cls.TURSO_ENABLED:
                errors.append('TURSO_DATABASE_URL y TURSO_AUTH_TOKEN son obligatorios en GitHub Actions')
            if not cls.R2_ENABLED:
                errors.append('Variables R2_* son obligatorias en GitHub Actions')
        return errors


config = Config()
