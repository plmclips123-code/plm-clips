#!/bin/bash
# ============================================
# DEPLOY SCRIPT PARA ORACLE CLOUD FREE TIER
# ============================================
# Ejecutar en la VM de Oracle Cloud (Ubuntu 24.04 ARM)
# Como usuario ubuntu (no root)

set -e

echo "=== PLM Clips - Deploy en Oracle Cloud ==="
echo ""

# 1. Actualizar sistema
echo "[1/10] Actualizando paquetes..."
sudo apt update && sudo apt upgrade -y

# 2. Instalar dependencias del sistema
echo "[2/10] Instalando dependencias del sistema (ffmpeg, python3, git)..."
sudo apt install -y ffmpeg python3 python3-venv python3-pip git sqlite3

# 3. Crear directorio del proyecto
echo "[3/10] Configurando directorio del proyecto..."
cd /home/ubuntu
if [ ! -d "plm_clips" ]; then
    git clone https://github.com/TU_USUARIO/plm_clips.git
    # O si subes los archivos manualmente: scp -r plm_clips ubuntu@IP:/home/ubuntu/
fi
cd plm_clips

# 4. Crear entorno virtual
echo "[4/10] Creando entorno virtual Python..."
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# 5. Configurar .env
echo "[5/10] Configurando variables de entorno..."
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ""
    echo "⚠️  IMPORTANTE: Edita el archivo .env con tus credenciales:"
    echo "   nano .env"
    echo ""
    echo "   Necesitas:"
    echo "   - IG_ACCESS_TOKEN (token 60 días de Instagram Graph API)"
    echo "   - IG_USER_ID (Instagram Business Account ID)"
    echo "   - GMAIL_APP_PASSWORD (contraseña de app de Gmail)"
    echo ""
    read -p "Presiona Enter cuando hayas editado .env..."
fi

# 6. Crear directorios
echo "[6/10] Creando directorios..."
mkdir -p clips logs

# 7. Inicializar base de datos
echo "[7/10] Inicializando base de datos..."
python -c "from src.state import init_db; init_db(); print('BD OK')"

# 8. Test rápido
echo "[8/10] Ejecutando test (solo genera clips, no sube)..."
python -m src.main test

# 9. Instalar systemd services
echo "[9/10] Instalando systemd timers..."
sudo cp plm_clips-midnight.service /etc/systemd/system/
sudo cp plm_clips-noon.service /etc/systemd/system/
sudo cp plm_clips-midnight.timer /etc/systemd/system/
sudo cp plm_clips-noon.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable plm_clips-midnight.timer plm_clips-noon.timer
sudo systemctl start plm_clips-midnight.timer plm_clips-noon.timer

# 10. Verificar
echo "[10/10] Verificando timers..."
systemctl list-timers --all | grep plm_clips

echo ""
echo "=== DEPLOY COMPLETADO ==="
echo ""
echo "Timers activos:"
echo "  - Medianoche (00:00 Argentina): plm_clips-midnight.timer"
echo "  - Mediodía (12:00 Argentina):   plm_clips-noon.timer"
echo ""
echo "Comandos útiles:"
echo "  Ver logs:           journalctl -u plm_clips-midnight -f"
echo "  Ver estado timers:  systemctl list-timers | grep plm"
echo "  Ejecutar manual:    python run_check.py midnight"
echo "  Ver BD:             sqlite3 state.db '.schema' / 'SELECT * FROM clips;'"
echo ""
echo "¡El sistema ya está corriendo automáticamente!"
