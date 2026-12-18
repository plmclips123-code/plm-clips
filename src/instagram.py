import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import os
os.environ["REQUESTS_CA_BUNDLE"] = ""
os.environ["SSL_CERT_FILE"] = ""

import requests
import logging
import time
from typing import Optional, Dict

from config import config

logger = logging.getLogger(__name__)


class InstagramAPIError(Exception):
    pass


def _error_details(data: Dict) -> str:
    """Arma un mensaje de error legible con los datos que devuelve la Graph API"""
    err = data.get("error", {})
    msg = err.get("message", "Error desconocido")
    parts = [msg]
    if err.get("code") is not None:
        parts.append("code={}".format(err.get("code")))
    if err.get("error_subcode") is not None:
        parts.append("subcode={}".format(err.get("error_subcode")))
    return " | ".join(parts)


def upload_reel(
    video_path: str,
    caption: str,
    access_token: str,
    user_id: str
) -> Dict:
    """
    Sube un Reel a Instagram usando Graph API.
    Retorna dict con media_id y permalink.
    """
    # 1. Crear contenedor de media
    url = "{}/{}".format(config.IG_GRAPH_URL, user_id) + "/media"
    params = {
        "media_type": "REELS",
        "video_url": video_path,  # Debe ser URL pública accesible
        "caption": caption,
        "access_token": access_token,
    }
    
    logger.info("Creando contenedor de media en Instagram...")
    resp = requests.post(url, data=params, timeout=60, verify=False)
    data = resp.json()
    
    if "id" not in data:
        raise InstagramAPIError("Error creando contenedor: {}".format(_error_details(data)))
    
    container_id = data["id"]
    logger.info("Contenedor creado: {}".format(container_id))
    
    # 2. Polling para esperar a que el video se procese
    status_url = "{}/{}".format(config.IG_GRAPH_URL, container_id)
    status_params = {
        "fields": "status_code,status",
        "access_token": access_token,
    }
    
    for attempt in range(60):  # Max 5 min (60 * 5s)
        time.sleep(5)
        resp = requests.get(status_url, params=status_params, timeout=30, verify=False)
        data = resp.json()
        status = data.get("status_code", "")
        logger.info("Estado procesamiento: {} (intento {}/60)".format(status, attempt + 1))
        
        if status == "FINISHED":
            break
        elif status in ["ERROR", "EXPIRED"]:
            raise InstagramAPIError("Error procesando video: {} ({})".format(status, data.get("status", "")))
    else:
        raise InstagramAPIError("Timeout esperando procesamiento del video")
    
    # 3. Publicar el Reel
    publish_url = "{}/{}".format(config.IG_GRAPH_URL, user_id) + "/media_publish"
    publish_params = {
        "creation_id": container_id,
        "access_token": access_token,
    }
    
    logger.info("Publicando Reel...")
    resp = requests.post(publish_url, data=publish_params, timeout=60, verify=False)
    data = resp.json()
    
    if "id" not in data:
        raise InstagramAPIError("Error publicando: {}".format(_error_details(data)))
    
    media_id = data["id"]
    
    # 4. Obtener permalink
    permalink_url = "{}/{}".format(config.IG_GRAPH_URL, media_id)
    permalink_params = {
        "fields": "permalink",
        "access_token": access_token,
    }
    resp = requests.get(permalink_url, params=permalink_params, timeout=30, verify=False)
    data = resp.json()
    permalink = data.get("permalink", "")
    
    logger.info("Reel publicado! ID: {}, URL: {}".format(media_id, permalink))
    return {"media_id": media_id, "permalink": permalink}


def upload_reel_from_local(
    video_path: str,
    caption: str,
    access_token: str,
    user_id: str
) -> Dict:
    """
    NOTA: Graph API requiere que el video esté en una URL pública (HTTPS).
    Esta versión asume que ya tienes el archivo subido a algún hosting público
    (ej. tu propio servidor, Cloudflare R2, AWS S3, etc.) y pasas la URL.
    
    Para uso local, necesitas un servidor web que sirva el archivo.
    """
    # Esta es la versión que usa URL directa
    return upload_reel(video_path, caption, access_token, user_id)
