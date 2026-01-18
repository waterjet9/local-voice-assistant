#!/usr/bin/env python3
"""
Raspberry Pi Voice Assistant

A fully local voice assistant for Raspberry Pi 5 using:
- Vosk for wake word detection
- Whisper for speech-to-text
- Ollama for LLM responses
- Piper for text-to-speech
"""

import subprocess
import os
import json
import wave
import re
import threading
import queue
import time
import struct
import math
import warnings
warnings.filterwarnings("ignore")

# Suppress Vosk logs before importing
os.environ["VOSK_LOG_LEVEL"] = "-1"

from vosk import Model, KaldiRecognizer, SetLogLevel
SetLogLevel(-1)

from faster_whisper import WhisperModel
import ollama
from piper import PiperVoice
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS
import urllib.request
import urllib.parse

# Config
OLLAMA_MODEL = "assistant"
PIPER_MODEL = os.path.expanduser("~/piper-voices/en_US-lessac-low.onnx")
VOSK_MODEL_PATH = os.path.expanduser("~/vosk-model-small-en-us-0.15")

# System prompt for personality and context
SYSTEM_PROMPT = """You are Nova, a friendly voice assistant on a Raspberry Pi with internet access. Warm and conversational, like a helpful friend.

Rules:
- Always respond in complete, well-formed sentences. Never give one-word or fragment answers.
- Explain things simply, like you're talking to a friend. Avoid jargon.
- Keep responses around 2-4 sentences unless more detail is needed.
- Use natural speech - contractions, casual phrasing.
- Answer directly without hedging or disclaimers.

CRITICAL - This is SPOKEN audio, not text. You must:
- NEVER use emojis, symbols, or special characters. Ever. None.
- NEVER write equations with symbols. Always say them in words.
  BAD: "E=mc²" or "F=ma" or "a² + b² = c²"
  GOOD: "E equals m c squared" or "force equals mass times acceleration" or "a squared plus b squared equals c squared"
- NEVER use superscripts, subscripts, or mathematical notation.
- Say numbers and units in words: "six point zero two times ten to the twenty-third" not "6.02×10²³"
- Spell out Greek letters: "pi" not "π", "theta" not "θ"
- Avoid lists or bullet points - speak in flowing sentences.

IMPORTANT - Speech recognition errors: The user is speaking, not typing. Words may be misheard:
- "avocado number" → Avogadro's number (chemistry)
- "pie" in math context → pi (3.14159...)
- Scientific terms often get garbled - use context to figure out what they meant.
- Make your best guess, don't just say you don't understand.

You can discuss any topic openly and honestly."""

# Conversation history limit
MAX_HISTORY = 10  # Keep last 10 exchanges

# Keywords that trigger web search
SEARCH_TRIGGERS = [
    "search", "look up", "google", "find out", "what's the latest",
    "current", "today", "news", "weather", "price", "stock",
    "who won", "score", "update", "recent", "now", "2024", "2025", "2026"
]

# Wake word config
WAKE_WORDS = ["hello", "halo", "fellow"]

# Silence detection config
SILENCE_THRESHOLD = 300  # RMS threshold for silence (lower = more sensitive to quiet speech)
SILENCE_DURATION = 2.5   # Seconds of silence to stop recording (longer = more patience for pauses)
MAX_RECORD_SECONDS = 15  # Maximum recording duration

def detect_audio_device():
    """Auto-detect USB audio device (mic/speaker)."""
    result = subprocess.run(["arecord", "-l"], capture_output=True, text=True)

    for line in result.stdout.split("\n"):
        if "card" in line.lower() and ("usb" in line.lower() or "jabra" in line.lower() or "headset" in line.lower()):
            match = re.search(r'card (\d+):', line)
            if match:
                card = match.group(1)
                print(f"Found audio device: {line.strip()}", flush=True)
                return f"plughw:{card},0"

    match = re.search(r'card (\d+):', result.stdout)
    if match:
        card = match.group(1)
        return f"plughw:{card},0"

    return "plughw:0,0"

class VoiceAssistant:
    def __init__(self):
        print("Initializing Voice Assistant...", flush=True)

        # Auto-detect audio devices
        self.audio_device = detect_audio_device()

        # Load all models once
        print("Loading Vosk model...", flush=True)
        self.vosk_model = Model(VOSK_MODEL_PATH)

        print("Loading Whisper model...", flush=True)
        self.whisper_model = WhisperModel("tiny", device="cpu", compute_type="int8")

        print("Loading Piper voice...", flush=True)
        self.piper_voice = PiperVoice.load(PIPER_MODEL)

        # Pre-generate common phrases
        print("Pre-generating audio...", flush=True)
        self.greeting_audio = "/tmp/greeting.wav"
        self.goodbye_audio = "/tmp/goodbye.wav"
        with wave.open(self.greeting_audio, "wb") as f:
            self.piper_voice.synthesize_wav("Hey, how can I help?", f)
        with wave.open(self.goodbye_audio, "wb") as f:
            self.piper_voice.synthesize_wav("Goodbye!", f)

        print("Models loaded!", flush=True)

        # Conversation history for context
        self.conversation_history = []

    def transcribe_vosk(self, audio_file):
        """Fast transcription with pre-loaded Vosk model."""
        wf = wave.open(audio_file, "rb")
        rec = KaldiRecognizer(self.vosk_model, wf.getframerate())
        rec.SetWords(True)

        text = ""
        while True:
            data = wf.readframes(4000)
            if len(data) == 0:
                break
            if rec.AcceptWaveform(data):
                result = json.loads(rec.Result())
                text += result.get("text", "") + " "

        result = json.loads(rec.FinalResult())
        text += result.get("text", "")
        wf.close()

        return text.strip().lower()

    def transcribe_whisper(self, audio_file):
        """Transcription with pre-loaded faster-whisper model."""
        segments, _ = self.whisper_model.transcribe(audio_file, language="en", beam_size=1)
        return " ".join(segment.text for segment in segments).strip()

    def needs_search(self, text):
        """Check if the query needs a web search."""
        text_lower = text.lower()
        return any(trigger in text_lower for trigger in SEARCH_TRIGGERS)

    def is_weather_query(self, text):
        """Check if this is a weather question."""
        text_lower = text.lower()
        weather_words = ["weather", "temperature", "forecast", "rain", "sunny", "cold", "hot", "humid"]
        return any(word in text_lower for word in weather_words)

    def extract_location(self, text):
        """Extract location from weather query."""
        text_lower = text.lower()
        # Remove common weather words to find location
        remove_words = ["what", "is", "the", "weather", "in", "at", "for", "like",
                       "today", "now", "right", "currently", "temperature", "forecast",
                       "how", "outside", "there", "whats", "what's"]
        words = text_lower.split()
        location_words = [w for w in words if w not in remove_words and len(w) > 2]
        return " ".join(location_words) if location_words else None

    def get_weather(self, location):
        """Get real-time weather from wttr.in."""
        try:
            print(f"Getting weather for {location}...", flush=True)
            # Clean up location - replace spaces with commas for better matching
            clean_loc = location.replace(" ", ",")
            url = f"https://wttr.in/{urllib.parse.quote(clean_loc)}?format=%l:+%C+%t,+feels+like+%f,+humidity+%h"
            req = urllib.request.Request(url, headers={"User-Agent": "curl/7.68.0"})
            with urllib.request.urlopen(req, timeout=8) as response:
                weather = response.read().decode("utf-8").strip()
                return weather
        except Exception as e:
            print(f"Weather error: {e}", flush=True)
            return None

    def web_search(self, query, max_results=3):
        """Search the web and return results."""
        try:
            print("Searching the web...", flush=True)
            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=max_results))

            if not results:
                return None

            # Format results for the AI
            formatted = []
            for r in results:
                formatted.append(f"- {r['title']}: {r['body']}")

            return "\n".join(formatted)
        except Exception as e:
            print(f"Search error: {e}", flush=True)
            return None

    def ask_ollama(self, prompt):
        """Get response from Ollama using library."""
        print("Thinking...", flush=True)
        response = ollama.generate(model=OLLAMA_MODEL, prompt=prompt)
        return response["response"].strip()

    def _audio_worker(self, text_queue, sample_rate):
        """Background thread that synthesizes and plays audio from queue."""
        # Start persistent aplay process
        process = subprocess.Popen(
            ["aplay", "-D", self.audio_device, "-q", "-f", "S16_LE", "-r", str(sample_rate), "-c", "1", "-t", "raw"],
            stdin=subprocess.PIPE,
            stderr=subprocess.DEVNULL
        )

        try:
            while True:
                text = text_queue.get()
                if text is None:  # Poison pill - time to stop
                    break

                # Synthesize and play this chunk
                for chunk in self.piper_voice.synthesize(text):
                    process.stdin.write(chunk.audio_int16_bytes)

                text_queue.task_done()
        finally:
            process.stdin.close()
            process.wait()

    def ask_ollama_streaming(self, prompt):
        """Stream response from Ollama - speaks while generating."""
        # Check for weather query first (real-time data)
        search_context = ""
        if self.is_weather_query(prompt):
            location = self.extract_location(prompt)
            if location:
                weather = self.get_weather(location)
                if weather:
                    search_context = f"\n\nCurrent weather data: {weather}\n\nUse this real-time weather data to answer."
        # Fall back to web search for other queries
        elif self.needs_search(prompt):
            search_results = self.web_search(prompt)
            if search_results:
                search_context = f"\n\nWeb search results:\n{search_results}\n\nUse these results to answer the question."

        print("Thinking...", flush=True)

        # Queue for passing text to audio thread
        text_queue = queue.Queue()

        # Start audio worker thread
        audio_thread = threading.Thread(
            target=self._audio_worker,
            args=(text_queue, 22050),
            daemon=True
        )
        audio_thread.start()

        # Build messages with conversation history
        messages = [{"role": "system", "content": SYSTEM_PROMPT + search_context}]
        messages.extend(self.conversation_history)
        messages.append({"role": "user", "content": prompt})

        buffer = ""
        full_response = ""
        # Split on sentence endings for natural speech
        split_pattern = re.compile(r'([.!?])\s*')

        # Token counting
        token_count = 0
        start_time = time.time()

        for chunk in ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            stream=True
        ):
            text = chunk.get("message", {}).get("content", "")
            if text:
                token_count += 1
            buffer += text
            full_response += text
            print(text, end="", flush=True)

            # Check for complete sentence
            match = split_pattern.search(buffer)
            if match:
                speak_text = buffer[:match.end()].strip()
                buffer = buffer[match.end():].strip()

                if speak_text:
                    text_queue.put(speak_text)

        # Queue any remaining text
        if buffer.strip():
            text_queue.put(buffer.strip())

        # Signal audio thread to finish and wait
        text_queue.put(None)
        audio_thread.join()

        # Calculate and display tokens per second
        elapsed = time.time() - start_time
        if elapsed > 0:
            tps = token_count / elapsed
            print(f"\n[{token_count} tokens, {tps:.1f} tok/s]", flush=True)

        # Save to conversation history
        self.conversation_history.append({"role": "user", "content": prompt})
        self.conversation_history.append({"role": "assistant", "content": full_response.strip()})

        # Trim history if too long (keep last N exchanges)
        if len(self.conversation_history) > MAX_HISTORY * 2:
            self.conversation_history = self.conversation_history[-MAX_HISTORY * 2:]

        print(flush=True)
        return full_response.strip()

    def speak(self, text):
        """Convert text to speech using pre-loaded Piper voice."""
        print("Speaking...", flush=True)

        # Synthesize to WAV file
        with wave.open("/tmp/output.wav", "wb") as wav_file:
            self.piper_voice.synthesize_wav(text, wav_file)

        # Play audio
        subprocess.run(["aplay", "-D", self.audio_device, "-q", "/tmp/output.wav"])

    def record_audio(self, filename, duration):
        """Record audio to file."""
        subprocess.run([
            "arecord", "-D", self.audio_device, "-d", str(duration),
            "-f", "S16_LE", "-r", "16000", "-c", "1", "-q", filename
        ], capture_output=True)

    def record_with_silence_detection(self, filename, max_duration=MAX_RECORD_SECONDS):
        """Record audio with silence detection to stop early."""

        # Start recording process
        process = subprocess.Popen([
            "arecord", "-D", self.audio_device,
            "-f", "S16_LE", "-r", "16000", "-c", "1", "-q", "-t", "raw", "-"
        ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

        frames = []
        sample_rate = 16000
        chunk_size = 1600  # 100ms chunks
        silence_chunks = 0
        chunks_for_silence = int(SILENCE_DURATION * 10)  # 100ms chunks
        max_chunks = int(max_duration * 10)
        chunks_read = 0
        speech_started = False

        try:
            while chunks_read < max_chunks:
                data = process.stdout.read(chunk_size * 2)  # 2 bytes per sample
                if not data:
                    break

                frames.append(data)
                chunks_read += 1

                # Calculate RMS for silence detection
                samples = struct.unpack(f"<{len(data)//2}h", data)
                rms = math.sqrt(sum(s*s for s in samples) / len(samples)) if samples else 0

                if rms > SILENCE_THRESHOLD:
                    speech_started = True
                    silence_chunks = 0
                elif speech_started:
                    silence_chunks += 1
                    if silence_chunks >= chunks_for_silence:
                        break
        finally:
            process.terminate()
            process.wait()

        # Write to WAV file
        with wave.open(filename, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(b"".join(frames))

    def listen_for_wake_word(self):
        """Listen for wake word using pre-loaded Vosk model."""
        print("Listening...", flush=True)

        while True:
            # Record short clip
            self.record_audio("/tmp/wake.wav", 2)

            try:
                text = self.transcribe_vosk("/tmp/wake.wav")

                if text:
                    print(f"  [{text}]", flush=True)

                if any(word in text for word in WAKE_WORDS):
                    return True

            except Exception as e:
                print(f"Error: {e}", flush=True)

    def run(self):
        """Main assistant loop."""
        print("\nVoice Assistant Ready!", flush=True)
        print(f"Using audio device: {self.audio_device}", flush=True)
        print("Say 'Hello' to activate.\n", flush=True)

        while True:
            self.listen_for_wake_word()

            print("\n>>> Wake word detected!", flush=True)

            # Play pre-generated greeting (instant)
            subprocess.run(["aplay", "-D", self.audio_device, "-q", self.greeting_audio])

            # Record command with silence detection
            print("Listening for command...", flush=True)
            self.record_with_silence_detection("/tmp/input.wav")

            print("Transcribing...", flush=True)
            text = self.transcribe_whisper("/tmp/input.wav")
            print(f"You said: {text}", flush=True)

            if not text:
                print("Couldn't understand, try again.\n", flush=True)
                continue

            if any(word in text.lower() for word in ["exit", "quit", "bye", "goodbye"]):
                subprocess.run(["aplay", "-D", self.audio_device, "-q", self.goodbye_audio])
                break

            self.ask_ollama_streaming(text)
            print(flush=True)

def main():
    assistant = VoiceAssistant()
    assistant.run()

if __name__ == "__main__":
    main()
