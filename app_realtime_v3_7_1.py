#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app_realtime_v3_7_1.py
Voice AI v3.7.1 — Echo-safe full-duplex voice assistant with Agent Router + RAG + DuckDuckGo + Wiki

Designed for Seri's local Ollama + Whisper/Faster-Whisper + Piper setup on Windows PowerShell.

Core features
- Voice input with optional Silero VAD
- Keyboard text input always available
- Ollama local LLM integration
- Piper TTS integration
- Interrupt / barge-in friendly architecture
- Tool-aware agent router
- Local RAG over PDFs/TXT/MD/DOCX from ./knowledge
- DuckDuckGo web search via ddgs
- Wikipedia lookup via public REST endpoint
- Optional FAISS + sentence-transformers vector search, with lexical fallback

Suggested install:
    pip install requests numpy sounddevice soundfile faster-whisper ddgs pypdf python-docx
Optional better RAG:
    pip install sentence-transformers faiss-cpu
Optional VAD:
    pip install torch torchaudio

Run:
    python app_realtime_v3_7_1.py

Useful commands inside app:
    /help
    /reindex
    /tools
    /rag your question
    /search latest Ollama release
    /wiki Retrieval augmented generation
    /mute
    /unmute
    /quit
"""

from __future__ import annotations

import os
import re
import sys
import json
import time
import wave
import queue
import shutil
import signal
import hashlib
import logging
import tempfile
import threading
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
import numpy as np

# Optional imports are handled lazily/fail-softly.

APP_NAME = "Voice AI v3.7.1 Echo-Safe"
ROOT = Path(__file__).resolve().parent
KNOWLEDGE_DIR = ROOT / "knowledge"
MODELS_DIR = ROOT / "models"
RAG_INDEX_DIR = ROOT / "rag_index"
TMP_DIR = ROOT / "tmp_audio"

for d in [KNOWLEDGE_DIR, MODELS_DIR, RAG_INDEX_DIR, TMP_DIR]:
    d.mkdir(exist_ok=True)

LOG_LEVEL = os.environ.get("VOICEAI_LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
# Disable all logging output
logging.disable(logging.CRITICAL)

log = logging.getLogger("voiceai-v3.7")


@dataclass
class AppConfig:
    # Ollama
    ollama_base_url: str = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    llm_model: str = os.environ.get("OLLAMA_MODEL", "llama3.2")
    llm_temperature: float = float(os.environ.get("OLLAMA_TEMPERATURE", "0.3"))
    llm_timeout_sec: int = int(os.environ.get("OLLAMA_TIMEOUT_SEC", "120"))

    # Piper TTS
    piper_exe: str = os.environ.get("PIPER_EXE", "piper")
    piper_model: str = os.environ.get("PIPER_MODEL", str(MODELS_DIR / "en_US-lessac-medium.onnx"))
    tts_enabled: bool = os.environ.get("TTS_ENABLED", "1") == "1"
    allow_barge_in: bool = os.environ.get("ALLOW_BARGE_IN", "1") == "1"

    # Echo guard / self-hearing suppression
    echo_guard_enabled: bool = os.environ.get("ECHO_GUARD_ENABLED", "1") == "1"
    tts_cooldown_ms: int = int(os.environ.get("TTS_COOLDOWN_MS", "900"))
    min_transcript_chars: int = int(os.environ.get("MIN_TRANSCRIPT_CHARS", "8"))
    min_audio_peak: float = float(os.environ.get("MIN_AUDIO_PEAK", "0.010"))

    # STT
    stt_enabled: bool = os.environ.get("STT_ENABLED", "1") == "1"
    whisper_model: str = os.environ.get("WHISPER_MODEL", "base.en")
    whisper_device: str = os.environ.get("WHISPER_DEVICE", "cpu")
    whisper_compute_type: str = os.environ.get("WHISPER_COMPUTE_TYPE", "int8")
    sample_rate: int = int(os.environ.get("VOICE_SAMPLE_RATE", "16000"))
    input_device: Optional[int] = None

    # Recording / VAD
    utterance_seconds: float = float(os.environ.get("UTTERANCE_SECONDS", "6.0"))
    vad_enabled: bool = os.environ.get("VAD_ENABLED", "0") == "1"
    vad_threshold: float = float(os.environ.get("VAD_THRESHOLD", "0.55"))
    silence_ms: int = int(os.environ.get("SILENCE_MS", "900"))
    max_record_seconds: int = int(os.environ.get("MAX_RECORD_SECONDS", "18"))

    # RAG
    rag_top_k: int = int(os.environ.get("RAG_TOP_K", "5"))
    chunk_chars: int = int(os.environ.get("RAG_CHUNK_CHARS", "1200"))
    chunk_overlap: int = int(os.environ.get("RAG_CHUNK_OVERLAP", "180"))
    embedding_model: str = os.environ.get("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    use_faiss: bool = os.environ.get("USE_FAISS", "1") == "1"

    # Web tools
    web_search_enabled: bool = os.environ.get("WEB_SEARCH_ENABLED", "1") == "1"
    max_web_results: int = int(os.environ.get("MAX_WEB_RESULTS", "5"))
    trust_env: bool = os.environ.get("TRUST_ENV", "1") == "1"  # Important for corporate/proxy envs


CFG = AppConfig()


# ----------------------------- Utilities -----------------------------

def clean_text(s: str) -> str:
    s = s or ""
    s = re.sub(r"\r\n?", "\n", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def safe_print(text: str) -> None:
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        print(text.encode("utf-8", errors="replace").decode("utf-8"), flush=True)


def now_ms() -> int:
    return int(time.time() * 1000)


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_wav(path: Path, audio_float32: np.ndarray, sample_rate: int) -> None:
    audio = np.clip(audio_float32, -1.0, 1.0)
    pcm = (audio * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


# ----------------------------- Ollama LLM -----------------------------

class OllamaClient:
    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.session = requests.Session()
        self.session.trust_env = cfg.trust_env

    def health(self) -> bool:
        try:
            r = self.session.get(f"{self.cfg.ollama_base_url}/api/tags", timeout=5)
            return r.status_code == 200
        except Exception as e:
            log.warning("Ollama health check failed: %s", e)
            return False

    def generate(self, prompt: str, system: Optional[str] = None) -> str:
        payload = {
            "model": self.cfg.llm_model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": self.cfg.llm_temperature},
        }
        if system:
            payload["system"] = system
        try:
            r = self.session.post(
                f"{self.cfg.ollama_base_url}/api/generate",
                json=payload,
                timeout=self.cfg.llm_timeout_sec,
            )
            r.raise_for_status()
            return clean_text(r.json().get("response", ""))
        except Exception as e:
            return f"Ollama call failed: {e}"


# ----------------------------- Tool: DuckDuckGo -----------------------------

class DuckDuckGoTool:
    name = "duckduckgo_search"

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg

    def search(self, query: str, max_results: Optional[int] = None) -> str:
        if not self.cfg.web_search_enabled:
            return "DuckDuckGo search is disabled by WEB_SEARCH_ENABLED=0."
        max_results = max_results or self.cfg.max_web_results
        try:
            from ddgs import DDGS
            rows = []
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=max_results):
                    title = r.get("title") or "Untitled"
                    href = r.get("href") or r.get("url") or ""
                    body = r.get("body") or r.get("snippet") or ""
                    rows.append(f"- {title}\n  URL: {href}\n  Snippet: {body}")
            return "\n".join(rows) if rows else "No DuckDuckGo results found."
        except Exception as e:
            return f"DuckDuckGo search failed: {e}"


# ----------------------------- Tool: Wikipedia -----------------------------

class WikiTool:
    name = "wikipedia_lookup"

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.session = requests.Session()
        self.session.trust_env = cfg.trust_env
        self.session.headers.update({"User-Agent": "voice-ai-v3.7/1.0"})

    def lookup(self, query: str) -> str:
        title = query.strip().replace(" ", "_")
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
        try:
            r = self.session.get(url, timeout=15)
            if r.status_code == 404:
                return f"No Wikipedia summary found for: {query}"
            r.raise_for_status()
            data = r.json()
            extract = data.get("extract") or ""
            page_url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
            if not extract:
                return f"Wikipedia returned no extract for: {query}"
            return f"Title: {data.get('title', query)}\nURL: {page_url}\nSummary: {extract}"
        except Exception as e:
            return f"Wikipedia lookup failed: {e}"


# ----------------------------- Tool: RAG -----------------------------

@dataclass
class Chunk:
    id: str
    source: str
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)


class DocumentLoader:
    SUPPORTED = {".pdf", ".txt", ".md", ".docx"}

    @staticmethod
    def load(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader
            except Exception:
                from PyPDF2 import PdfReader  # type: ignore
            reader = PdfReader(str(path))
            pages = []
            for i, page in enumerate(reader.pages):
                try:
                    pages.append(f"\n[Page {i+1}]\n" + (page.extract_text() or ""))
                except Exception:
                    pages.append(f"\n[Page {i+1}]\n")
            return "\n".join(pages)
        if suffix == ".docx":
            from docx import Document
            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs)
        return ""


class RAGStore:
    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.chunks: List[Chunk] = []
        self.embedder = None
        self.index = None
        self.embeddings: Optional[np.ndarray] = None
        self.manifest_path = RAG_INDEX_DIR / "manifest.json"
        self.chunks_path = RAG_INDEX_DIR / "chunks.json"
        self.embeddings_path = RAG_INDEX_DIR / "embeddings.npy"
        self.faiss_path = RAG_INDEX_DIR / "faiss.index"
        self._load_index_if_available()

    def _chunk_text(self, source: str, text: str) -> List[Chunk]:
        text = clean_text(text)
        chunks: List[Chunk] = []
        if not text:
            return chunks
        step = max(200, self.cfg.chunk_chars - self.cfg.chunk_overlap)
        for start in range(0, len(text), step):
            piece = text[start:start + self.cfg.chunk_chars]
            if len(piece.strip()) < 80:
                continue
            cid = hashlib.sha1(f"{source}:{start}:{piece[:80]}".encode("utf-8", errors="ignore")).hexdigest()[:16]
            chunks.append(Chunk(id=cid, source=source, text=piece, metadata={"start": start}))
        return chunks

    def _get_embedder(self):
        if self.embedder is not None:
            return self.embedder
        try:
            from sentence_transformers import SentenceTransformer
            self.embedder = SentenceTransformer(self.cfg.embedding_model)
            return self.embedder
        except Exception as e:
            log.warning("sentence-transformers unavailable. RAG will use lexical fallback. Error: %s", e)
            return None

    def _load_index_if_available(self) -> None:
        try:
            if self.chunks_path.exists():
                raw = json.loads(self.chunks_path.read_text(encoding="utf-8"))
                self.chunks = [Chunk(**x) for x in raw]
            if self.embeddings_path.exists():
                self.embeddings = np.load(str(self.embeddings_path))
            if self.cfg.use_faiss and self.faiss_path.exists():
                try:
                    import faiss
                    self.index = faiss.read_index(str(self.faiss_path))
                except Exception as e:
                    log.warning("Could not load FAISS index: %s", e)
            if self.chunks:
                log.info("Loaded RAG index with %d chunks.", len(self.chunks))
        except Exception as e:
            log.warning("Could not load existing RAG index: %s", e)

    def build_index(self, force: bool = False) -> str:
        files = [p for p in KNOWLEDGE_DIR.rglob("*") if p.is_file() and p.suffix.lower() in DocumentLoader.SUPPORTED]
        if not files:
            self.chunks = []
            return f"No knowledge files found. Put PDFs/TXT/MD/DOCX into: {KNOWLEDGE_DIR}"

        manifest = {str(p.relative_to(KNOWLEDGE_DIR)): {"sha256": file_hash(p), "mtime": p.stat().st_mtime} for p in files}
        old_manifest = {}
        if self.manifest_path.exists():
            try:
                old_manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            except Exception:
                old_manifest = {}
        if not force and old_manifest == manifest and self.chunks:
            return f"RAG index is already current: {len(self.chunks)} chunks from {len(files)} files."

        log.info("Building RAG index from %d files...", len(files))
        chunks: List[Chunk] = []
        for p in files:
            try:
                text = DocumentLoader.load(p)
                rel = str(p.relative_to(KNOWLEDGE_DIR))
                chunks.extend(self._chunk_text(rel, text))
                log.info("Indexed source: %s", rel)
            except Exception as e:
                log.warning("Failed loading %s: %s", p, e)
        self.chunks = chunks
        self.chunks_path.write_text(json.dumps([c.__dict__ for c in chunks], ensure_ascii=False, indent=2), encoding="utf-8")
        self.manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        embedder = self._get_embedder()
        if embedder and chunks:
            texts = [c.text for c in chunks]
            embs = embedder.encode(texts, normalize_embeddings=True, show_progress_bar=True)
            self.embeddings = np.asarray(embs, dtype="float32")
            np.save(str(self.embeddings_path), self.embeddings)
            if self.cfg.use_faiss:
                try:
                    import faiss
                    dim = self.embeddings.shape[1]
                    self.index = faiss.IndexFlatIP(dim)
                    self.index.add(self.embeddings)
                    faiss.write_index(self.index, str(self.faiss_path))
                except Exception as e:
                    log.warning("FAISS build failed; numpy search will be used. Error: %s", e)
                    self.index = None
        return f"Built RAG index: {len(chunks)} chunks from {len(files)} files."

    def _lexical_search(self, query: str, top_k: int) -> List[Tuple[float, Chunk]]:
        q_terms = set(re.findall(r"[a-zA-Z0-9_]+", query.lower()))
        if not q_terms:
            return []
        scored = []
        for c in self.chunks:
            text = c.text.lower()
            score = sum(1 for t in q_terms if t in text) / max(len(q_terms), 1)
            if score > 0:
                scored.append((score, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:top_k]

    def search(self, query: str, top_k: Optional[int] = None) -> str:
        top_k = top_k or self.cfg.rag_top_k
        if not self.chunks:
            msg = self.build_index(force=False)
            if not self.chunks:
                return msg

        embedder = self._get_embedder()
        results: List[Tuple[float, Chunk]] = []
        if embedder and self.embeddings is not None and len(self.embeddings) == len(self.chunks):
            try:
                q = embedder.encode([query], normalize_embeddings=True)
                q = np.asarray(q, dtype="float32")
                if self.index is not None:
                    scores, idxs = self.index.search(q, top_k)
                    for score, idx in zip(scores[0].tolist(), idxs[0].tolist()):
                        if idx >= 0:
                            results.append((float(score), self.chunks[idx]))
                else:
                    sims = (self.embeddings @ q[0]).astype(float)
                    idxs = np.argsort(-sims)[:top_k]
                    results = [(float(sims[i]), self.chunks[int(i)]) for i in idxs]
            except Exception as e:
                log.warning("Vector RAG search failed, falling back to lexical: %s", e)
                results = self._lexical_search(query, top_k)
        else:
            results = self._lexical_search(query, top_k)

        if not results:
            return "No relevant local RAG context found."

        lines = []
        for i, (score, c) in enumerate(results, 1):
            excerpt = clean_text(c.text)
            if len(excerpt) > 900:
                excerpt = excerpt[:900] + "..."
            lines.append(f"[RAG {i}] source={c.source} score={score:.3f}\n{excerpt}")
        return "\n\n".join(lines)


# ----------------------------- Agent Router -----------------------------

@dataclass
class ToolDecision:
    route: str
    query: str
    reason: str


class AgentRouter:
    """Lightweight deterministic + LLM-assisted routing.

    Routes:
    - rag: local documents / PDFs / knowledge folder
    - search: latest/current/web/internet queries
    - wiki: encyclopedia/general concept lookup
    - multi: combine RAG + search + wiki when useful
    - llm: direct answer
    """

    def __init__(self, llm: OllamaClient, rag: RAGStore, ddg: DuckDuckGoTool, wiki: WikiTool, cfg: AppConfig):
        self.llm = llm
        self.rag = rag
        self.ddg = ddg
        self.wiki = wiki
        self.cfg = cfg

    def decide(self, user_text: str) -> ToolDecision:
        text = user_text.strip()
        low = text.lower()

        # Explicit slash commands have priority.
        if low.startswith("/rag "):
            return ToolDecision("rag", text[5:].strip(), "explicit /rag command")
        if low.startswith("/search "):
            return ToolDecision("search", text[8:].strip(), "explicit /search command")
        if low.startswith("/wiki "):
            return ToolDecision("wiki", text[6:].strip(), "explicit /wiki command")

        rag_terms = ["pdf", "document", "doc", "knowledge", "file", "summarise", "summarize", "read this", "local", "manual", "guide"]
        search_terms = ["latest", "today", "current", "recent", "news", "search", "internet", "web", "weather", "release", "version"]
        wiki_terms = ["what is", "who is", "explain", "definition of", "overview of"]

        wants_rag = any(t in low for t in rag_terms)
        wants_search = any(t in low for t in search_terms)
        wants_wiki = any(t in low for t in wiki_terms)

        if wants_rag and wants_search:
            return ToolDecision("multi", text, "needs local docs and fresh web context")
        if wants_rag:
            return ToolDecision("rag", text, "mentions local documents/PDF/knowledge")
        if wants_search:
            return ToolDecision("search", text, "mentions latest/current/web/search")
        if wants_wiki and len(text.split()) <= 12:
            # For simple concept questions, wiki can ground the answer.
            q = re.sub(r"^(what is|who is|explain|definition of|overview of)\s+", "", low).strip(" ?") or text
            return ToolDecision("wiki", q, "simple encyclopedia-style lookup")
        return ToolDecision("llm", text, "default conversational route")

    def answer(self, user_text: str) -> Tuple[str, ToolDecision]:
        decision = self.decide(user_text)
        route = decision.route
        q = decision.query

        system = (
            "You are a helpful local voice AI assistant. Be concise but practical. "
            "When tool context is provided, ground the answer in that context. "
            "If the context is insufficient, say so clearly."
        )

        if route == "rag":
            ctx = self.rag.search(q)
            prompt = f"User question:\n{user_text}\n\nLocal RAG context:\n{ctx}\n\nAnswer using the local context. Include source file names when useful."
            return self.llm.generate(prompt, system), decision

        if route == "search":
            ctx = self.ddg.search(q)
            prompt = f"User question:\n{user_text}\n\nDuckDuckGo results:\n{ctx}\n\nAnswer using the search results. Mention uncertainty if results are weak."
            return self.llm.generate(prompt, system), decision

        if route == "wiki":
            ctx = self.wiki.lookup(q)
            prompt = f"User question:\n{user_text}\n\nWikipedia context:\n{ctx}\n\nAnswer clearly and briefly."
            return self.llm.generate(prompt, system), decision

        if route == "multi":
            rag_ctx = self.rag.search(q)
            web_ctx = self.ddg.search(q)
            wiki_ctx = self.wiki.lookup(q)
            prompt = (
                f"User question:\n{user_text}\n\n"
                f"Local RAG context:\n{rag_ctx}\n\n"
                f"DuckDuckGo results:\n{web_ctx}\n\n"
                f"Wikipedia context:\n{wiki_ctx}\n\n"
                "Synthesize a grounded answer. Prefer local RAG for user's documents, web for latest facts, Wiki for definitions."
            )
            return self.llm.generate(prompt, system), decision

        return self.llm.generate(user_text, system), decision


# ----------------------------- TTS Piper -----------------------------

class PiperTTS:
    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.proc_lock = threading.Lock()
        self.current_proc: Optional[subprocess.Popen] = None
        self.muted = False
        self.is_speaking = False
        self.last_spoke_at_ms = 0

    def available(self) -> bool:
        if not self.cfg.tts_enabled:
            return False
        if not shutil.which(self.cfg.piper_exe) and not Path(self.cfg.piper_exe).exists():
            log.warning("Piper executable not found: %s", self.cfg.piper_exe)
            return False
        if not Path(self.cfg.piper_model).exists():
            log.warning("Piper model not found: %s", self.cfg.piper_model)
            return False
        return True

    def interrupt(self) -> None:
        with self.proc_lock:
            p = self.current_proc
            if p and p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass

    def recently_spoke(self) -> bool:
        if not self.cfg.echo_guard_enabled:
            return False
        return self.is_speaking or ((now_ms() - self.last_spoke_at_ms) < self.cfg.tts_cooldown_ms)

    def speak(self, text: str) -> None:
        if self.muted or not self.available() or not text.strip():
            return
        if self.cfg.allow_barge_in:
            self.interrupt()
        self.is_speaking = True
        out_wav = TMP_DIR / f"tts_{now_ms()}.wav"
        cmd = [self.cfg.piper_exe, "--model", self.cfg.piper_model, "--output_file", str(out_wav)]
        try:
            with self.proc_lock:
                self.current_proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                _, err = self.current_proc.communicate(input=text, timeout=90)
                if self.current_proc.returncode != 0:
                    log.warning("Piper failed: %s", err)
                    return
            self._play_wav(out_wav)
        except subprocess.TimeoutExpired:
            self.interrupt()
            log.warning("Piper timed out.")
        except Exception as e:
            log.warning("TTS failed: %s", e)
        finally:
            self.is_speaking = False
            self.last_spoke_at_ms = now_ms()
            try:
                out_wav.unlink(missing_ok=True)
            except Exception:
                pass

    def _play_wav(self, wav_path: Path) -> None:
        # Try sounddevice/soundfile first, then Windows PowerShell fallback.
        try:
            import sounddevice as sd
            import soundfile as sf
            data, sr = sf.read(str(wav_path), dtype="float32")
            sd.play(data, sr)
            sd.wait()
            return
        except Exception as e:
            log.debug("sounddevice playback failed: %s", e)
        if os.name == "nt":
            ps = f"(New-Object Media.SoundPlayer '{str(wav_path)}').PlaySync();"
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            for player in ["aplay", "paplay", "ffplay"]:
                if shutil.which(player):
                    if player == "ffplay":
                        subprocess.run([player, "-nodisp", "-autoexit", str(wav_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        subprocess.run([player, str(wav_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    break


# ----------------------------- STT Faster Whisper -----------------------------

class FasterWhisperSTT:
    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.model = None

    def available(self) -> bool:
        if not self.cfg.stt_enabled:
            return False
        try:
            import sounddevice  # noqa: F401
            from faster_whisper import WhisperModel  # noqa: F401
            return True
        except Exception as e:
            log.warning("STT unavailable: %s", e)
            return False

    def load(self) -> None:
        if self.model is not None:
            return
        from faster_whisper import WhisperModel
        log.info("Loading Whisper model: %s", self.cfg.whisper_model)
        self.model = WhisperModel(self.cfg.whisper_model, device=self.cfg.whisper_device, compute_type=self.cfg.whisper_compute_type)

    def record_fixed(self) -> Optional[Path]:
        import sounddevice as sd
        seconds = self.cfg.utterance_seconds
        log.info("Listening for %.1fs. Speak now, or type a command.", seconds)
        audio = sd.rec(int(seconds * self.cfg.sample_rate), samplerate=self.cfg.sample_rate, channels=1, dtype="float32", device=self.cfg.input_device)
        sd.wait()
        audio = audio.reshape(-1)
        if float(np.max(np.abs(audio))) < self.cfg.min_audio_peak:
            return None
        path = TMP_DIR / f"mic_{now_ms()}.wav"
        write_wav(path, audio, self.cfg.sample_rate)
        return path

    def transcribe_audio(self, wav_path: Path) -> str:
        self.load()
        assert self.model is not None
        segments, _info = self.model.transcribe(str(wav_path), beam_size=5, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
        return clean_text(text)


# ----------------------------- Runtime App -----------------------------

class VoiceAIApp:
    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.llm = OllamaClient(cfg)
        self.rag = RAGStore(cfg)
        self.ddg = DuckDuckGoTool(cfg)
        self.wiki = WikiTool(cfg)
        self.agent = AgentRouter(self.llm, self.rag, self.ddg, self.wiki, cfg)
        self.tts = PiperTTS(cfg)
        self.stt = FasterWhisperSTT(cfg)
        self.in_q: "queue.Queue[str]" = queue.Queue()
        self.stop_event = threading.Event()
        self.voice_enabled = cfg.stt_enabled

    def banner(self) -> None:
        safe_print(f"\n=== {APP_NAME} ===")
        safe_print(f"Ollama: {self.cfg.ollama_base_url} | model={self.cfg.llm_model}")
        safe_print(f"Knowledge folder: {KNOWLEDGE_DIR}")
        safe_print("Type /help for commands. Type /quit to exit. Echo guard is ON by default.\n")

    def handle_command(self, text: str) -> bool:
        low = text.lower().strip()
        if low in {"/quit", "/exit", "q", "quit", "exit"}:
            self.stop_event.set()
            return True
        if low == "/help":
            safe_print("""
Commands:
  /help                 Show this help
  /tools                Show tool status
  /reindex              Rebuild local RAG index from ./knowledge
  /rag <question>       Force local RAG over PDFs/TXT/MD/DOCX
  /search <query>       Force DuckDuckGo search
  /wiki <topic>         Force Wikipedia lookup
  /mute                 Disable TTS output
  /unmute               Enable TTS output
  /voice on|off         Enable/disable microphone loop
  /echo on|off           Enable/disable echo guard
  /echo status           Show echo guard status
  /quit                 Exit
""".strip())
            return True
        if low == "/tools":
            safe_print(self.tools_status())
            return True
        if low == "/reindex":
            safe_print(self.rag.build_index(force=True))
            return True
        if low == "/mute":
            self.tts.muted = True
            safe_print("TTS muted.")
            return True
        if low == "/unmute":
            self.tts.muted = False
            safe_print("TTS unmuted.")
            return True
        if low == "/voice on":
            self.voice_enabled = True
            safe_print("Voice input enabled.")
            return True
        if low == "/voice off":
            self.voice_enabled = False
            safe_print("Voice input disabled. Keyboard still works.")
            return True
        if low == "/echo on":
            self.cfg.echo_guard_enabled = True
            safe_print("Echo guard enabled.")
            return True
        if low == "/echo off":
            self.cfg.echo_guard_enabled = False
            safe_print("Echo guard disabled.")
            return True
        if low == "/echo status":
            safe_print(f"Echo guard={self.cfg.echo_guard_enabled}, speaking={self.tts.is_speaking}, cooldown_ms={self.cfg.tts_cooldown_ms}, min_chars={self.cfg.min_transcript_chars}, min_peak={self.cfg.min_audio_peak}")
            return True
        return False

    def tools_status(self) -> str:
        return "\n".join([
            "Tool status:",
            f"  Ollama health: {'OK' if self.llm.health() else 'FAILED'}",
            f"  RAG chunks: {len(self.rag.chunks)} | knowledge={KNOWLEDGE_DIR}",
            f"  DuckDuckGo: {'enabled' if self.cfg.web_search_enabled else 'disabled'} | package=ddgs required",
            f"  Wiki: enabled via Wikipedia REST | trust_env={self.cfg.trust_env}",
            f"  STT: {'enabled' if self.cfg.stt_enabled else 'disabled'} | model={self.cfg.whisper_model}",
            f"  TTS: {'enabled' if self.cfg.tts_enabled else 'disabled'} | piper_model={self.cfg.piper_model}",
            f"  Echo guard: {'enabled' if self.cfg.echo_guard_enabled else 'disabled'} | speaking={self.tts.is_speaking} | cooldown_ms={self.cfg.tts_cooldown_ms}",
        ])

    def keyboard_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                text = input("⌨️  You: ").strip()
                if text:
                    self.in_q.put(text)
            except (EOFError, KeyboardInterrupt):
                self.stop_event.set()
                break

    def voice_loop(self) -> None:
        if not self.stt.available():
            log.warning("Voice loop disabled because STT dependencies are not available.")
            return
        try:
            self.stt.load()
        except Exception as e:
            log.warning("Could not load STT; voice loop disabled: %s", e)
            return
        while not self.stop_event.is_set():
            if not self.voice_enabled:
                time.sleep(0.3)
                continue
            if self.cfg.echo_guard_enabled and self.tts.recently_spoke():
                time.sleep(0.15)
                continue
            try:
                wav = self.stt.record_fixed()
                if not wav:
                    continue
                text = self.stt.transcribe_audio(wav)
                try:
                    wav.unlink(missing_ok=True)
                except Exception:
                    pass
                if text:
                    if self.cfg.echo_guard_enabled:
                        if self.tts.recently_spoke():
                            log.info("Echo guard suppressed transcript while/after TTS: %s", text)
                            continue
                        if len(text.strip()) < self.cfg.min_transcript_chars:
                            log.info("Echo guard suppressed short transcript: %s", text)
                            continue
                        echo_like = [
                            "thanks for watching", "thank you for watching", "subscribe",
                            "what's on your mind", "provide more context",
                            "different ideas on how to respond",
                        ]
                        low_text = text.lower()
                        if any(p in low_text for p in echo_like):
                            log.info("Echo guard suppressed likely self-echo transcript: %s", text)
                            continue
                    safe_print(f"🎤 You said: {text}")
                    # Barge-in: interrupt current TTS when new speech is detected.
                    if self.cfg.allow_barge_in:
                        self.tts.interrupt()
                    self.in_q.put(text)
            except Exception:
                log.exception("Voice input loop failed.")
                time.sleep(1)

    def process_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                text = self.in_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if self.handle_command(text):
                continue
            safe_print("🤔 Thinking...")
            try:
                answer, decision = self.agent.answer(text)
                safe_print(f"🧭 Route: {decision.route} ({decision.reason})")
                safe_print(f"🤖 Assistant: {answer}\n")
                threading.Thread(target=self.tts.speak, args=(answer,), daemon=True).start()
            except Exception as e:
                log.exception("Agent failed")
                safe_print(f"Assistant error: {e}")

    def run(self) -> None:
        self.banner()
        # Build/load RAG index once at startup if knowledge exists.
        try:
            if any(KNOWLEDGE_DIR.rglob("*")):
                safe_print(self.rag.build_index(force=False))
        except Exception as e:
            log.warning("Startup RAG indexing failed: %s", e)

        threads = [
            threading.Thread(target=self.keyboard_loop, daemon=True),
            threading.Thread(target=self.process_loop, daemon=True),
        ]
        if self.cfg.stt_enabled:
            threads.append(threading.Thread(target=self.voice_loop, daemon=True))
        for t in threads:
            t.start()

        try:
            while not self.stop_event.is_set():
                time.sleep(0.3)
        except KeyboardInterrupt:
            self.stop_event.set()
        finally:
            self.tts.interrupt()
            safe_print("Goodbye.")


def main() -> None:
    # Graceful Ctrl+C
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    app = VoiceAIApp(CFG)
    app.run()


if __name__ == "__main__":
    main()
