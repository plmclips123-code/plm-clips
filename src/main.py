import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from config import config
from state import init_db, save_video, save_clips, get_pending_clips, update_clip_status, increment_clip_attempt, log_run_start, log_run_finish, get_latest_video
from youtube import get_latest_video as yt_get_latest_video, VideoInfo
from clipper import generate_clips
from clipper import delete_full_video, delete_local_clip
from instagram import upload_reel, InstagramAPIError
from notifier import notify_attempt, notify_error, notify_success, notify_summary
from r2_uploader import upload_clip_to_r2, delete_clip_from_r2

# Configurar logging
config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
    handlers=[
        logging.FileHandler(config.LOGS_DIR / 'plm_clips.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


TZ = ZoneInfo(config.TIMEZONE)


def run_check(run_type):
    run_id = log_run_start(run_type)
    clips_attempted = 0
    clips_posted = 0
    clips_failed = 0
    error_msg = None
    video_id_used = None

    try:
        logger.info('=' * 60)
        logger.info('INICIO CHEQUEO {} - {}'.format(run_type.upper(), datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')))
        logger.info('=' * 60)

        video_info = yt_get_latest_video()
        if not video_info:
            logger.warning('No hay video nuevo valido')
            notify_summary(run_type, None, 0, 0, 0, 'No hay video nuevo valido en el canal')
            log_run_finish(run_id, 0, 0, 0, 'No hay video nuevo valido')
            return {'status': 'no_video', 'clips_posted': 0}

        video_id_used = video_info.video_id
        logger.info('Video candidato: {} - {} ({}s)'.format(video_info.video_id, video_info.title, video_info.duration_sec))

        existing_video = get_latest_video()
        is_new_video = not existing_video or existing_video['video_id'] != video_info.video_id

        if is_new_video:
            logger.info('Video NUEVO detectado: {}'.format(video_info.video_id))
            clips = generate_clips(video_info.video_id, video_info.url, video_info.duration_sec)
            full_path = clips[0]['file_path'].replace('_clip_01.mp4', '_full.mp4')
            save_video(video_info.video_id, video_info.title, video_info.duration_sec, full_path)
            # Subir TODOS los clips a R2 ahora: el runner de GitHub es efimero y en el
            # proximo chequeo (12h despues) los clips ya no existen en disco local.
            for c in clips:
                url = upload_clip_to_r2(c['file_path'], video_info.video_id, c['clip_number'])
                if not url:
                    raise RuntimeError('No se pudo subir el clip {} a R2'.format(c['clip_number']))
                c['r2_url'] = url
            save_clips(video_info.video_id, clips)
            delete_full_video(video_info.video_id)
            # Obtener clips con IDs de la BD
            pending = get_pending_clips(video_info.video_id, limit=2)
        else:
            logger.info('Video YA EXISTE en BD: {}'.format(video_info.video_id))
            pending_clips_db = get_pending_clips(video_info.video_id, limit=2)
            if not pending_clips_db:
                logger.info('No hay clips pendientes para este video')
                notify_summary(run_type, video_info.video_id, 0, 0, 0, 'No hay clips pendientes para video existente')
                log_run_finish(run_id, 0, 0, 0, 'No hay clips pendientes')
                return {'status': 'no_pending', 'clips_posted': 0}
            pending = pending_clips_db

        logger.info('Clips a publicar en este chequeo: {}'.format([c['clip_number'] for c in pending]))

        for clip in pending:
            clips_attempted += 1
            notify_attempt(video_info.video_id, clip['clip_number'], clip['clip_name'], run_type)
            update_clip_status(clip['id'], 'uploading')
            increment_clip_attempt(clip['id'])

            try:
                caption = '{} {}'.format(video_info.title[:100], config.HASHTAGS)
                public_url = clip.get('r2_url')
                if not public_url:
                    # Compatibilidad con clips viejos guardados sin URL de R2
                    local_path = clip.get('file_path')
                    if not local_path or not os.path.exists(local_path):
                        raise InstagramAPIError('El clip no tiene URL en R2 y no existe el archivo local')
                    logger.info('Clip sin URL en R2, subiendo desde archivo local...')
                    public_url = upload_clip_to_r2(local_path, video_info.video_id, clip['clip_number'])
                    if not public_url:
                        raise InstagramAPIError('No se pudo subir clip a R2')
                logger.info('Publicando Reel en Instagram...')
                result = upload_reel(public_url, caption, config.IG_ACCESS_TOKEN, config.IG_USER_ID)
                media_id = result['media_id']
                permalink = result['permalink']
                update_clip_status(clip['id'], 'posted', instagram_media_id=media_id, instagram_permalink=permalink)
                clips_posted += 1
                notify_success(video_info.video_id, clip['clip_number'], clip['clip_name'], media_id, permalink, run_type)
                logger.info('Clip {} PUBLICADO: {}'.format(clip['clip_number'], permalink))
                # Limpiar SOLO el clip publicado (los clips pendientes se necesitan en el proximo chequeo)
                delete_local_clip(clip.get('file_path'))
                delete_clip_from_r2(video_info.video_id, clip.get('file_path') or '')
            except InstagramAPIError as e:
                clips_failed += 1
                error_str = str(e)
                update_clip_status(clip['id'], 'failed', error_message=error_str)
                notify_error(video_info.video_id, clip['clip_number'], clip['clip_name'], 'instagram_upload', error_str, run_type)
                logger.error('Clip {} FALLO: {}'.format(clip['clip_number'], error_str))
            except Exception as e:
                clips_failed += 1
                error_str = str(e)
                update_clip_status(clip['id'], 'failed', error_message=error_str)
                notify_error(video_info.video_id, clip['clip_number'], clip['clip_name'], 'unexpected', error_str, run_type)
                logger.exception('Error inesperado en clip {}'.format(clip['clip_number']))

        notify_summary(run_type, video_id_used, clips_attempted, clips_posted, clips_failed)
        log_run_finish(run_id, clips_attempted, clips_posted, clips_failed)
        logger.info('CHEQUEO {} FINALIZADO: {} intentados, {} publicados, {} fallidos'.format(run_type.upper(), clips_attempted, clips_posted, clips_failed))
        return {'status': 'ok' if clips_failed == 0 else 'partial', 'video_id': video_id_used, 'clips_attempted': clips_attempted, 'clips_posted': clips_posted, 'clips_failed': clips_failed}

    except Exception as e:
        error_str = str(e)
        logger.exception('Error fatal en chequeo {}'.format(run_type))
        notify_summary(run_type, video_id_used, clips_attempted, clips_posted, clips_failed, error_str)
        log_run_finish(run_id, clips_attempted, clips_posted, clips_failed, error_str)
        return {'status': 'error', 'error': error_str}


def run_midnight():
    return run_check('midnight')


def run_noon():
    return run_check('noon')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'test':
        logger.info('MODO TEST - Solo generando clips, sin subir')
        init_db()
        video_info = yt_get_latest_video()
        if video_info:
            clips = generate_clips(video_info.video_id, video_info.url, video_info.duration_sec)
            logger.info('TEST OK: Generados {} clips'.format(len(clips)))
        else:
            logger.error('TEST FALLO: No hay video')
        sys.exit(0)
    errors = config.validate()
    if errors:
        logger.error('CONFIGURACION INCOMPLETA:')
        for e in errors:
            logger.error('  - {}'.format(e))
        sys.exit(1)
    init_db()
    if len(sys.argv) > 1:
        if sys.argv[1] == 'midnight':
            run_midnight()
        elif sys.argv[1] == 'noon':
            run_noon()
        else:
            logger.error('Uso: python -m src.main [midnight|noon|test]')
            sys.exit(1)
    else:
        logger.error('Uso: python -m src.main [midnight|noon|test]')
        sys.exit(1)
    sys.exit(0)
