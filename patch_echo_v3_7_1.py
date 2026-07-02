#!/usr/bin/env python3
from pathlib import Path

SRC = Path("app_realtime_v3_7.py")
DST = Path("app_realtime_v3_7_1.py")

if not SRC.exists():
    raise SystemExit("ERROR: app_realtime_v3_7.py not found. Put this patch beside it and run again.")

text = SRC.read_text(encoding="utf-8", errors="ignore")

replacements = [
    ('APP_NAME = "Voice AI v3.7"', 'APP_NAME = "Voice AI v3.7.1 Echo-Safe"'),
    ('app_realtime_v3_7.py', 'app_realtime_v3_7_1.py'),
    ('Voice AI v3.7 — Full-duplex voice assistant', 'Voice AI v3.7.1 — Echo-safe full-duplex voice assistant'),
]
for old, new in replacements:
    text = text.replace(old, new)

text = text.replace(
"""    allow_barge_in: bool = os.environ.get(\"ALLOW_BARGE_IN\", \"1\") == \"1\"\n""",
"""    allow_barge_in: bool = os.environ.get(\"ALLOW_BARGE_IN\", \"1\") == \"1\"\n\n    # Echo guard / self-hearing suppression\n    echo_guard_enabled: bool = os.environ.get(\"ECHO_GUARD_ENABLED\", \"1\") == \"1\"\n    tts_cooldown_ms: int = int(os.environ.get(\"TTS_COOLDOWN_MS\", \"900\"))\n    min_transcript_chars: int = int(os.environ.get(\"MIN_TRANSCRIPT_CHARS\", \"8\"))\n    min_audio_peak: float = float(os.environ.get(\"MIN_AUDIO_PEAK\", \"0.010\"))\n""")

text = text.replace(
"""        self.current_proc: Optional[subprocess.Popen] = None\n        self.muted = False\n""",
"""        self.current_proc: Optional[subprocess.Popen] = None\n        self.muted = False\n        self.is_speaking = False\n        self.last_spoke_at_ms = 0\n""")

text = text.replace(
"""    def speak(self, text: str) -> None:\n""",
"""    def recently_spoke(self) -> bool:\n        if not self.cfg.echo_guard_enabled:\n            return False\n        return self.is_speaking or ((now_ms() - self.last_spoke_at_ms) < self.cfg.tts_cooldown_ms)\n\n    def speak(self, text: str) -> None:\n""", 1)

text = text.replace(
"""    def speak(self, text: str) -> None:\n        if self.muted or not self.available() or not text.strip():\n            return\n        if self.cfg.allow_barge_in:\n            self.interrupt()\n        out_wav = TMP_DIR / f\"tts_{now_ms()}.wav\"\n""",
"""    def speak(self, text: str) -> None:\n        if self.muted or not self.available() or not text.strip():\n            return\n        if self.cfg.allow_barge_in:\n            self.interrupt()\n        self.is_speaking = True\n        out_wav = TMP_DIR / f\"tts_{now_ms()}.wav\"\n""")

text = text.replace(
"""        finally:\n            try:\n                out_wav.unlink(missing_ok=True)\n            except Exception:\n                pass\n""",
"""        finally:\n            self.is_speaking = False\n            self.last_spoke_at_ms = now_ms()\n            try:\n                out_wav.unlink(missing_ok=True)\n            except Exception:\n                pass\n""", 1)

text = text.replace(
"""        if float(np.max(np.abs(audio))) < 0.005:\n            return None\n""",
"""        if float(np.max(np.abs(audio))) < self.cfg.min_audio_peak:\n            return None\n""")

text = text.replace(
"""            f\"  TTS: {'enabled' if self.cfg.tts_enabled else 'disabled'} | piper_model={self.cfg.piper_model}\",\n""",
"""            f\"  TTS: {'enabled' if self.cfg.tts_enabled else 'disabled'} | piper_model={self.cfg.piper_model}\",\n            f\"  Echo guard: {'enabled' if self.cfg.echo_guard_enabled else 'disabled'} | speaking={self.tts.is_speaking} | cooldown_ms={self.cfg.tts_cooldown_ms}\",\n""")

text = text.replace(
"""        if low == \"/voice off\":\n            self.voice_enabled = False\n            safe_print(\"Voice input disabled. Keyboard still works.\")\n            return True\n        return False\n""",
"""        if low == \"/voice off\":\n            self.voice_enabled = False\n            safe_print(\"Voice input disabled. Keyboard still works.\")\n            return True\n        if low == \"/echo on\":\n            self.cfg.echo_guard_enabled = True\n            safe_print(\"Echo guard enabled.\")\n            return True\n        if low == \"/echo off\":\n            self.cfg.echo_guard_enabled = False\n            safe_print(\"Echo guard disabled.\")\n            return True\n        if low == \"/echo status\":\n            safe_print(f\"Echo guard={self.cfg.echo_guard_enabled}, speaking={self.tts.is_speaking}, cooldown_ms={self.cfg.tts_cooldown_ms}, min_chars={self.cfg.min_transcript_chars}, min_peak={self.cfg.min_audio_peak}\")\n            return True\n        return False\n""")

text = text.replace(
"""  /voice on|off         Enable/disable microphone loop\n  /quit                 Exit\n""",
"""  /voice on|off         Enable/disable microphone loop\n  /echo on|off           Enable/disable echo guard\n  /echo status           Show echo guard status\n  /quit                 Exit\n""")

text = text.replace(
"""            if not self.voice_enabled:\n                time.sleep(0.3)\n                continue\n            try:\n                wav = self.stt.record_fixed()\n""",
"""            if not self.voice_enabled:\n                time.sleep(0.3)\n                continue\n            if self.cfg.echo_guard_enabled and self.tts.recently_spoke():\n                time.sleep(0.15)\n                continue\n            try:\n                wav = self.stt.record_fixed()\n""")

text = text.replace(
"""                if text:\n                    safe_print(f\"🎤 You said: {text}\")\n""",
"""                if text:\n                    if self.cfg.echo_guard_enabled:\n                        if self.tts.recently_spoke():\n                            log.info(\"Echo guard suppressed transcript while/after TTS: %s\", text)\n                            continue\n                        if len(text.strip()) < self.cfg.min_transcript_chars:\n                            log.info(\"Echo guard suppressed short transcript: %s\", text)\n                            continue\n                        echo_like = [\n                            \"thanks for watching\", \"thank you for watching\", \"subscribe\",\n                            \"what's on your mind\", \"provide more context\",\n                            \"different ideas on how to respond\",\n                        ]\n                        low_text = text.lower()\n                        if any(p in low_text for p in echo_like):\n                            log.info(\"Echo guard suppressed likely self-echo transcript: %s\", text)\n                            continue\n                    safe_print(f\"🎤 You said: {text}\")\n""")

text = text.replace('Type /help for commands. Type /quit to exit.\\n")', 'Type /help for commands. Type /quit to exit. Echo guard is ON by default.\\n")')

DST.write_text(text, encoding="utf-8")
print(f"Created {DST.resolve()}")
