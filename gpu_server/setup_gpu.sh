#!/bin/bash
# C-Call on a GPU server: SIP app + local AI (Hishab/Whisper hearing, Nemotron E4B brain via Ollama, voices).
# SIP/RTP leaves through a Bangladesh (BDIX) VPS over WireGuard, so the SIP provider accepts it.
#
# Usage (on the GPU server, from the copied project folder):
#   VPS_IP=<your BD VPS IP> VPS_WG_PUBKEY=<vps public key> bash gpu_server/setup_gpu.sh
# Then add this server's printed WireGuard public key to the VPS (see setup_vps_route.sh).
# Re-running is safe.
set -e
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
AI_DIR="$HOME/ccall-ai"
LLM_MODELS="${LLM_MODELS:-hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB}"
WG_IP="${WG_IP:-10.77.0.2}"
export DEBIAN_FRONTEND=noninteractive

echo "== 1/6 system packages"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-dev ffmpeg git curl zstd build-essential wireguard-tools iptables >/dev/null

echo "== 2/6 WireGuard route through the BDIX VPS"
sudo sh -c "umask 077; mkdir -p /etc/wireguard; [ -f /etc/wireguard/ccall.key ] || wg genkey > /etc/wireguard/ccall.key"
if [ -n "$VPS_IP" ] && [ -n "$VPS_WG_PUBKEY" ]; then
  sudo tee /etc/wireguard/wg-ccall.conf >/dev/null <<EOF
# Only traffic FROM $WG_IP (the SIP engine) goes out via the Bangladesh VPS
[Interface]
Address = $WG_IP/32
Table = off
PostUp = wg set %i private-key /etc/wireguard/ccall.key; ip rule add from $WG_IP table 7700 priority 100; ip route add default dev %i table 7700
PostDown = ip rule del from $WG_IP table 7700 priority 100

[Peer]
PublicKey = $VPS_WG_PUBKEY
Endpoint = $VPS_IP:51820
AllowedIPs = 0.0.0.0/0
PersistentKeepalive = 25
EOF
  sudo chmod 600 /etc/wireguard/wg-ccall.conf
  sudo systemctl enable --now wg-quick@wg-ccall
  sudo systemctl restart wg-quick@wg-ccall
fi
echo "   GPU WireGuard public key: $(sudo sh -c 'wg pubkey < /etc/wireguard/ccall.key')"

echo "== 3/6 Ollama + models ($LLM_MODELS)"
command -v ollama >/dev/null || curl -fsSL https://ollama.com/install.sh | sh
sudo mkdir -p /etc/systemd/system/ollama.service.d
printf '[Service]\nEnvironment=OLLAMA_KEEP_ALIVE=-1\nEnvironment=OLLAMA_HOST=127.0.0.1:11434\nEnvironment=OLLAMA_FLASH_ATTENTION=1\n' \
  | sudo tee /etc/systemd/system/ollama.service.d/ccall.conf >/dev/null
sudo systemctl daemon-reload && sudo systemctl enable --now ollama && sudo systemctl restart ollama && sleep 3
for m in $LLM_MODELS; do ollama pull "$m"; done

echo "== 4/6 AI server Python env (Whisper, voices)"
mkdir -p "$AI_DIR"
[ -d "$AI_DIR/.venv" ] || python3 -m venv "$AI_DIR/.venv"
"$AI_DIR/.venv/bin/pip" install -q --upgrade pip
"$AI_DIR/.venv/bin/pip" install -q torch --index-url https://download.pytorch.org/whl/cu128
"$AI_DIR/.venv/bin/pip" install -q faster-whisper fastapi "uvicorn[standard]" transformers numpy soundfile httpx anyio
"$AI_DIR/.venv/bin/pip" install -q "git+https://github.com/huggingface/parler-tts.git" || echo "   (Parler voice not installed; MMS + Fish still work)"

echo "   Hishab Bangla STT (own env: NeMo needs other library versions)"
NEMO_DIR="$HOME/nemo-test"
[ -d "$NEMO_DIR" ] || python3 -m venv "$NEMO_DIR"
"$NEMO_DIR/bin/pip" install -q --upgrade pip
"$NEMO_DIR/bin/pip" install -q torch torchaudio --index-url https://download.pytorch.org/whl/cu128
"$NEMO_DIR/bin/pip" install -q "nemo_toolkit[asr]" soundfile

echo "   Kokoro-82M voice (own env)"
KOKORO_DIR="$HOME/kokoro-venv"
sudo apt-get install -y -qq espeak-ng >/dev/null
[ -d "$KOKORO_DIR" ] || python3 -m venv "$KOKORO_DIR"
"$KOKORO_DIR/bin/pip" install -q --upgrade pip
"$KOKORO_DIR/bin/pip" install -q torch --index-url https://download.pytorch.org/whl/cu128
"$KOKORO_DIR/bin/pip" install -q kokoro "misaki[en]" soundfile numpy

echo "== 5/6 C-Call app Python env"
[ -d "$APP_DIR/.venv" ] || python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

echo "== 6/6 services"
sudo tee /etc/systemd/system/ccall-ai.service >/dev/null <<EOF
[Unit]
Description=C-Call local AI server (Whisper + Ollama proxy + Bangla TTS)
After=network-online.target ollama.service
[Service]
User=$USER
WorkingDirectory=$APP_DIR
Environment=AI_SERVER_HOST=127.0.0.1
Environment=AI_SERVER_PORT=8100
Environment=WARM_LLM=${LLM_MODELS%% *}
Environment=PYTHONUNBUFFERED=1
ExecStart=$AI_DIR/.venv/bin/python $APP_DIR/gpu_server/ai_server.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
sudo tee /etc/systemd/system/ccall-app.service >/dev/null <<EOF
[Unit]
Description=C-Call web app + SIP engine (SIP leaves via the BDIX VPS tunnel)
After=network-online.target wg-quick@wg-ccall.service ccall-ai.service
[Service]
User=$USER
WorkingDirectory=$APP_DIR
Environment=SIP_BIND_IP=$WG_IP
Environment=HOST=127.0.0.1
Environment=PORT=5000
Environment=FFMPEG_PATH=/usr/bin/ffmpeg
Environment=AI_LOCAL_URL=http://127.0.0.1:8100
Environment=PYTHONUNBUFFERED=1
ExecStart=$APP_DIR/.venv/bin/python $APP_DIR/app.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
sudo tee /etc/systemd/system/ccall-hishab.service >/dev/null <<EOF
[Unit]
Description=C-Call Bangla speech-to-text (Hishab FastConformer)
After=network-online.target
[Service]
User=$USER
WorkingDirectory=$HOME
Environment=PYTHONUNBUFFERED=1
ExecStart=$NEMO_DIR/bin/python $APP_DIR/gpu_server/hishab_stt.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
sudo tee /etc/systemd/system/ccall-kokoro.service >/dev/null <<EOF
[Unit]
Description=C-Call Kokoro-82M voice
After=network-online.target
[Service]
User=$USER
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$KOKORO_DIR/bin/python $APP_DIR/gpu_server/kokoro_tts.py
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now ccall-hishab ccall-kokoro ccall-ai ccall-app
sudo systemctl restart ccall-hishab ccall-kokoro ccall-ai ccall-app
echo
echo "Done. Open the panel from your PC with:  ssh -L 5000:127.0.0.1:5000 -p <port> $USER@<gpu-ip>"
echo "then browse http://127.0.0.1:5000  (Settings -> AI Agent -> Own GPU server)"
