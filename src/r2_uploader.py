import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

os.environ["AWS_CA_BUNDLE"] = ""
os.environ["REQUESTS_CA_BUNDLE"] = ""

import boto3
import botocore.config
import logging
from pathlib import Path
from typing import Optional

from config import config

logger = logging.getLogger(__name__)


def get_r2_client():
    """Crea cliente S3 compatible con Cloudflare R2"""
    if not config.R2_ENABLED:
        raise RuntimeError("R2 no configurado: faltan variables de entorno")
    return boto3.client(
        "s3",
        endpoint_url="https://" + config.R2_ACCOUNT_ID + ".r2.cloudflarestorage.com",
        aws_access_key_id=config.R2_ACCESS_KEY_ID,
        aws_secret_access_key=config.R2_SECRET_ACCESS_KEY,
        region_name="auto",
        config=botocore.config.Config(signature_version="s3v4", retries={"max_attempts": 3})
    )


def upload_clip_to_r2(local_path, video_id, clip_number):
    """
    Sube un clip a Cloudflare R2 y retorna la URL publica.
    Returns None si falla.
    """
    if not config.R2_ENABLED:
        logger.warning("R2 no habilitado, saltando subida")
        return None

    if not local_path or not os.path.exists(local_path):
        logger.error("No existe el archivo local a subir: {}".format(local_path))
        return None

    try:
        client = get_r2_client()
        filename = Path(local_path).name
        key = "clips/{}/{}".format(video_id, filename)

        logger.info("Subiendo a R2: {} ({:.1f} MB)".format(key, os.path.getsize(local_path) / (1024 * 1024)))
        # R2 no soporta ACLs (el header x-amz-acl devuelve NotImplemented).
        # La exposicion publica se configura en el bucket (r2.dev o dominio propio).
        client.upload_file(
            local_path,
            config.R2_BUCKET_NAME,
            key,
            ExtraArgs={"ContentType": "video/mp4"}
        )

        public_url = "{}/{}".format(config.R2_PUBLIC_URL.rstrip("/"), key)
        logger.info("Subido a R2: {}".format(public_url))
        return public_url

    except Exception as e:
        logger.error("Error subiendo a R2: {}".format(e))
        return None


def delete_clip_from_r2(video_id, filename):
    """Elimina un clip de R2 (opcional, para limpieza)"""
    if not config.R2_ENABLED:
        return False
    try:
        client = get_r2_client()
        key = "clips/{}/{}".format(video_id, Path(filename).name)
        client.delete_object(Bucket=config.R2_BUCKET_NAME, Key=key)
        logger.info("Eliminado de R2: {}".format(key))
        return True
    except Exception as e:
        logger.error("Error eliminando de R2: {}".format(e))
        return False
