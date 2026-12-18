# PLM Clips - Generador automático de Reels para Instagram

Sistema 100% automático que:
1. **Busca** el video más reciente del canal YouTube "Paren la Mano" (UCulzKEqyE73gXCUqTimbP4A)
2. **Descarga** el video completo con yt-dlp (con cookies de YouTube)
3. **Analiza** y **recorta** hasta 4 clips verticales 9:16 (1080x1920, 60s) sin solaparse
4. **Sube** TODOS los clips a Cloudflare R2 (URL pública HTTPS) al momento de generarlos
5. **Publica** como Reels en Instagram vía Graph API oficial: 2 clips a las 00:00 y 2 clips a las 12:00 (hora Argentina)
6. **Notifica** por email en cada etapa: INTENTO → PUBLICADO (con link directo) / ERROR
7. **Persiste** estado en Turso (SQL over HTTP) para evitar duplicados entre ejecuciones

**Costo: USD 0** — GitHub Actions (gratis en repos públicos) + Cloudflare R2 (10GB gratis) + Turso (gratis) + Instagram Graph API (gratis)

---

## ⏰ Horarios automáticos (zona America/Argentina/Buenos_Aires)

| Chequeo | Hora local | UTC (GitHub Actions) | Qué hace |
|---------|------------|----------------------|----------|
| **Midnight** | 00:00 | 03:00 | Clips 1 y 2 del video más reciente |
| **Noon** | 12:00 | 15:00 | Clips 3 y 4 del mismo video (o 1 y 2 si hay video nuevo) |

**Total: 4 Reels/día**. Si un clip falla, se reintenta en el próximo chequeo (hasta 3 intentos).

---

## 🎯 Lógica de clips (sin solapamiento)

Para un video de duración `D` segundos:

| Clip | Inicio | Fin |
|------|--------|-----|
| 1 | 2:00 (120s) | +60s |
| 2 | 25% × D | +60s |
| 3 | 50% × D | +60s |
| 4 | 75% × D | +60s |

**Regla:** Solo se crea clip si dura ≥15s. Si un candidato se solapa con otro clip, se descarta.

---

## 📧 Emails que vas a recibir

| Tipo | Asunto | Cuándo |
|------|--------|--------|
| **INTENTO** | `[PLM Clips] Iniciando publicacion - Clip X (midnight/noon)` | Al empezar a procesar cada clip |
| **PUBLICADO ✅** | `[PLM Clips] PUBLICADO - Clip X (midnight/noon)` | **Con link directo al Reel** |
| **ERROR ❌** | `[PLM Clips] ERROR - Clip X (midnight/noon)` | Etapa fallida + detalle |
| **RESUMEN** | `[PLM Clips] Resumen Midnight/Noon - COMPLETADO` | Fin de cada chequeo |

---

## 🔑 Secrets en GitHub (Settings → Secrets → Actions)

| Secret | Valor |
|--------|-------|
| `IG_ACCESS_TOKEN` | Token de larga duración de la Graph API de Meta |
| `IG_USER_ID` | ID de la cuenta de Instagram Business |
| `GMAIL_APP_PASSWORD` | Contraseña de aplicación de Gmail (16 caracteres) |
| `EMAIL_TO` | Email que recibe las notificaciones |
| `R2_ACCOUNT_ID` | Account ID de Cloudflare |
| `R2_ACCESS_KEY_ID` | Access Key de R2 |
| `R2_SECRET_ACCESS_KEY` | Secret Key de R2 |
| `R2_BUCKET_NAME` | Nombre del bucket (ej. `plm-clips`) |
| `R2_PUBLIC_URL` | URL pública del bucket (`https://pub-....r2.dev`) |
| `TURSO_DATABASE_URL` | URL de Turso (`libsql://...`) |
| `TURSO_AUTH_TOKEN` | Token de Turso |
| `YOUTUBE_COOKIES` | Cookies de YouTube en formato Netscape (exportadas de un navegador logueado en YouTube) |

> ⚠️ **Nunca pongas valores reales de secrets en este README ni en el código.** Este repo es público.

### Cómo obtener YOUTUBE_COOKIES
1. Instalá una extensión de navegador que exporte cookies en formato Netscape (por ejemplo "Get cookies.txt LOCALLY").
2. Entrá a YouTube con tu cuenta y exportá las cookies de `youtube.com`.
3. Pegá el contenido completo del archivo `.txt` como valor del secret `YOUTUBE_COOKIES`.

El sistema acepta varios formatos y los convierte solo: archivo Netscape (con o sin cabecera), JSON exportado por extensiones (Cookie-Editor, Playwright), cabecera `Cookie: nombre=valor; ...`, o base64 de cualquiera de esos.

Sin cookies, GitHub Actions recibe `Sign in to confirm you're not a bot` / HTTP 429 de YouTube.

---

## 🚀 Deploy

```bash
git clone https://github.com/plmclips123-code/plm-clips.git
cd plm-clips
# configurar los secrets en GitHub (tabla de arriba)
```

Luego en GitHub → pestaña **Actions** → workflow "PLM Clips - Automated Reels" → **Run workflow** → elegir `midnight` o `noon`.

### Requisitos de infraestructura
- **R2:** el bucket debe tener acceso público habilitado (r2.dev o dominio propio) y CORS permitido.
- **Turso:** base de datos creada; las tablas se crean solas en la primera corrida.
- **Instagram:** cuenta Business vinculada a una página de Facebook, token vigente (se renueva en Meta Developer).

---

## 🧪 Test local (sin publicar)

```bash
pip install -r requirements.txt
python -m src.main test
```
Genera los clips en `clips/` y muestra logs. **No sube a Instagram ni R2.**

---

## 📂 Estructura del proyecto
```
plm-clips/
├── .github/workflows/plm-clips.yml   # GitHub Actions (2 cron jobs)
├── src/
│   ├── config.py         # Config + validación + detección GITHUB_ACTIONS
│   ├── state.py          # Turso (HTTP /v2/pipeline) + SQLite local
│   ├── youtube.py        # yt-dlp: busca video válido del canal
│   ├── clipper.py        # Descarga + ffmpeg: recorta 9:16 (60s c/u)
│   ├── r2_uploader.py    # Sube a Cloudflare R2 → URL pública
│   ├── instagram.py      # Graph API: contenedor → polling → publish → permalink
│   ├── notifier.py       # Gmail SMTP: 4 tipos de email
│   └── main.py           # Orquestador: run_check(midnight|noon)
├── requirements.txt
└── .env.example
```

---

## 🔧 Mantenimiento

### Ver estado en BD (Turso)
```bash
turso db shell plm-clips "SELECT * FROM videos;"
turso db shell plm-clips "SELECT video_id, clip_number, status, attempt_count, instagram_permalink FROM clips;"
```

### Forzar re-ejecución manual
GitHub Actions → PLM Clips - Automated Reels → Run workflow → midnight/noon

### Rotar token Instagram (expira ~60 días)
1. Meta Developer → App → generar nuevo token
2. Actualizar el secret `IG_ACCESS_TOKEN` en GitHub

---

## 🛠 Troubleshooting rápido

| Error | Causa | Solución |
|-------|-------|----------|
| `No se pudo conectar a Turso` | URL/token mal copiados | Revisar secrets `TURSO_DATABASE_URL` y `TURSO_AUTH_TOKEN` |
| `Sign in to confirm you're not a bot` / 429 | YouTube bloquea la IP de GitHub Actions | Revisar que `YOUTUBE_COOKIES` esté cargado y vigente |
| `Error subiendo a R2` | Credenciales o bucket | Revisar secrets R2 y que el bucket sea público |
| `Error creando contenedor` | URL de video no accesible o token vencido | Probar la URL pública del clip en el navegador |
| `No video found` | Canal sin videos >3min | Esperar nuevo video o ver logs |
