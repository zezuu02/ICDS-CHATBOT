"""
Bonus features for ICS Chat System.

Person A — AI Image Generation : OpenAI DALL-E 3
Person B — NLP Keyword Extraction: Groq LLM (llama-3.3-70b-versatile by default)
Person C — Sentiment Analysis    : Groq LLM tool call + TextBlob fallback

Required env vars (set in .env or export before running):
  OPENAI_API_KEY   — for image generation
  GROQ_API_KEY     — for keyword extraction + sentiment analysis
  GROQ_MODEL       — Groq model ID (default: llama-3.3-70b-versatile)
"""

import os
import json
import pathlib


def _load_env():
    env_path = pathlib.Path(__file__).parent / ".env"
    try:
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    key = k.strip()
                    if key.startswith("$env:"):
                        key = key[5:]
                    value = v.strip().strip('"').strip("'")
                    os.environ.setdefault(key, value)
    except FileNotFoundError:
        pass

_load_env()

# ---------------------------------------------------------------------------
# Person C — Sentiment Analysis (Groq tool call + TextBlob fallback)
# ---------------------------------------------------------------------------

_SENTIMENT_TOOL = {
    "type": "function",
    "function": {
        "name": "classify_sentiment",
        "description": "Classify the emotion of a chat message.",
        "parameters": {
            "type": "object",
            "properties": {
                "emotion": {
                    "type": "string",
                    "enum": [
                        "joy", "excitement", "love", "pride", "gratitude",
                        "amusement", "flirty", "hope",
                        "anger", "disgust", "contempt", "hatred",
                        "sadness", "grief", "disappointment",
                        "fear", "anxiety", "shock",
                        "sarcasm", "jealousy", "frustration",
                        "boredom", "confusion", "neutral",
                    ],
                    "description": "The single most prominent emotion in the message.",
                },
            },
            "required": ["emotion"],
        },
    },
}

_EMOJI = {
    "joy":            "😄",
    "excitement":     "🤩",
    "love":           "🥰",
    "pride":          "😤",
    "gratitude":      "🙏",
    "amusement":      "😂",
    "flirty":         "😏",
    "hope":           "🌟",
    "anger":          "😠",
    "disgust":        "🤢",
    "contempt":       "😒",
    "hatred":         "😡",
    "sadness":        "😢",
    "grief":          "😭",
    "disappointment": "😞",
    "fear":           "😨",
    "anxiety":        "😰",
    "shock":          "😲",
    "sarcasm":        "🙄",
    "jealousy":       "😤",
    "frustration":    "😤",
    "boredom":        "😑",
    "confusion":      "😕",
    "neutral":        "😐",
}


_SYSTEM_PROMPT = """\
You are an emotion classifier for a chat application. \
Pick the single most prominent emotion from the allowed list. \
Read messages as they are MEANT, not literally — informal spelling, slang, and abbreviations \
are common (e.g. "i hat u" = hatred, "ur ugly" = contempt, "omg no way" = shock or amusement). \
Only pick "neutral" when the message has genuinely no emotional charge. \
Be specific and decisive — never default to neutral for insults, complaints, or strong expressions.\
"""


def _groq_sentiment(text, api_key, model):
    """Call Groq with a tool call to get a specific emotion. Returns display string or None."""
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": f'Classify the emotion of this chat message: "{text}"'},
            ],
            tools=[_SENTIMENT_TOOL],
            tool_choice={"type": "function", "function": {"name": "classify_sentiment"}},
            max_tokens=30,
            temperature=0,
        )
        args = json.loads(response.choices[0].message.tool_calls[0].function.arguments)
        emotion = args.get("emotion", "neutral")
        emoji = _EMOJI.get(emotion, "😐")
        print(f"[sentiment] text={text!r} → emotion={emotion}")
        return f"{emoji} {emotion.capitalize()} (Groq)"
    except Exception as e:
        print(f"[sentiment] Groq call failed: {e}")
        return None


def _textblob_sentiment(text):
    """Offline fallback using TextBlob polarity."""
    try:
        from textblob import TextBlob
        polarity = TextBlob(text).sentiment.polarity
        if polarity > 0.1:
            return "😊 Positive"
        elif polarity < -0.1:
            return "😡 Negative"
        return "😐 Neutral"
    except ImportError:
        return "😐 Neutral"


def analyze_sentiment(text):
    """
    Analyze sentiment using Groq tool call (if GROQ_API_KEY is set), else TextBlob.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
    if api_key:
        result = _groq_sentiment(text, api_key, model)
        if result:
            return result
        print("[sentiment] falling back to TextBlob")
    else:
        print("[sentiment] GROQ_API_KEY not set — using TextBlob")
    return _textblob_sentiment(text)


# ---------------------------------------------------------------------------
# Person A — AI Image Generation (OpenAI DALL-E 3)
# ---------------------------------------------------------------------------

def generate_image(prompt):
    """
    Generate an image from a text prompt using OpenAI DALL-E 3.
    Returns (url, None) on success or (None, error_message) on failure.
    Requires OPENAI_API_KEY environment variable.
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None, "OPENAI_API_KEY not set — export it to enable image generation."
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        response = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            n=1,
        )
        url = response.data[0].url
        return url, None
    except ImportError:
        return None, "openai package not installed — run: pip install openai"
    except Exception as e:
        return None, f"DALL-E error: {e}"


# ---------------------------------------------------------------------------
# Person B — NLP Keyword Extraction (Groq LLM)
# ---------------------------------------------------------------------------

_DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"

_KEYWORD_PROMPT = """\
You are a chat analyst. Read the conversation below and respond ONLY in this exact format (no extra text):

Keywords: word1, word2, word3, word4, word5
Summary: One sentence summarizing the conversation.

Conversation:
{chat_text}"""


def extract_keywords(chat_text):
    """
    Extract top keywords and a one-sentence summary from chat text using Groq LLM.
    Model defaults to llama-3.3-70b-versatile; override with GROQ_MODEL env var.
    Returns (result_string, None) or (None, error_message).
    Requires GROQ_API_KEY environment variable.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return None, "GROQ_API_KEY not set — export it to enable keyword extraction."
    model = os.environ.get("GROQ_MODEL", _DEFAULT_GROQ_MODEL)
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "user", "content": _KEYWORD_PROMPT.format(chat_text=chat_text)}
            ],
            max_tokens=200,
            temperature=0.3,
        )
        result = completion.choices[0].message.content.strip()
        return result, None
    except ImportError:
        return None, "groq package not installed — run: pip install groq"
    except Exception as e:
        return None, f"Groq error: {e}"
