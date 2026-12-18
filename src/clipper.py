import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import os
import tempfile
import subprocess
import json
import logging
import yt_dlp
from pathlib import Path
from typing import List, Dict, Optional
from dataclasses import dataclass

from config import config

logger = logging.getLogger(__name__)


@dataclass
class ClipPlan:
    clip_number: int
    clip_name: str
    start_sec: float
    end_sec: float


def calculate_clip_points(duration: float) -> List[ClipPlan]:
    clips = []
    clip_dur = config.CLIP_DURATION_SEC
    start1 = config.CLIP_START_OFFSET_SEC
    end1 = min(start1 + clip_dur, duration)
    if end1 - start1 >= 15:
        clips.append(ClipPlan(1, "clip_01", start1, end1))
    for i, pct in enumerate([0.25, 0.50, 0.75], start=2):
        start = duration * pct
        end = min(start + clip_dur, duration)
        if end - start >= 15:
            clips.append(ClipPlan(i, "clip_{:02d}".format(i), start, end))
    return clips


def download_video(video_id: str, url: str) -> Optional[str]:
    config.CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    output_template = str(config.CLIPS_DIR / "{}_full.%(ext)s".format(video_id))
    ydl_opts = {
        "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "outtmpl": output_template,
        "merge_output_format": "mp4",
        "quiet": False,
        "nocheckcertificate": True,
        "extract_flat": False,
    }
    # DEBUG: check if env var exists
    youtube_cookies = os.environ.get("YOUTUBE_COOKIES")
    logger.info("YOUTUBE_COOKIES env var: %s", "SET (len=%d)" % len(youtube_cookies) if youtube_cookies else "NOT SET")
    # Use YouTube cookies from GitHub secret if available
    cookies_file = None
    if youtube_cookies:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as tf:
            tf.write(youtube_cookies)
            cookies_file = tf.name
        ydl_opts["cookiefile"] = cookies_file
        logger.info("Usando cookies de YouTube desde variable de entorno")
    logger.info("Descargando video {}...".format(video_id))
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
    except Exception as e:
        logger.error("Error descargando video: {}".format(e))
        return None
    finally:
        if youtube_cookies and cookies_file:
            try:
                os.unlink(cookies_file)
            except:
                pass
    for f in config.CLIPS_DIR.glob("{}_full.*".format(video_id)):
        if f.suffix in [".mp4", ".mkv", ".webm", ".mov"]:
            logger.info("Video descargado: {}".format(f))
            return str(f)
    logger.error("No se encontro el video descargado")
    return None


def get_video_duration(video_path: str) -> float:
    cmd = [get_ffprobe_path(), "-v", "quiet", "-print_format", "json", "-show_format", video_path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("ffprobe fallo: {}".format(result.stderr))
    info = json.loads(result.stdout)
    return float(info["format"]["duration"])


def create_vertical_clip(input_path: str, output_path: str, start_sec: float, end_sec: float) -> bool:
    duration = end_sec - start_sec
    vf = ("crop=ih*9/16:ih:(iw-ih*9/16)/2:0,"
          "scale={}:{}:force_original_aspect_ratio=decrease,"
          "pad={}:{}: (ow-iw)/2:(oh-ih)/2:black".format(config.TARGET_WIDTH, config.TARGET_HEIGHT, config.TARGET_WIDTH, config.TARGET_HEIGHT))
    cmd = [get_ffmpeg_path(), "-y", "-ss", str(start_sec), "-t", str(duration), "-i", input_path,
           "-vf", vf, "-c:v", "libx264", "-preset", config.PRESET, "-crf", str(config.CRF),
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", output_path]
    logger.info("Creando clip {}: {:.1f}s - {:.1f}s".format(Path(output_path).name, start_sec, end_sec))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        size_mb = os.path.getsize(output_path) / (1024 * 1024)
        logger.info("  OK: {} ({:.1f} MB)".format(output_path, size_mb))
        return True
    else:
        logger.error("  ERROR ffmpeg: {}".format(result.stderr[:500]))
        return False


def generate_clips(video_id: str, video_url: str, duration: float) -> List[Dict]:
    full_video_path = download_video(video_id, video_url)
    if not full_video_path:
        raise RuntimeError("Fallo la descarga del video")
    clip_plans = calculate_clip_points(duration)
    if not clip_plans:
        raise RuntimeError("No se pudieron calcular clips validos para esta duracion")
    clips_info = []
    for plan in clip_plans:
        output_path = str(config.CLIPS_DIR / "{}_{}.mp4".format(video_id, plan.clip_name))
        success = create_vertical_clip(full_video_path, output_path, plan.start_sec, plan.end_sec)
        if success:
            size_mb = os.path.getsize(output_path) / (1024 * 1024)
            clips_info.append({
                "clip_number": plan.clip_number,
                "clip_name": plan.clip_name,
                "start_sec": plan.start_sec,
                "end_sec": plan.end_sec,
                "file_path": output_path,
                "file_size_mb": round(size_mb, 1)
            })
        else:
            logger.error("Fallo la creacion del clip {}".format(plan.clip_number))
    if not clips_info:
        raise RuntimeError("No se genero ningun clip valido")
    logger.info("Generados {} clips para {}".format(len(clips_info), video_id))
    return clips_info


def get_ffmpeg_path() -> str:
    if config.GITHUB_ACTIONS:
        return "ffmpeg"
    return config.FFMPEG_PATH


def get_ffprobe_path() -> str:
    if config.GITHUB_ACTIONS:
        return "ffprobe"
    return config.FFPROBE_PATH


def cleanup_local_files(video_id: str) -> int:
    deleted = 0
    clips_dir = config.CLIPS_DIR
    for pattern in ["{}_full.*".format(video_id), "{}_clip_*.mp4".format(video_id)]:
        for f in clips_dir.glob(pattern):
            try:
                f.unlink()
                logger.info("Eliminado archivo local: {}".format(f))
                deleted += 1
            except Exception as e:
                logger.warning("No se pudo eliminar {}: {}".format(f, e))
    return deleted