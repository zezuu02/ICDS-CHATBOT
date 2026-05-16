# ICS Chat System

A multi-user TCP group chat application built in Python, featuring Shakespeare sonnet retrieval, message indexing, AI image generation, NLP keyword extraction, and real-time sentiment analysis.

---

## Team

| Person | Spec Role | Core Files | Bonus Topic |
|--------|-----------|------------|-------------|
| **Shaheer (A / Wen)** | UP1 — Indexer | `indexer.py` | AI Image Generation |
| **Martin (B / Joyce)** | UP2 — Group Management | `chat_group.py` | NLP Keyword Extraction |
| **Bidhan (C / zz)** | UP3 — Server + Client SM | `chat_server.py`, `client_state_machine.py` | Sentiment Analysis |

---

## Architecture

```
chat_cmdl_client.py          ← CLI entry point
  └── chat_client_class.py   ← Client loop, login/signup flow
        └── client_state_machine.py  ← S_OFFLINE → S_LOGGEDIN → S_CHATTING
              └── bonus_features.py  ← Image gen, keywords, sentiment

chat_server.py               ← Server (select-based multiplexed)
  ├── chat_group.py          ← Group membership management
  ├── indexer.py             ← Per-user message index + Shakespeare PIndex
  └── chat_auth.py           ← SQLite user registration & authentication

chat_utils.py                ← Shared constants, mysend/myrecv, menu
chat_game.py                 ← Tic Tac Toe game window
```

---

## Setup

### 1. Install dependencies

```bash
pip install customtkinter textblob openai groq requests
python -m textblob.download_corpora          # downloads NLTK data for TextBlob
```

Optional (for Hume AI sentiment):
```bash
pip install hume
```

### 2. Configure API keys

Copy `.env.example` to `.env` and fill in your keys, or export them in your shell:

```bash
# Windows
set OPENAI_API_KEY=sk-...
set GROQ_API_KEY=gsk_...
set GROQ_MODEL=openai/gpt-oss-120b      # default — change if needed
set HUME_API_KEY=...                    # optional; TextBlob used if not set

# Linux / Mac
export OPENAI_API_KEY=sk-...
export GROQ_API_KEY=gsk_...
export GROQ_MODEL=openai/gpt-oss-120b
export HUME_API_KEY=...
```

### 3. Run

Start the server in one terminal:
```bash
python chat_server.py
```

**GUI client** (recommended — Discord-style dark UI):
```bash
python chat_gui_client.py
python chat_gui_client.py -d <server-ip>   # remote server
```

**CLI client** (original terminal-based):
```bash
python chat_cmdl_client.py
python chat_cmdl_client.py -d <server-ip>
---

```

---

## AI Model Integration 🤖

This chat system supports integration with different AI models.  
You can choose a backend based on your hardware, performance needs, or API access.

---

### Option 1 — Local Models (Ollama)
### Optuon 2 -OpenaAI(ChatGpt)

Run models locally using Ollama.

#### Install Ollama
https://ollama.com/download

#### Pull and run a model
```bash
ollama pull llama3.1
ollama run llama3.1





## Login & Signup

When you start the client you will be prompted:

```
Welcome to ICS Chat
Login or signup? Enter "l" to login, "s" to signup:
```

- **First time**: enter `s` → choose a username → choose a password
- **Returning**: enter `l` → enter username → enter password

Credentials are stored in `chat_users.db` (SQLite, auto-created on first run).  
Passwords are stored as `SHA-256(salt + password)` — never in plain text.

---

## Commands (while logged in)

| Command | Description |
|---------|-------------|
| `time` | Show current server time |
| `who` | List all connected users and active chat groups |
| `c <peer>` | Connect to `<peer>` and start chatting |
| `? <term>` | Search your personal chat history for `<term>` |
| `p <N>` | Display Shakespeare Sonnet number N (e.g. `p 18`) |
| `img <prompt>` | Generate an AI image via OpenAI DALL-E 3 |
| `keywords` | Extract keywords + summary from this session's chat (Groq GPT-OSS 120B) |
| `ttt` | Start Tic Tac Toe with your current one-to-one chat peer |
| `@Qilin <message>` | Ask the chatbot to answer in the chat |
| `botpersonality <style>` | Change Qilin AI’s response style/personality |
| `bye` | Disconnect from current chat group (returns to menu) |
| `q` | Quit the chat system |



### While chatting

Type any message and press Enter to send.  
After each incoming message you will see an automatic sentiment label, e.g.:

```
Wen: I love this project!
  [😊 Joy (Hume AI)]
```

---

## Bonus Features

### Chatbot — Qilin AI

Press **Add Qilin AI** in the GUI sidebar, then mention `@Qilin` to ask the AI client a question. The client keeps conversation history for the chat room, sends that context to Qilin AI, displays the reply locally, and forwards the bot reply into the current chat so other connected users can see it. Qilin AI is prompted to understand the ICDS course context at NYU Shanghai, including the Python socket chat-system project, GUI, chatbot, and Tic Tac Toe game.

Use `botpersonality <style>` to change Qilin AI’s tone for later replies.

```
> botpersonality concise and funny
Qilin AI personality set to: concise and funny
> @Qilin explain the project in one sentence
Qilin AI: This is a socket-based ICDS chat app with a GUI, AI client, and multiplayer Tic Tac Toe.
```

---

### Person A — AI Image Generation (OpenAI DALL-E 3)

**Command**: `img <prompt>`

Calls the OpenAI DALL-E 3 API and returns a URL to the generated image.

```
> img a cat wearing a graduation cap in a library
Generating image: "a cat wearing a graduation cap in a library"...
Image URL: https://oaidalleapiprodscus.blob.core.windows.net/...
```

**Requires**: `OPENAI_API_KEY` environment variable.

---

### Person B — NLP Keyword Extraction (Groq GPT-OSS 120B)

**Command**: `keywords`

Sends your accumulated chat session history to the Groq API (model: `openai/gpt-oss-120b`) and returns:
- Top 5 keywords from the conversation
- A one-sentence summary

```
> keywords
Analyzing chat history...
Keywords: project, deadline, meeting, code, review
Summary: The team discussed the upcoming code review deadline and project progress.
```

**Requires**: `GROQ_API_KEY`.  
**Model**: `openai/gpt-oss-120b` (MoE, 120B total params, ~500 tok/s on Groq).  
Override model: `set GROQ_MODEL=llama-3.3-70b-versatile`

---

### Person C — Sentiment Analysis (Hume AI + TextBlob fallback)

Runs **automatically** after every incoming chat message.

**Primary**: [Hume AI Expression Measurement API](https://dev.hume.ai/docs) — returns the top detected emotion (e.g. Joy, Sadness, Anger) with an emoji.  
**Fallback**: TextBlob polarity score (offline, no API key needed).

| Sentiment | Display |
|-----------|---------|
| Positive | `😊 Joy (Hume AI)` |
| Negative | `😡 Anger (Hume AI)` |
| Neutral | `😐 Contemplation (Hume AI)` |
| Fallback | `😊 Positive` / `😐 Neutral` / `😡 Negative` |

**Requires**: `HUME_API_KEY` for Hume AI; falls back to TextBlob automatically if not set.

---

### Online Game — Multiplayer Tic Tac Toe

**Command**: `ttt`

Connect to one peer with `c <peer>`, then type `ttt` or press the **Tic Tac Toe** button in the GUI. Both clients get a graphical board window. The server stores the board, validates turns and occupied squares, checks win/draw conditions, and broadcasts each updated board state to both players. The `O` marker uses NYU Shanghai violet.

---

## File Reference

| File | Description |
|------|-------------|
| `chat_server.py` | TCP server using `select` for multiplexing |
| `chat_client_class.py` | Client socket + threading for console input |
| `client_state_machine.py` | State machine: OFFLINE → LOGGEDIN → CHATTING |
| `chat_group.py` | Group membership: join/leave/connect/disconnect |
| `indexer.py` | Word index for chat history + Shakespeare PIndex |
| `chat_auth.py` | SQLite user DB with salted SHA-256 passwords |
| `chat_bot.py` | A simple chatbot that uses Langgraph models and local LLM. |
| `bonus_features.py` | OpenAI DALL-E, Groq LLM, Hume AI integrations |
| `chat_game.py` | Tkinter Tic Tac Toe game window |
| `chat_utils.py` | Shared constants, `mysend`, `myrecv`, menu text |
| `chat_gui_client.py` | CustomTkinter GUI client with login form + slash autocomplete |
| `chat_cmdl_client.py` | CLI entry point (original terminal-based) |
| `AllSonnets.txt` | Full text of Shakespeare's 154 sonnets |
| `roman.txt.pk` | Pickle of int→Roman numeral mapping |
| `.env.example` | Template for API key environment variables |

---

## Database

`chat_users.db` is created automatically in the project directory on first run.

Schema:
```sql
CREATE TABLE users (
    username     TEXT PRIMARY KEY,
    salt         TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

Per-user chat history indices are saved as `<username>.idx` pickle files.

---

## Notes

- The server uses non-blocking `select` — it handles multiple clients with a single thread.
- Chat history is persisted per-user across sessions via pickle index files.
- Sentiment is shown per-message inline; `keywords` operates on the current session buffer only.
- Hume AI batch polling adds up to ~8 s latency per message; TextBlob is instant.
