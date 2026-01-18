#!/bin/bash
#
# Raspberry Pi Voice Assistant Installer
#
set -e

echo "========================================"
echo "  Raspberry Pi Voice Assistant Installer"
echo "========================================"
echo

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info() { echo -e "${GREEN}[INFO]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="$HOME"

# Check if running on Raspberry Pi
if ! grep -q "Raspberry Pi" /proc/cpuinfo 2>/dev/null; then
    warn "Not running on Raspberry Pi - some features may not work"
fi

# Check for root
if [ "$EUID" -eq 0 ]; then
    error "Please run as regular user, not root"
fi

# Step 1: System dependencies
info "Installing system dependencies..."
sudo apt update
sudo apt install -y \
    python3 \
    python3-pip \
    python3-venv \
    alsa-utils \
    libportaudio2 \
    libsndfile1 \
    ffmpeg \
    curl \
    wget \
    unzip

# Step 2: Python packages
info "Installing Python packages..."
pip3 install --user --break-system-packages \
    vosk \
    faster-whisper \
    ollama \
    piper-tts \
    duckduckgo-search

# Step 3: Copy project files to home directory
info "Installing assistant files..."
cp "$SCRIPT_DIR/assistant.py" "$INSTALL_DIR/"
cp "$SCRIPT_DIR/assistant.modelfile" "$INSTALL_DIR/"
chmod +x "$INSTALL_DIR/assistant.py"

# Step 4: Vosk model
if [ ! -d "$INSTALL_DIR/vosk-model-small-en-us-0.15" ]; then
    info "Downloading Vosk model..."
    cd "$INSTALL_DIR"
    wget -q --show-progress https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
    unzip -q vosk-model-small-en-us-0.15.zip
    rm vosk-model-small-en-us-0.15.zip
else
    info "Vosk model already exists, skipping"
fi

# Step 5: Piper voice model
mkdir -p "$INSTALL_DIR/piper-voices"
if [ ! -f "$INSTALL_DIR/piper-voices/en_US-lessac-low.onnx" ]; then
    info "Downloading Piper voice model..."
    cd "$INSTALL_DIR/piper-voices"
    wget -q --show-progress https://github.com/rhasspy/piper/releases/download/v1.2.0/voice-en_US-lessac-low.tar.gz
    tar -xzf voice-en_US-lessac-low.tar.gz
    rm -f voice-en_US-lessac-low.tar.gz
    cd "$INSTALL_DIR"
else
    info "Piper voice model already exists, skipping"
fi

# Step 6: Install Ollama
if ! command -v ollama &> /dev/null; then
    info "Installing Ollama..."
    curl -fsSL https://ollama.com/install.sh | sh
else
    info "Ollama already installed"
fi

# Step 7: Start Ollama service
info "Starting Ollama service..."
sudo systemctl enable ollama
sudo systemctl start ollama

# Wait for Ollama to be ready
info "Waiting for Ollama to start..."
for i in {1..30}; do
    if ollama list &>/dev/null; then
        break
    fi
    sleep 1
done

# Step 8: Pull Gemma model and create assistant
info "Pulling Gemma 2B model (this may take a while)..."
ollama pull gemma2:2b

info "Creating assistant model..."
ollama create assistant -f "$INSTALL_DIR/assistant.modelfile"

# Step 9: Create systemd user service
info "Setting up systemd service..."
mkdir -p "$HOME/.config/systemd/user"

cat > "$HOME/.config/systemd/user/assistant.service" << EOF
[Unit]
Description=Voice Assistant
After=network.target ollama.service

[Service]
Type=simple
ExecStart=/usr/bin/python3 $INSTALL_DIR/assistant.py
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
EOF

# Reload systemd
systemctl --user daemon-reload

# Enable lingering so service runs without login
sudo loginctl enable-linger "$USER"

# Step 10: Verify audio device
info "Checking audio devices..."
echo
echo "Recording devices:"
arecord -l 2>/dev/null || echo "  No recording devices found"
echo
echo "Playback devices:"
aplay -l 2>/dev/null || echo "  No playback devices found"
echo

# Done
echo
echo "========================================"
echo -e "${GREEN}  Installation Complete!${NC}"
echo "========================================"
echo
echo "Next steps:"
echo "  1. Connect your USB headset"
echo "  2. Test audio: arecord -d 3 test.wav && aplay test.wav"
echo "  3. Start assistant: systemctl --user start assistant"
echo "  4. Enable autostart: systemctl --user enable assistant"
echo "  5. View logs: journalctl --user -u assistant -f"
echo
echo "Or run manually: python3 ~/assistant.py"
echo
