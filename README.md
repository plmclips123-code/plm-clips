# PLM Clips - Generador automático de Reels para Instagram

Sistema 100% automático que:
1. **Busca** el video más reciente del canal YouTube "Paren la Mano" (UCulzKEqyE73gXCUqTimbP4A)
2. **Descarga** el video completo con yt-dlp
3. **Analiza** y **recorta** 4 clips verticales 9:16 (1080x1920, 60s) en posiciones estratégicas
4. **Sube** los clips a Cloudflare R2 (URL pública HTTPS)
5. **Publica** como Reels en Instagram @plmclips123 vía Graph API oficial
6. **Notifica** por email en cada etapa: INTENTO → PUBLICADO (con link directo) / ERROR
7. **Persiste** estado en Turso (libSQL) para evitar duplicados entre ejecuciones

**Costo: USD 0** — GitHub Actions (gratis repos públicos) + Cloudflare R2 (10GB gratis) + Turso (9GB gratis) + Instagram Graph API (gratis)

---

## ⏰ Horarios automáticos (zona America/Argentina/Buenos_Aires)

| Chequeo | Hora local | UTC (GitHub Actions) | Qué hace |
|---------|------------|----------------------|----------|
| **Midnight** | 00:00 | 03:00 | Clips 1 y 2 del video más reciente |
| **Noon** | 12:00 | 15:00 | Clips 3 y 4 del mismo video (o 1 y 2 si hay video nuevo) |

**Total: 4 Reels/día** — Si no hay video nuevo a las 12:00, continua con el video de medianoche.

---

## 🎯 Lógica de clips (sin solapamiento)

Para un video de duración `D` segundos:

| Clip | Inicio | Fin | Justificación |
|------|--------|-----|---------------|
| 1 | 2:00 (120s) | 3:00 | Skip intro, primer tema desarrollado |
| 2 | 25% × D | +60s | Primer tercio de contenido sustancial |
| 3 | 50% × D | +60s | Mitad del video, suele haber giro/tema central |
| 4 | 75% × D | +60s | Último tercio, conclusiones/remate |

**Regla:** Solo se crea clip si dura ≥15s. Nunca se repite ni solapa fragmento ya publicado.

---

## 📧 Emails que vas a recibir

| Tipo | Asunto | Cuándo |
|------|--------|--------|
| **INTENTO** | `[PLM Clips] Iniciando publicacion - Clip X (midnight/noon)` | Al empezar a procesar cada clip |
| **PUBLICADO ✅** | `[PLM Clips] PUBLICADO - Clip X (midnight/noon)` | **Con link directo al Reel** |
| **ERROR ❌** | `[PLM Clips] ERROR - Clip X (midnight/noon)` | Etapa fallida + detalle + acción |
| **RESUMEN** | `[PLM Clips] Resumen Midnight/Noon - COMPLETADO` | Fin de cada chequeo (2 clips) |

---

## 🚀 Deploy paso a paso (solo una vez)

### 1. Cuenta Turso (base de datos persistente)
```bash
# En https://turso.tech
# 1. Sign up / Login
# 2. Create database: nombre "plm-clips", región más cercana
# 3. Click en la DB → "Show connection details"
# 4. Copiar: TURSO_DATABASE_URL (libsql://...) y TURSO_AUTH_TOKEN (eyJ...)
```

### 2. Repo GitHub público
```bash
cd C:\ffmpeg-bin\plm_clips
git init
git add .
git commit -m "PLM Clips: automated reels generator"
git branch -M main
git remote add origin https://github.com/TU-USUARIO/plm-clips.git
git push -u origin main
```

### 3. Secrets en GitHub (Settings → Secrets → Actions → New repository secret)

| Secret | Valor |
|--------|-------|
| `IG_ACCESS_TOKEN` | `EAAaAEORLbOsBTFiUvy8e5ZBnNNW7ZAfverp4EwZA1yOZBlZADdzkLiSZBYOGEOkRQ11UQVzUf2qJ786FZAxs3zUivGd89OOE2n9q2LAalAtZAPIuMM4oWRX0vh6YhtfYG7cdcWRuvGZBdGZAMbNcyaHatvO2IFlDY9B4e6MsZA84oAToFWCT5XuYlw8F2XXja9sUmVRT4aGZBwBVetMZCrmy3l0Wsn8OuxwJba5uqu99gtlkBYhWhZAiu9MAZDZD` |
| `IG_USER_ID` | `17841453285360083` |
| `GMAIL_APP_PASSWORD` | `qdob kdmz yyix upkc` |
| `EMAIL_TO` | `albertalsegundo@gmail.com` |
| `R2_ACCOUNT_ID` | `b9d5c8573a1f7050f590f75dc9cb2e5d` |
| `R2_ACCESS_KEY_ID` | `b4533f811324bdad8315e3b9912fe27b` |
| `R2_SECRET_ACCESS_KEY` | `9647e53e22143118d2fcb797c72ee724880e37e86e59a3ce3270d6f368af2a30` |
| `R2_BUCKET_NAME` | `plm-clips` |
| `R2_PUBLIC_URL` | `https://pub-87ef4f05a02a4de98c10f2713f4db265.r2.dev` |
| `TURSO_DATABASE_URL` | *(de Turso, libsql://...)* |
| `TURSO_AUTH_TOKEN` | *(de Turso, eyJ...)* |

> `EMAIL_FROM` está hardcodeado en `config.py` como `albertalsegundo@gmail.com`

### 4. Verificar que corra
- Ir a pestaña **Actions** en tu repo
- Ver el workflow "PLM Clips - Automated Reels"
- Click "Run workflow" → elegir "midnight" → **Run workflow**
- Ver logs en vivo (2-5 min)
- Revisar emails: INTENTO → PUBLICADO con link al Reel

---

## 🧪 Test local (sin publicar)
```bash
cd C:\ffmpeg-bin\plm_clips
pip install -r requirements.txt
python -m src.main test
```
Genera 4 clips en `clips/` y muestra logs. **No sube a Instagram ni R2.**

---

## 📂 Estructura del proyecto
```
plm_clips/
├── .github/workflows/plm-clips.yml   # GitHub Actions (2 cron jobs)
├── src/
│   ├── config.py         # Config + validación + detección GITHUB_ACTIONS
│   ├── state.py          # SQLite local + Turso (libSQL) dual
│   ├── youtube.py        # yt-dlp: busca video válido del canal
│   ├── clipper.py        # Descarga + ffmpeg: recorta 9:16 (60s c/u)
│   ├── r2_uploader.py    # Sube a Cloudflare R2 → URL pública
│   ├── instagram.py      # Graph API: contenedor → polling → publish → permalink
│   ├── notifier.py       # Gmail SMTP: 4 tipos de email
│   ├── main.py           # Orquestador: run_check(midnight|noon)
│   └── __init__.py
├── requirements.txt
├── .env                  # Solo local (NO se sube a GitHub)
├── clips/                # Temp (se borra solo en GitHub Actions)
└── logs/                 # Logs locales
```

---

## 🔧 Mantenimiento

### Ver estado en BD
```bash
# Local (SQLite)
sqlite3 state.db "SELECT * FROM videos;"
sqlite3 state.db "SELECT video_id, clip_number, status, instagram_permalink FROM clips;"

# Turso (remoto)
turso db shell plm-clips "SELECT * FROM videos;"
```

### Forzar re-ejecución manual
GitHub Actions → PLM Clips - Automated Reels → Run workflow → midnight/noon

### Logs
- GitHub Actions: pestaña Actions → click en run → ver logs
- Local: `logs/plm_clips.log`

### Rotar token Instagram (expira 60 días)
1. Meta Developer → App → Basic Display → Generate new token
2. Actualizar secret `IG_ACCESS_TOKEN` en GitHub

---

## ⚠️ Límites gratis (no te pases)

| Servicio | Límite gratis | Qué pasa si te pasas |
|----------|---------------|----------------------|
| GitHub Actions | 2000 min/mes (repo público) | Se pausa hasta mes siguiente |
| Cloudflare R2 | 10 GB almacenamiento, 10M req/mes | Cobro por exceso (~$0.015/GB) |
| Turso | 9 GB, 1B reads, 10M writes/mes | Cobro por exceso |
| Instagram Graph API | 200 publicaciones/día/usuario | Error 429 rate limit |
| Gmail SMTP | ~500 emails/día | Error temporal |

**Con 4 Reels/día = 120/mes → bien dentro de todos los límites.**

---

## 🛠 Troubleshooting rápido

| Error | Causa | Solución |
|-------|-------|----------|
| `ffmpeg not found` | Solo pasa en local | Instalar ffmpeg y poner ruta en `.env` |
| `Turso connection failed` | Credenciales mal copiadas | Revisar `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN` |
| `R2 upload failed` | Bucket no público / CORS | En R2: Settings → CORS → Allow * |
| `Instagram token expired` | Token > 60 días | Generar nuevo en Meta Developer |
| `No video found` | Canal sin videos >3min | Esperar nuevo video o ver logs |
| `SSL cert error` | Python requests | Ya fix: `verify=False` en instagram.py / r2_uploader.py |

---

## 📄 Licencia
Uso personal para @plmclips123. Código adaptado de componentes open source (yt-dlp, ffmpeg, libsql-client, boto3, requests).
