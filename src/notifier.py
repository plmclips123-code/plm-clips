import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from typing import Optional

from config import config

logger = logging.getLogger(__name__)


def send_email(subject: str, body: str, is_error: bool = False) -> bool:
    if not config.GMAIL_APP_PASSWORD:
        logger.warning("GMAIL_APP_PASSWORD no configurado, saltando email")
        return False
    try:
        msg = MIMEMultipart()
        msg["From"] = config.EMAIL_FROM
        msg["To"] = config.EMAIL_TO
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain", "utf-8"))
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as server:
            server.starttls()
            server.login(config.EMAIL_FROM, config.GMAIL_APP_PASSWORD)
            server.send_message(msg)
        logger.info("Email enviado: {}".format(subject))
        return True
    except Exception as e:
        logger.error("Error enviando email: {}".format(e))
        return False


def notify_attempt(video_id: str, clip_number: int, clip_name: str, run_type: str) -> bool:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    subject = "[PLM Clips] Iniciando publicacion - Clip {} ({})".format(clip_number, run_type)
    body = ("Se inicio el intento de publicacion del clip.\n\n"
        "Video origen: https://www.youtube.com/watch?v={}\n"
        "Clip numero: {}\n"
        "Clip nombre: {}\n"
        "Horario: {} ({})\n"
        "Hora: {} (America/Argentina/Buenos_Aires)\n\n"
        "Estado: INTENTANDO\n").format(video_id, clip_number, clip_name, run_type, "00:00" if run_type == "midnight" else "12:00", now)
    return send_email(subject, body)


def notify_error(video_id: str, clip_number: int, clip_name: str, stage: str, error: str, run_type: str) -> bool:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    subject = "[PLM Clips] ERROR - Clip {} ({})".format(clip_number, run_type)
    body = ("Ocurrio un error durante el proceso.\n\n"
        "Video origen: https://www.youtube.com/watch?v={}\n"
        "Clip numero: {}\n"
        "Clip nombre: {}\n"
        "Horario: {} ({})\n"
        "Etapa fallida: {}\n"
        "Error: {}\n"
        "Hora: {} (America/Argentina/Buenos_Aires)\n\n"
        "Estado: ERROR\n"
        "Accion: Revisar logs y reintentar manualmente si es necesario.\n").format(video_id, clip_number, clip_name, run_type, "00:00" if run_type == "midnight" else "12:00", stage, error, now)
    return send_email(subject, body, is_error=True)


def notify_success(video_id: str, clip_number: int, clip_name: str, media_id: str, permalink: str, run_type: str) -> bool:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    subject = "[PLM Clips] PUBLICADO - Clip {} ({})".format(clip_number, run_type)
    body = ("El Reel se publico exitosamente en Instagram.\n\n"
        "Video origen: https://www.youtube.com/watch?v={}\n"
        "Clip numero: {}\n"
        "Clip nombre: {}\n"
        "Horario: {} ({})\n"
        "Instagram Media ID: {}\n"
        "Link directo al Reel: {}\n"
        "Hora de publicacion: {} (America/Argentina/Buenos_Aires)\n\n"
        "Estado: PUBLICADO\n"
        "Puedes abrir el link arriba para ver el Reel en Instagram.\n").format(video_id, clip_number, clip_name, run_type, "00:00" if run_type == "midnight" else "12:00", media_id, permalink, now)
    return send_email(subject, body)


def notify_summary(run_type: str, video_id: Optional[str], clips_attempted: int, clips_posted: int, clips_failed: int, error: Optional[str] = None) -> bool:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status = "COMPLETADO" if clips_failed == 0 else "COMPLETADO CON ERRORES"
    subject = "[PLM Clips] Resumen {} - {}".format(run_type.capitalize(), status)
    video_line = "Video: https://www.youtube.com/watch?v={}\n".format(video_id) if video_id else "Video: (ninguno nuevo)\n"
    body = ("Resumen del chequeo {}.\n\n"
        "{}"
        "Clips intentados: {}\n"
        "Clips publicados: {}\n"
        "Clips fallidos: {}\n"
        "Hora: {} (America/Argentina/Buenos_Aires)\n\n"
        "Estado: {}\n").format(run_type, video_line, clips_attempted, clips_posted, clips_failed, now, status)
    if error:
        body += "\nError general: {}\n".format(error)
    return send_email(subject, body, is_error=(clips_failed > 0))
