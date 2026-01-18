# Raspberry Pi Voice Assistant

A fully local voice assistant for Raspberry Pi 5 - no cloud services, no subscriptions, complete privacy.

## Features

- **100% Local** - All processing happens on your Pi, nothing sent to the cloud
- **Wake Word Activation** - Say "Hello" to activate
- **Conversational Memory** - Remembers context from previous exchanges
- **Streaming Responses** - Starts speaking while still generating text
- **Web Search** - Optional DuckDuckGo search for current information
- **Real-time Weather** - Fetches weather data from wttr.in
- **Auto Device Detection** - Automatically finds your USB headset

## Components

| Component | Purpose |
|-----------|---------|
| [Vosk](https://alphacephei.com/vosk/) | Fast wake word detection |
| [Whisper](https://github.com/guillaumekln/faster-whisper) | Speech-to-text transcription |
| [Ollama](https://ollama.com/) + Gemma 2B | Local LLM for responses |
| [Piper](https://github.com/rhasspy/piper) | Text-to-speech synthesis |

## Requirements

- Raspberry Pi 5 (8GB recommended)
- Raspberry Pi OS Lite 64-bit
- USB headset or microphone + speaker
- ~4GB free disk space (for models)

## Quick Start

```bash
git clone https://github.com/yourusername/rpi-voice-assistant.git
cd rpi-voice-assistant
./install.sh
```

The installer will:
1. Install system dependencies
2. Install Python packages
3. Download speech recognition models
4. Download TTS voice model
5. Install and configure Ollama with Gemma 2B
6. Set up systemd service

## Usage

**Start the assistant:**
```bash
systemctl --user start assistant
```

**Run manually (for debugging):**
```bash
python3 ~/assistant.py
```

**View logs:**
```bash
journalctl --user -u assistant -f
```

### Voice Commands

| Action | What to say |
|--------|-------------|
| Activate | "Hello" |
| Ask a question | Anything after activation |
| Exit | "goodbye", "exit", "quit", or "bye" |

### Web Search Triggers

The assistant automatically searches the web when you mention:
- "search", "look up", "google", "find out"
- "news", "weather", "price", "stock"
- "current", "today", "recent", "latest"

## Configuration

Edit `~/assistant.py` to customize:

```python
# Wake words (line 81)
WAKE_WORDS = ["hello", "halo", "fellow"]

# Silence detection (lines 84-86)
SILENCE_THRESHOLD = 300   # Lower = more sensitive to quiet speech
SILENCE_DURATION = 2.5    # Seconds of silence before stopping
MAX_RECORD_SECONDS = 15   # Maximum recording time

# Conversation memory (line 71)
MAX_HISTORY = 10          # Number of exchanges to remember
```

## Service Management

| Action | Command |
|--------|---------|
| Start | `systemctl --user start assistant` |
| Stop | `systemctl --user stop assistant` |
| Restart | `systemctl --user restart assistant` |
| Status | `systemctl --user status assistant` |
| Enable autostart | `systemctl --user enable assistant` |
| Disable autostart | `systemctl --user disable assistant` |

## File Structure

```
~/
├── assistant.py              # Main assistant script
├── assistant.modelfile       # Ollama model configuration
├── vosk-model-small-en-us-0.15/  # Wake word detection model
└── piper-voices/
    └── en_US-lessac-low.onnx     # TTS voice model
```

## Troubleshooting

### No audio detected
```bash
# List recording devices
arecord -l

# Test recording
arecord -d 3 test.wav && aplay test.wav

# Check if headset is detected
lsusb | grep -i audio
```

### Wake word not recognized
- Speak clearly and close to the microphone
- Check logs: `journalctl --user -u assistant -f`
- Try saying "hello" slowly and clearly

### Slow responses
- First response is slower (model loading)
- Subsequent responses should be faster
- Check Ollama status: `systemctl status ollama`

### Ollama issues
```bash
# Restart Ollama
sudo systemctl restart ollama

# Check available models
ollama list

# Recreate assistant model
ollama create assistant -f ~/assistant.modelfile
```

### Python import errors
```bash
pip3 install --user --break-system-packages <package-name>
```

## Customizing the LLM

Edit `~/assistant.modelfile` to change the model behavior:

```
FROM gemma2:2b
SYSTEM Your custom system prompt here
PARAMETER temperature 0.7
```

Then recreate the model:
```bash
ollama create assistant -f ~/assistant.modelfile
```

### Using a different model

```bash
# Pull a different model
ollama pull llama3.2:1b

# Update assistant.modelfile to use it
# FROM llama3.2:1b

# Recreate assistant
ollama create assistant -f ~/assistant.modelfile
```

## Performance

Typical performance on Raspberry Pi 5 8GB:

| Stage | Time |
|-------|------|
| Wake word detection | Real-time |
| Speech transcription | 2-4 seconds |
| LLM response (first token) | 1-2 seconds |
| LLM generation | ~10-15 tokens/sec |
| TTS synthesis | Streamed in real-time |

## Privacy

All processing happens locally on your Raspberry Pi:
- Voice recordings are temporary and deleted after processing
- No data is sent to cloud services
- Optional web search uses DuckDuckGo (can be disabled)
- Weather data fetched from wttr.in (can be disabled)

To disable web features, remove or comment out the `SEARCH_TRIGGERS` list in `assistant.py`.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

- [Vosk](https://alphacephei.com/vosk/) for offline speech recognition
- [faster-whisper](https://github.com/guillaumekln/faster-whisper) for efficient transcription
- [Ollama](https://ollama.com/) for local LLM inference
- [Piper](https://github.com/rhasspy/piper) for natural TTS
- [Google Gemma](https://ai.google.dev/gemma) for the base language model
