Here’s a **clean, production-ready `README.md`** tailored for your v3.7 repo (structured, shareable with your team 👇).

***

# 🧠 Voice AI v3.7 — Full Duplex + Agent + RAG + Tools

A **local, offline-first voice AI assistant** with:

* 🎤 Speech-to-Text (Whisper / Faster-Whisper)
* 🧠 Local LLM (Ollama)
* 🔊 Text-to-Speech (Piper)
* 🤖 Agent routing (RAG + DuckDuckGo + Wikipedia)
* 📚 Local knowledge (PDF / TXT / DOCX)
* ⚡ Full-duplex threading (voice + typing + TTS in parallel)

***

## 🚀 Features

### Core

* ✅ Voice + keyboard input simultaneously
* ✅ Interrupt (barge-in) support
* ✅ Real-time conversational loop

### 🧠 Agent Intelligence

* ✅ Auto routing engine:
  * **RAG** → local files
  * **DuckDuckGo** → real-time web
  * **Wikipedia** → knowledge grounding
  * **LLM** → general reasoning

### 📚 RAG (Local Knowledge)

* ✅ Supports:
  * PDF
  * TXT / MD
  * DOCX
* ✅ FAISS + embeddings (optional)
* ✅ Fallback lexical search (no dependencies)

***

## 📁 Project Structure

```
voice_ai_v3_7_repo/
│
├── app_realtime_v3_7.py
├── requirements.txt
│
├── models/
│   └── en_US-lessac-medium.onnx   # Piper model
│
├── knowledge/
│   ├── sample.pdf
│   ├── notes.txt
│   └── docs.md
│
├── rag_index/     # auto-generated
├── tmp_audio/     # runtime temp files
```

***

## ⚙️ Installation

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

***

### 2. Install optional (recommended)

```bash
pip install sentence-transformers faiss-cpu
```

***

### 3. Setup Piper model

Download and place:

```
models/en_US-lessac-medium.onnx
```

***

### 4. Ensure Ollama is running

Test:

```bash
curl http://localhost:11434/api/tags
```

***

## ▶️ Run

```bash
python app_realtime_v3_7.py
```

***

## 🎮 Commands (inside app)

| Command           | Description        |
| ----------------- | ------------------ |
| `/help`           | Show help          |
| `/tools`          | Show system status |
| `/reindex`        | Build RAG index    |
| `/rag <query>`    | Force local RAG    |
| `/search <query>` | Force DuckDuckGo   |
| `/wiki <topic>`   | Force Wikipedia    |
| `/mute`           | Disable TTS        |
| `/unmute`         | Enable TTS         |
| `/voice off`      | Disable microphone |
| `/voice on`       | Enable microphone  |
| `/quit`           | Exit               |

***

## 🧠 How Agent Routing Works

```
User Input
   ↓
Agent Router
   ├── RAG (local docs)
   ├── DuckDuckGo (web)
   ├── Wikipedia (knowledge)
   └── LLM (default)
   ↓
Ollama
   ↓
Piper TTS
```

***

## 🧪 Example Queries

### 📚 RAG

```
summarise my ACRES design document
```

### 🌐 Web Search

```
latest ollama version
```

### 📖 Wiki

```
what is retrieval augmented generation
```

### 🧠 LLM

```
explain microservices architecture
```

***

## 🔧 Environment Variables (Optional)

```bash
OLLAMA_MODEL=llama3.2
OLLAMA_BASE_URL=http://127.0.0.1:11434
TTS_ENABLED=1
STT_ENABLED=1
USE_FAISS=1
```

***

## ⚠️ Troubleshooting

### ❌ No audio

* Check mic device / permissions
* Verify `sounddevice` is working

### ❌ TTS not working

* Ensure:

```
piper --model models/en_US-lessac-medium.onnx
```

### ❌ Web search issues

* Set:

```python
trust_env=True
```

(Already enabled for corporate proxy compatibility)

***

## 🧠 Architecture Summary

| Layer     | Technology         |
| --------- | ------------------ |
| STT       | Faster-Whisper     |
| LLM       | Ollama             |
| TTS       | Piper              |
| RAG       | FAISS / embeddings |
| Search    | DuckDuckGo         |
| Knowledge | Wikipedia          |

***

## 🚀 Roadmap (v3.8+)

* ✅ Streaming STT (Silero VAD)
* ✅ Streaming LLM responses
* ✅ Streaming TTS
* ✅ Multi-agent orchestration
* ✅ Voice memory persistence

***

## 📌 Notes

* Fully **offline-capable** except web tools
* Works great with:
  * Llama3
  * Qwen
  * Mistral via Ollama

***

## 🧑‍💻 Credits

Built for **local-first AI experimentation and architecture prototyping**

***

## ✅ Quick Start (TL;DR)

```bash
pip install -r requirements.txt
python app_realtime_v3_7.py
/reindex
```

***

If you want, next step I can also give you:

👉 **README + architecture diagram PDF (shareable for your team / stakeholders)**
