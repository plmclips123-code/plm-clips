import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import yt_dlp
import logging
from typing import Optional, List, Dict
from dataclasses import dataclass

from config import config

logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    video_id: str
    title: str
    duration_sec: int
    url: str
    is_live: bool = False


def get_latest_video() -> Optional[VideoInfo]:
    """
    Obtiene el video público y finalizado más reciente del canal.
    Ignora directos activos y videos de 3 minutos o menos.
    """
    ydl_opts = {
        "extract_flat": True,
        "quiet": True,
        "skip_download": True,
        "nocheckcertificate": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            result = ydl.extract_info(config.YOUTUBE_CHANNEL_URL, download=False)
            
            if not result or "entries" not in result:
                logger.warning("No se encontraron videos en el canal")
                return None

            for entry in result["entries"]:
                if not entry:
                    continue
                    
                video_id = entry.get("id")
                title = entry.get("title", "")
                duration = entry.get("duration", 0)
                is_live = entry.get("is_live", False) or entry.get("live_status") == "is_live"
                
                if not video_id:
                    continue
                    
                if is_live:
                    logger.info(f"Saltando video en vivo: {video_id} - {title}")
                    continue
                    
                if duration and duration < config.MIN_VIDEO_DURATION_SEC:
                    logger.info(f"Saltando video corto ({duration}s): {video_id} - {title}")
                    continue

                logger.info(f"Video seleccionado: {video_id} - {title} ({duration}s)")
                return VideoInfo(
                    video_id=video_id,
                    title=title,
                    duration_sec=duration,
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    is_live=is_live
                )
                
            logger.warning("No hay videos válidos en el canal")
            return None
            
    except Exception as e:
        logger.error(f"Error obteniendo videos del canal: {e}")
        raise


def get_video_full_info(video_id: str) -> Optional[Dict]:
    """Obtiene info completa del video (descripción, thumbnails, etc.)"""
    ydl_opts = {
        "quiet": True,
        "skip_download": True,
        "nocheckcertificate": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            return ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    except Exception as e:
        logger.error(f"Error obteniendo info completa de {video_id}: {e}")
        return None
