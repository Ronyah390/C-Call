"""AI voice agent for live SIP calls.

After the call is answered, this module takes over the RTP stream:

  caller audio --(energy VAD, turn detection)--> WAV
      --> OpenRouter chat model with audio input (hears + thinks, streamed)
      --> each finished sentence --> Fish Audio S3 TTS via OpenRouter (streamed PCM)
      --> 8 kHz mu-law --> RTP back to the caller

Latency tricks used:
  * the greeting is generated while the phone is still ringing (and cached on disk),
  * the model reply is streamed and spoken sentence by sentence,
  * TTS audio is streamed and played while it is still downloading,
  * the caller can interrupt (barge-in) and the agent stops talking at once.

Pure Python (no audioop / numpy), so it runs on Python 3.13+.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import queue
import re
import struct
import threading
import time
import urllib.error
import urllib.request
import wave
from array import array
from dataclasses import dataclass, field

from audio import SOUNDS_DIR, ensure_dirs

OPENROUTER_BASE = "https://openrouter.ai/api/v1"

DEFAULT_LLM_MODEL = "google/gemini-2.5-flash-lite"      # OpenRouter (needs credit for audio)
DEFAULT_GEMINI_MODEL = "gemini-flash-lite-latest"         # Google AI Studio free tier
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_TTS_MODEL = "fish-audio/s3-pro:free"
DEFAULT_LOCAL_URL = "http://127.0.0.1:8100"
DEFAULT_LOCAL_MODEL = "hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB"
LOCAL_VOICES = ("fish", "openai", "elevenlabs", "gemini", "kokoro", "mms", "parler")
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"   # Bangla + English, ~0.65 s to first audio
DEFAULT_LIVE_MODEL = "gemini-4-live"                  # Gemini Live: native audio in + out on one WebSocket
DEFAULT_ELEVENLABS_MODEL = "eleven_v4_turbo"     # Bangla + English, ~150 ms to first audio
DEFAULT_GREETING = "আসসালামু আলাইকুম! আমি আপনার এআই সহকারী। আপনাকে কীভাবে সাহায্য করতে পারি?"
DEFAULT_SYSTEM_PROMPT = (
    "You are a polite phone assistant for a Bangladeshi business. Speak the caller's language: "
    "simple, natural Bangla by default, plain English if the caller speaks English. "
    "Keep answers very short: usually 1-2 short sentences, because this is a phone call. "
    "Never make up business information; if you don't have it, say a representative will confirm it."
)

_FORMAT_RULES = (
    "\n\nOUTPUT FORMAT (strict, for a live phone call). Write exactly two lines that start with the "
    "literal labels REPLY: and HEARD:, in this order (do not write 'Line 1' or 'Line 2'):\n"
    "REPLY: <your spoken answer, short, natural, no markdown, no emojis, no lists>\n"
    "HEARD: <exact transcript of what the caller just said, in the caller's language>\n"
    "Write REPLY first: it is spoken while you are still writing. Start it with a short phrase.\n"
    "Example:\nREPLY: জি, আমাদের অফিস সকাল দশটা থেকে সন্ধ্যা ছয়টা পর্যন্ত খোলা থাকে।\n"
    "HEARD: আপনাদের অফিস কখন খোলা থাকে?\n"
    "If the audio is only noise/silence, write 'REPLY:' with nothing after it.\n"
    "If the caller says goodbye or the conversation is clearly finished, end your reply with the token [END].\n"
    "NEVER invent business facts (address, prices, phone numbers, offers, stock, delivery times). "
    "If they are not in the KNOWLEDGE BASE, say politely that a representative will confirm it."
)

_PLAIN_RULES = (
    "\n\nThis is a live phone call. The caller's words reach you as text from Bangla speech recognition. "
    "It writes by SOUND, so expect misspellings, and English words or sentences written in Bangla letters "
    "(e.g. 'দুই ইউ নো ওয়াট ইজ স্মার্টফোন' = 'Do you know what is smartphone', 'গেলেক্স' = galaxy). "
    "Always work out the most likely meaning and answer it; do not complain about the wording. "
    "LANGUAGE: answer each turn in ONE language, never mixed. If most of the caller's words are English "
    "(even though they reach you in Bangla letters, like 'ওয়াট ইজ দ্য ক্যাপিটাল অফ বাংলাদেশ'), answer fully "
    "in English, in English letters. Otherwise answer fully in Bangla, and write any English word in Bangla "
    "letters (গ্যালাক্সি, not Galaxy).\n"
    "Write ONLY the words to say: short and natural, no labels, no markdown, no emojis, no lists, "
    "no notes about tone. Usually 1-2 short sentences. Put a comma after the first few words so speech can start early.\n"
    "Start directly with the answer; do not open with filler words like জি/হ্যাঁ/আচ্ছা.\n"
    "General knowledge questions: answer them directly in 1-2 sentences (e.g. explain what a galaxy is); "
    "do not ask 'what do you want to know', and do NOT add anything about a representative to them.\n"
    "Business facts (office hours, address, prices, phone numbers, offers, stock, delivery times) come ONLY from "
    "the KNOWLEDGE BASE. If it is not written there, never guess, not even 'usually': say a representative "
    "will confirm it. Mention a representative ONLY for such business facts.\n"
    "Only if the words are truly meaningless (pure noise), politely ask the caller to say it again "
    "(never end the call for that).\n"
    "Only when the caller says goodbye or clearly wants to finish, say goodbye and end with the token [END]."
)

_REPLY_LABEL = re.compile(r"(?:REPLY|Line\s*2)\s*[:：]\s*", re.I)
_HEARD_LABEL = re.compile(r"(?:HEARD|Line\s*1)\s*[:：]\s*", re.I)


def split_answer(txt: str) -> tuple[str, str]:
    """Split a (possibly still streaming) model answer into (heard, reply).

    Works in either order (REPLY first is requested, HEARD first is tolerated) and with
    'Line 1:/Line 2:' labels when HEARD comes first. The caller's own words are never
    returned as reply text.
    """
    r = _REPLY_LABEL.search(txt)
    h = _HEARD_LABEL.search(txt)
    if r and (not h or r.start() < h.start()):          # REPLY ... HEARD ...
        reply = txt[r.end(): h.start() if h else len(txt)]
        heard = txt[h.end():] if h else ""
    elif h:                                              # HEARD ... REPLY ...
        heard = txt[h.end(): r.start() if r else len(txt)]
        reply = txt[r.end():] if r else ""
    else:
        head = txt.strip().upper()
        if any(lbl.startswith(head) for lbl in ("REPLY:", "HEARD:", "LINE 1:", "LINE 2:")):
            return "", ""                                # a label is still arriving
        return "", txt                                   # model ignored the format: all of it is the reply
    reply = re.sub(r"^\s*REPLY\s*[:：]\s*", "", reply, flags=re.I)
    heard = re.sub(r"^\s*HEARD\s*[:：]\s*", "", heard.strip(), flags=re.I).strip()
    return heard, reply


# ---------------------------------------------------------------------------
# G.711 codec + resampling (pure Python)
# ---------------------------------------------------------------------------

def _ulaw_decode_byte(u: int) -> int:
    u = ~u & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    sample = ((mantissa << 3) + 0x84) << exponent
    sample -= 0x84
    return -sample if sign else sample


def _alaw_decode_byte(a: int) -> int:
    a ^= 0x55
    sign = a & 0x80
    exponent = (a >> 4) & 0x07
    mantissa = a & 0x0F
    if exponent == 0:
        sample = (mantissa << 4) + 8
    else:
        sample = ((mantissa << 4) + 0x108) << (exponent - 1)
    return sample if sign else -sample


ULAW_DECODE = [_ulaw_decode_byte(i) for i in range(256)]
ALAW_DECODE = [_alaw_decode_byte(i) for i in range(256)]

_ULAW_EXP_LUT = [0] * 256
for _i in range(256):
    _v, _e = _i, 0
    while _v > 1:
        _v >>= 1
        _e += 1
    _ULAW_EXP_LUT[_i] = _e


def _ulaw_encode_sample(sample: int) -> int:
    BIAS, CLIP = 0x84, 32635
    sign = 0x80 if sample < 0 else 0
    if sample < 0:
        sample = -sample
    if sample > CLIP:
        sample = CLIP
    sample += BIAS
    exponent = _ULAW_EXP_LUT[(sample >> 7) & 0xFF]
    mantissa = (sample >> (exponent + 3)) & 0x0F
    return ~(sign | (exponent << 4) | mantissa) & 0xFF


# 16-bit linear -> mu-law lookup on the top 14 bits (fast and accurate enough for G.711).
_ULAW_ENCODE_LUT = bytes(_ulaw_encode_sample((i - 8192) << 2) for i in range(16384))


def pcm16_to_ulaw(samples: array) -> bytes:
    lut = _ULAW_ENCODE_LUT
    return bytes(lut[(s >> 2) + 8192] for s in samples)


def decode_g711(payload: bytes, payload_type: int) -> array:
    table = ALAW_DECODE if payload_type == 8 else ULAW_DECODE
    return array("h", (table[b] for b in payload))


class Resampler:
    """Streaming down-sampler (e.g. 44.1 kHz -> 8 kHz) with a box anti-alias filter."""

    def __init__(self, src_rate: int, dst_rate: int = 8000):
        self.step = src_rate / dst_rate
        self.half = max(1, int(self.step / 2))
        self.buf = array("h")
        self.pos = 0.0

    def feed(self, samples: array) -> array:
        self.buf.extend(samples)
        out = array("h")
        buf, step, half = self.buf, self.step, self.half
        n = len(buf)
        pos = self.pos
        while pos + half < n:
            c = int(pos)
            lo = max(0, c - half)
            hi = c + half + 1
            seg = buf[lo:hi]
            out.append(int(sum(seg) / len(seg)))
            pos += step
        keep_from = max(0, int(pos) - half)
        if keep_from:
            del self.buf[:keep_from]
            pos -= keep_from
        self.pos = pos
        return out


def pcm8k_to_wav(samples: array) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def _rms(samples: array) -> float:
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


# ---------------------------------------------------------------------------
# OpenRouter helpers
# ---------------------------------------------------------------------------

class AgentError(RuntimeError):
    pass


def _request(api_key: str, path: str, body: dict, timeout: float = 60):
    req = urllib.request.Request(
        f"{OPENROUTER_BASE}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-Title": "C-Call AI Agent",
        },
        method="POST",
    )
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail)["error"]["message"]
        except Exception:
            detail = detail[:300]
        raise AgentError(f"OpenRouter {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise AgentError(f"OpenRouter unreachable: {exc.reason}") from None


def stream_tts_pcm(api_key: str, model: str, text: str, voice: str = ""):
    """Yield (sample_rate, pcm16 bytes chunk) for `text` from an OpenRouter TTS model."""
    body = {"model": model, "input": text, "response_format": "pcm"}
    if voice:
        body["voice"] = voice
    resp = _request(api_key, "/audio/speech", body, timeout=60)
    rate = 44100
    m = re.search(r"rate=(\d+)", resp.headers.get("Content-Type", ""))
    if m:
        rate = int(m.group(1))
    with resp:
        leftover = b""
        while True:
            chunk = resp.read(4096)
            if not chunk:
                break
            chunk = leftover + chunk
            cut = len(chunk) & ~1
            leftover = chunk[cut:]
            if cut:
                yield rate, chunk[:cut]


def tts_to_mp3(api_key: str, model: str, text: str, voice: str = "") -> bytes:
    """Return MP3 bytes (used by the Settings 'Test voice' button)."""
    body = {"model": model, "input": text, "response_format": "mp3"}
    if voice:
        body["voice"] = voice
    with _request(api_key, "/audio/speech", body, timeout=90) as resp:
        return resp.read()


def tts_to_ulaw(api_key: str, model: str, text: str, voice: str = "") -> bytes:
    out = bytearray()
    resampler = None
    for rate, chunk in stream_tts_pcm(api_key, model, text, voice):
        if resampler is None:
            resampler = Resampler(rate, 8000)
        samples = array("h")
        samples.frombytes(chunk)
        out += pcm16_to_ulaw(resampler.feed(samples))
    return bytes(out)


def stream_chat(api_key: str, model: str, messages: list, max_tokens: int = 300):
    """Yield text deltas from a streamed chat completion."""
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.4,
        "stream": True,
        "reasoning": {"enabled": False},
    }
    resp = _request(api_key, "/chat/completions", body, timeout=60)
    with resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            if "error" in obj:
                raise AgentError(f"Model error: {obj['error'].get('message', obj['error'])}")
            for choice in obj.get("choices", []):
                delta = (choice.get("delta") or {}).get("content")
                if delta:
                    yield delta


def _local_req(cfg, path: str, data: bytes, ctype: str, timeout: float = 60):
    headers = {"Content-Type": ctype}
    if cfg.local_token:
        headers["Authorization"] = f"Bearer {cfg.local_token}"
    req = urllib.request.Request(cfg.local_url.rstrip("/") + path, data=data, headers=headers, method="POST")
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise AgentError(f"GPU server {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}") from None
    except urllib.error.URLError as exc:
        raise AgentError(f"GPU server unreachable ({cfg.local_url}): {exc.reason}") from None


def local_stt(cfg, wav: bytes, language: str = "bn") -> str:
    with _local_req(cfg, f"/stt?language={language}", wav, "audio/wav", timeout=30) as resp:
        return (json.loads(resp.read().decode("utf-8")).get("text") or "").strip()


def openai_tool(decl: dict) -> dict:
    """A Gemini-style function declaration (types in capitals) as an OpenAI/Ollama tool."""
    def conv(s):
        out = {k: v for k, v in s.items() if k not in ("type", "properties", "items")}
        out["type"] = str(s.get("type", "OBJECT")).lower()
        if "properties" in s:
            out["properties"] = {k: conv(v) for k, v in s["properties"].items()}
        if "items" in s:
            out["items"] = conv(s["items"])
        return out
    return {"type": "function", "function": {
        "name": decl["name"], "description": decl.get("description", ""),
        "parameters": conv(decl.get("parameters") or {"type": "OBJECT", "properties": {}})}}


_Q = '<|"|>'


def _gemma_value(s: str, i: int):
    """Parse one value of Gemma's tool-call syntax at s[i]; returns (value, next index)."""
    while i < len(s) and s[i] in " \n":
        i += 1
    if s.startswith(_Q, i):
        j = s.find(_Q, i + len(_Q))
        j = len(s) if j < 0 else j
        return s[i + len(_Q):j], j + len(_Q)
    if i < len(s) and s[i] == '"':
        j = s.find('"', i + 1)
        j = len(s) if j < 0 else j
        return s[i + 1:j], j + 1
    if i < len(s) and s[i] == "{":
        obj, i = {}, i + 1
        while i < len(s) and s[i] != "}":
            if s[i] in ", \n":
                i += 1
                continue
            k = s.find(":", i)
            if k < 0:
                break
            key = s[i:k].strip().strip('"')
            obj[key], i = _gemma_value(s, k + 1)
        return obj, i + 1
    if i < len(s) and s[i] == "[":
        arr, i = [], i + 1
        while i < len(s) and s[i] != "]":
            if s[i] in ", \n":
                i += 1
                continue
            v, i = _gemma_value(s, i)
            arr.append(v)
        return arr, i + 1
    m = re.match(r"[^,}\]\n]*", s[i:])
    raw = m.group(0).strip()
    for conv in (int, float):
        try:
            return conv(raw), i + m.end()
        except ValueError:
            pass
    return {"true": True, "false": False, "null": None}.get(raw, raw), i + m.end()


def parse_text_tool_calls(text: str, names) -> list[dict]:
    """Tool calls a model wrote as text, Gemma style: call:name{key:<|"|>v<|"|>,n:3} (markers may be stripped)."""
    out = []
    pat = re.compile(r"(?:call:)?\s*\b(" + "|".join(map(re.escape, names)) + r")\b")
    found = list(pat.finditer(text))
    for k, m in enumerate(found):
        end = found[k + 1].start() if k + 1 < len(found) else len(text)
        rest = text[m.end():end].lstrip()
        if rest.startswith("{"):
            args = _gemma_value(rest, 0)[0]
            args = args if isinstance(args, dict) else {}
        else:
            args = _loose_args(m.group(1), rest)
        out.append({"id": "", "name": m.group(1), "arguments": json.dumps(args, ensure_ascii=False)})
    return out


def _loose_args(name: str, rest: str) -> dict:
    """Arguments of a call written without braces: name(date="…", doctor_id=5) or 'name 2026-12-09 20'."""
    args = {k: v.strip("'\"") for k, v in re.findall(r"([A-Za-z_]\w*)\s*[=:]\s*(\"[^\"]*\"|'[^']*'|[^,\s)]+)", rest)}
    for k, v in list(args.items()):
        if re.fullmatch(r"-?\d+", v):
            args[k] = int(v)
    if not args:                                     # positional: pick values by their shape
        if (d := re.search(r"\d{4}-\d{2}-\d{2}", rest)):
            args["date"] = d.group(0)
        if (t := re.search(r"\b\d{1,2}:\d{2}\b", rest)):
            args["time"] = t.group(0)
        ints = [int(x) for x in re.findall(r"(?<![\d:-])\d{1,5}(?![\d:-])", rest)]
        if ints:
            args["appointment_id" if name == "cancel_appointment" else "doctor_id"] = ints[0]
        if name == "find_doctors" and rest.strip():
            args = {"query": rest.strip(" ()[]")}
    return args


def local_chat_stream(cfg, messages: list, max_tokens: int = 200, tools: list | None = None):
    """Yield text deltas from the GPU server's Ollama (OpenAI-compatible SSE).
    With `tools`, a final {"tool_calls": [{"id", "name", "arguments"}]} dict is yielded if the model calls any."""
    req = {"model": cfg.local_model, "messages": messages, "stream": True,
           "max_tokens": max_tokens, "temperature": 0.15 if tools else 0.4,
           # no hidden "thinking": it wastes the token budget and adds ~1 s per reply
           "reasoning_effort": "none"}
    if tools:
        req["tools"] = tools
    body = json.dumps(req).encode("utf-8")
    calls: dict[int, dict] = {}
    names = [t["function"]["name"] for t in tools or []]
    # Some models (Gemma-style templates) write the call as text: hold back anything that may be one.
    # any tool name in the text starts a call: it is never spoken, braces or not
    start = re.compile(r"(?:<\|tool_call>|call:|\b(?:" + "|".join(map(re.escape, names)) + r")\b)") if names else None
    pending, in_call = "", False

    def feed(text: str):
        nonlocal pending, in_call
        pending += text
        if in_call or start is None:
            return "" if in_call else pending
        m = start.search(pending)
        if m:
            in_call = True
            said, pending = pending[:m.start()], pending[m.start():]
            return said
        tail = re.search(r"[<|A-Za-z_:]*$", pending)          # a call may be starting at the end
        cut = tail.start() if tail else len(pending)
        said, pending = pending[:cut], pending[cut:]
        return said

    with _local_req(cfg, "/v1/chat/completions", body, "application/json", timeout=120) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            if "error" in obj:
                raise AgentError(f"Model error: {obj['error']}")
            for choice in obj.get("choices", []):
                d = choice.get("delta") or {}
                if d.get("content"):
                    said = feed(d["content"])
                    if said:
                        yield said
                for tc in d.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", len(calls)), {"id": "", "name": "", "arguments": ""})
                    slot["id"] = tc.get("id") or slot["id"]
                    fn = tc.get("function") or {}
                    slot["name"] += fn.get("name") or ""
                    args = fn.get("arguments")
                    slot["arguments"] += args if isinstance(args, str) else (json.dumps(args) if args else "")
    found = [calls[i] for i in sorted(calls)]
    if in_call:
        found += parse_text_tool_calls(pending, names)
        if not found:                                  # it was not a call after all
            yield pending
    elif pending:
        yield pending
    if found:
        yield {"tool_calls": found}


def local_tts_pcm(cfg, text: str, voice: str | None = None):
    """Yield (rate, pcm16 chunk) from the GPU server's local Bangla voice."""
    body = json.dumps({"text": text, "voice": voice or cfg.local_voice,
                       "speaker": "" if voice else cfg.local_speaker}).encode("utf-8")
    with _local_req(cfg, "/tts", body, "application/json", timeout=60) as resp:
        m = re.search(r"rate=(\d+)", resp.headers.get("Content-Type", ""))
        rate = int(m.group(1)) if m else 16000
        data = resp.read()
    data = data[: len(data) - len(data) % 2]
    for i in range(0, len(data), 8192):
        yield rate, data[i:i + 8192]


def stream_elevenlabs_pcm(api_key: str, model: str, voice_id: str, text: str):
    """Yield (16000, pcm16 chunk) from ElevenLabs, streamed as it is generated."""
    url = (f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream"
           f"?output_format=pcm_16000")
    body = json.dumps({"text": text, "model_id": model or DEFAULT_ELEVENLABS_MODEL}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"xi-api-key": api_key, "Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as exc:
        raise AgentError(f"ElevenLabs voice failed ({exc.code}): {exc.read()[:200].decode('utf-8', 'replace')}")
    with resp:
        leftover = b""
        while True:
            chunk = resp.read(3200)
            if not chunk:
                break
            chunk = leftover + chunk
            cut = len(chunk) & ~1
            leftover = chunk[cut:]
            if cut:
                yield 16000, chunk[:cut]


def stream_gemini_tts_pcm(api_key: str, model: str, voice: str, text: str):
    """Yield (24000, pcm16 chunk) from Gemini text-to-speech, streamed (SSE)."""
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model or DEFAULT_GEMINI_TTS_MODEL}:streamGenerateContent?alt=sse")
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice or "Kore"}}}}}
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as exc:
        raise AgentError(f"Gemini voice failed ({exc.code}): {exc.read()[:200].decode('utf-8', 'replace')}")
    with resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                obj = json.loads(line[5:])
            except ValueError:
                continue
            for part in (obj.get("candidates") or [{}])[0].get("content", {}).get("parts", []):
                data = (part.get("inlineData") or {}).get("data")
                if data:
                    pcm = base64.b64decode(data)
                    yield 24000, pcm[: len(pcm) - len(pcm) % 2]


_voice_down_until: dict[str, float] = {}     # cloud voice -> wall-clock time it may be tried again


def _voice_down(name: str) -> bool:
    """True while this cloud voice is resting after a failure. Kept in the settings table too, so an app
    restart doesn't make the next caller wait for another 'quota exceeded' answer."""
    until = _voice_down_until.get(name)
    if until is None:
        try:
            import db
            until = float(db.get_setting(f"AI_VOICE_DOWN_{name.upper()}", "0") or 0)
        except Exception:
            until = 0.0
        _voice_down_until[name] = until
    return time.time() < until


def _mark_voice_down(name: str, seconds: float) -> None:
    _voice_down_until[name] = time.time() + seconds
    try:
        import db
        db.set_setting(f"AI_VOICE_DOWN_{name.upper()}", str(int(_voice_down_until[name])))
    except Exception:
        pass


def voice_pcm(cfg, text: str):
    """The agent's voice for this config. A local-brain call whose cloud voice fails (quota, network) falls
    back to the free local Bangla voice, so the caller always hears the answer."""
    if cfg.brain_provider == "local" and not cfg.uses_local_voice():
        name = cfg.local_voice
        if not _voice_down(name):
            started = False
            try:
                for item in _cloud_voice_pcm(cfg, text):
                    started = True
                    yield item
                return
            except Exception as exc:
                if started:
                    raise
                # a used-up quota lasts hours: don't make each call wait for the cloud voice to say no
                _mark_voice_down(name, 3 * 3600 if "429" in str(exc) else 60)
                print(f"[ai_agent] cloud voice {name} failed, using the local voice: {str(exc)[:120]}", flush=True)
        yield from local_tts_pcm(cfg, text, voice="mms")
        return
    yield from _cloud_voice_pcm(cfg, text)


def voice_fell_back(cfg) -> bool:
    """True while this local-brain config's cloud voice is down and the local voice stands in."""
    return cfg.brain_provider == "local" and not cfg.uses_local_voice() and _voice_down(cfg.local_voice)


def _cloud_voice_pcm(cfg, text: str):
    if cfg.uses_local_voice():
        yield from local_tts_pcm(cfg, text)
    elif cfg.brain_provider == "local" and cfg.local_voice == "gemini":
        yield from stream_gemini_tts_pcm(cfg.gemini_api_key, cfg.gemini_tts_model, cfg.gemini_tts_voice, text)
    elif cfg.brain_provider == "local" and cfg.local_voice == "elevenlabs":
        yield from stream_elevenlabs_pcm(cfg.elevenlabs_api_key, cfg.elevenlabs_model, cfg.elevenlabs_voice, text)
    elif cfg.brain_provider == "local" and cfg.local_voice == "openai":
        from realtime_agent import stream_openai_tts
        yield from stream_openai_tts(cfg.openai_api_key, text, cfg.realtime_voice)
    else:
        yield from stream_tts_pcm(cfg.api_key, cfg.tts_model, text, cfg.tts_voice)


def voice_to_ulaw(cfg, text: str) -> bytes:
    out = bytearray()
    resampler = None
    for rate, chunk in voice_pcm(cfg, text):
        if resampler is None:
            resampler = Resampler(rate, 8000)
        samples = array("h")
        samples.frombytes(chunk)
        out += pcm16_to_ulaw(resampler.feed(samples))
    return bytes(out)


# Ways to switch Gemini "thinking" off (faster first word). Newer models take
# thinkingLevel, older ones thinkingBudget; Google answers a bare 400 for the wrong one.
_THINKING_OPTIONS = ({"thinkingLevel": "minimal"}, {"thinkingBudget": 0}, None)
_thinking_choice: dict[str, int] = {}      # model -> index into _THINKING_OPTIONS that worked


def stream_gemini(api_key: str, model: str, system: str, contents: list, max_tokens: int = 300):
    """Yield text deltas from Google's Gemini API (free tier works) via SSE."""
    def open_stream(option_idx: int):
        gen = {"maxOutputTokens": max_tokens, "temperature": 0.4}
        if _THINKING_OPTIONS[option_idx] is not None:
            gen["thinkingConfig"] = _THINKING_OPTIONS[option_idx]
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": gen,
        }
        req = urllib.request.Request(
            f"{GEMINI_BASE}/models/{model}:streamGenerateContent?alt=sse",
            data=json.dumps(body).encode("utf-8"),
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        return urllib.request.urlopen(req, timeout=60)

    def http_detail(exc: urllib.error.HTTPError) -> str:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)["error"]["message"]
        except Exception:
            return raw[:300]

    start = _thinking_choice.get(model, 0)
    resp = None
    for idx in range(start, len(_THINKING_OPTIONS)):
        try:
            resp = open_stream(idx)
            _thinking_choice[model] = idx
            break
        except urllib.error.HTTPError as exc:
            detail = http_detail(exc)
            if exc.code == 400 and idx < len(_THINKING_OPTIONS) - 1:
                continue                       # try the next thinking setting
            raise AgentError(f"Gemini {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise AgentError(f"Gemini unreachable: {exc.reason}") from None

    with resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                obj = json.loads(line[5:].strip())
            except ValueError:
                continue
            if "error" in obj:
                raise AgentError(f"Gemini error: {obj['error'].get('message', obj['error'])}")
            for cand in obj.get("candidates", []):
                for part in (cand.get("content") or {}).get("parts", []):
                    if part.get("text") and not part.get("thought"):
                        yield part["text"]


# ---------------------------------------------------------------------------
# Agent configuration
# ---------------------------------------------------------------------------

@dataclass
class AgentConfig:
    api_key: str                              # OpenRouter (voice; brain when provider=openrouter)
    brain_provider: str = "gemini"            # gemini (free key) | openrouter | openai_realtime | local
    local_url: str = DEFAULT_LOCAL_URL        # own GPU server (gpu_server/ai_server.py)
    local_token: str = ""
    local_model: str = DEFAULT_LOCAL_MODEL    # Ollama model name
    local_voice: str = "fish"                 # fish (OpenRouter) | mms | parler (on the GPU server)
    local_speaker: str = ""                   # Parler voice description (blank = default)
    openai_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_model: str = DEFAULT_ELEVENLABS_MODEL
    elevenlabs_voice: str = ""                # ElevenLabs voice id
    gemini_tts_model: str = DEFAULT_GEMINI_TTS_MODEL
    gemini_tts_voice: str = "Kore"            # Gemini prebuilt voice name
    realtime_model: str = "gpt-realtime-2.1-mini"
    realtime_voice: str = "marin"
    realtime_voice_engine: str = "fish"       # fish (Fish Audio S3 voice) | openai (realtime voice)
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    llm_model: str = DEFAULT_LLM_MODEL
    tts_model: str = DEFAULT_TTS_MODEL
    tts_voice: str = ""
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    knowledge: str = ""
    greeting: str = DEFAULT_GREETING
    silence_ms: int = 600          # end-of-turn silence
    min_speech_ms: int = 250       # ignore blips shorter than this
    max_utterance_s: int = 20
    max_call_s: int = 300
    barge_in: bool = True
    fillers: bool = True           # say "জি…/হ্যাঁ…" instantly when the caller stops (Fish voice mode)
    vad_min_rms: int = 450
    max_history_turns: int = 8
    rag: bool = True                          # search the knowledge base (rag.py) during calls
    kb: str = "default"                       # which business knowledge base
    booking: bool = True                      # appointment booking tools (booking.py) when doctors exist
    live_model: str = DEFAULT_LIVE_MODEL      # Gemini Live model (brain_provider = gemini_live)
    live_voice: str = "Kore"
    live_language: str = ""                   # e.g. bn-IN; blank = model decides
    customer_name: str = ""                   # outbound sales calls: who is being called (greeting, lead)

    def full_system_prompt(self, plain: bool = False) -> str:
        """plain=True: reply text only (the caller's words were already transcribed)."""
        prompt = self.system_prompt.strip() or DEFAULT_SYSTEM_PROMPT
        if self.knowledge.strip():
            prompt += (
                "\n\nKNOWLEDGE BASE (answer only from this when the question is about the business):\n"
                + self.knowledge.strip()
            )
        if self.greeting.strip():
            prompt += f"\n\nAt the start of the call you already greeted the caller with: \"{self.greeting.strip()}\""
        return prompt + (_PLAIN_RULES if plain else _FORMAT_RULES)

    def uses_local_voice(self) -> bool:
        return self.brain_provider == "local" and self.local_voice in ("kokoro", "mms", "parler")

    def missing_key(self) -> str:
        """Return an error message if a needed key is missing, else ''."""
        if self.brain_provider == "openai_realtime":
            if not self.openai_api_key:
                return "OpenAI API key is missing. Add it in Settings → AI Agent."
            if self.realtime_voice_engine == "fish" and not self.api_key:
                return "OpenRouter API key is missing (needed for the Fish Audio voice). Add it in Settings → AI Agent."
            return ""
        if self.brain_provider == "gemini_live":
            if not self.gemini_api_key:
                return "Gemini API key is missing (needed for Gemini Live). Add it in Settings."
            return ""
        if self.brain_provider == "local":
            if not self.local_url:
                return "Own GPU server address is missing. Add it in Settings → AI Agent."
            if self.local_voice == "gemini" and not self.gemini_api_key:
                return "Gemini API key is missing (needed for the Gemini voice). Add it in Settings."
            if self.local_voice == "elevenlabs" and not (self.elevenlabs_api_key and self.elevenlabs_voice):
                return "ElevenLabs API key or voice id is missing. Add them in Settings → AI Agent."
            if self.local_voice == "openai" and not self.openai_api_key:
                return "OpenAI API key is missing (needed for the OpenAI voice). Add it in Settings → AI Agent."
            if self.local_voice == "fish" and not self.api_key:
                return "OpenRouter API key is missing (needed for the Fish Audio voice). Add it in Settings → AI Agent."
            return ""
        if not self.api_key:
            return "OpenRouter API key is missing (needed for the Fish Audio voice). Add it in Settings → AI Agent."
        if self.brain_provider == "gemini" and not self.gemini_api_key:
            return "Free Gemini API key is missing. Get one at aistudio.google.com and add it in Settings → AI Agent."
        return ""


# Common English words as Bangla speech recognition spells them ("what is the" -> "ওয়াট ইজ দ্য").
_EN_WORDS = set(
    "ওয়াট হোয়াট ইজ দ্য দ্যা ইউ আই অফ নো ডু ডাজ ডিড ক্যান হাউ হোয়্যার হোয়েন হু হোয়াই ইওর ইয়োর ইউর মাই মি "
    "প্লিজ থ্যাংক থ্যাংকস থ্যাংকইউ হ্যালো হাই ইয়েস টেল অ্যাবাউট এবাউট ইন অন এন্ড অ্যান্ড দিস দ্যাট ফর উইথ "
    "ওয়াই দ দা টু ইফ ডোন্ট ইজন্ট ওয়াটস হোয়াটস লাইক নাউ টুডে বিকজ সো বাট অর ইউর "
    "ওয়ান্ট নিড উইল ওয়াজ বেস্ট লেটেস্ট ক্যাপিটাল গুড বাই গুডবাই সরি ইট দেয়ার আম অ্যাম শুড কুড উড".split())


def caller_language(heard: str) -> str:
    """'en' when the caller mostly spoke English (written in Bangla letters by the recogniser), else 'bn'."""
    words = re.findall(r"[ঀ-৿]+|[A-Za-z]+", heard)
    if not words:
        return "bn"
    hits = sum(1 for w in words if w in _EN_WORDS or w.isascii())
    return "en" if hits >= 3 or (hits >= 2 and hits / len(words) >= 0.25) else "bn"


def retrieve_context(cfg: AgentConfig, heard: str, history: list | None = None) -> str:
    """Knowledge-base passages for this caller turn ('' when RAG is off, empty or failing)."""
    if not cfg.rag or len(heard.strip()) < 4:
        return ""
    try:
        import rag
        if not rag.has_documents(cfg.kb):
            return ""
        query = heard
        if history and len(heard.split()) <= 3:          # "আর ফি কত?" -> add the previous question
            query = f"{history[-1][0]} {heard}"
        if cfg.brain_provider == "local":
            # the CPU reranker costs ~0.65 s per turn; four unranked passages cost ~0.1 s and the model picks
            return rag.context_block(rag.search(query, kb=cfg.kb, top_k=4, fast=True, use_reranker=False)["results"])
        return rag.context_block(rag.search(query, kb=cfg.kb, top_k=3, fast=True)["results"])
    except Exception:
        return ""                                         # never break a call because of search


def local_booking_ctx(cfg: AgentConfig, caller_phone: str = "", call_id=None) -> dict:
    """Per-call state for the local brain's booking tools (same shape as the Live agent's)."""
    import booking
    use = bool(cfg.booking and cfg.kb and booking.doctors(cfg.kb, active_only=True))
    return {"business": cfg.kb, "caller_phone": caller_phone, "call_id": call_id,
            "hold_ref": booking.new_hold_ref() if use else "", "booking": use, "log": []}


def _tool_brief(name: str, args: dict, result: dict) -> str:
    brief = {k: result[k] for k in ("status", "error", "when", "serial", "fee", "note", "appointment_id")
             if result.get(k)}
    if "slots" in result:
        brief["slots"] = [f"{s.get('date', '')} {s.get('time', '')} ({s.get('label', '')})" for s in result["slots"]]
    for key in ("doctors", "appointments"):
        if key in result:
            brief[key] = result[key]
    return f"{name} {json.dumps(args, ensure_ascii=False)} → {json.dumps(brief, ensure_ascii=False)}"


LOCAL_HISTORY_TURNS = 6
LOCAL_TOOL_ROUNDS = 4


def _read_back_done(ctx: dict, args: dict) -> bool:
    """The first book_appointment with a set of details only asks the model to read them back; the same details
    again in a LATER turn (after the caller said yes) are booked. Small models otherwise book without asking."""
    import booking
    phone = args.get("patient_phone") or ctx.get("caller_phone") or ""
    try:
        phone = booking.clean_phone(phone)
    except Exception:
        pass
    name = " ".join(str(args.get("patient_name", "")).split())
    key = json.dumps([args.get("doctor_id"), args.get("date"), args.get("time"), name.lower(), phone],
                     ensure_ascii=False)
    prev, heard = ctx.get("prev_reply", ""), ctx.get("heard", "")
    if name and name.split()[0] in prev and "?" in prev and _YES.search(heard) and not _NO.search(heard):
        ctx["readback"] = None                     # the model read the details back on its own and got a yes
        return True
    said_yes = _YES.search(heard) and not _NO.search(heard)
    if ctx.get("readback") == key and ctx.get("readback_turn") != ctx.get("turn") and said_yes:
        ctx["readback"] = None
        return True
    ctx["readback"], ctx["readback_turn"], ctx["readback_args"] = key, ctx.get("turn"), dict(args)
    return False


_YES = re.compile(r"(^|[\s,।!])(হ্যাঁ|হ্যা|হা|জি|জ্বি|ঠিক আছে|ঠিক|আচ্ছা|করেন|করুন|দেন|দিন|কনফার্ম|yes|yeah|ok|okay|sure)"
                  r"($|[\s,।!?])", re.I)
_NO = re.compile(r"(^|[\s,।!])(না|নাহ|ভুল|বাদ|দাঁড়ান|no|wrong|wait)($|[\s,।!?])", re.I)


HOLD_QUESTION_BN = ("সময়টা আপনার জন্য ধরে রাখছি। অ্যাপয়েন্টমেন্টটা কার নামে হবে? আর যোগাযোগের জন্য এই নম্বরটাই "
                    "রাখবো, নাকি অন্য কোনো নম্বর দেবেন?")
HOLD_QUESTION_NO_PHONE_BN = ("সময়টা আপনার জন্য ধরে রাখছি। অ্যাপয়েন্টমেন্টটা কার নামে হবে, আর রোগীর মোবাইল "
                             "নম্বরটা বলবেন?")


def booked_say_bn(args: dict, result: dict) -> str:
    """'ধন্যবাদ, আপনার অ্যাপয়েন্টমেন্ট কনফার্ম হয়েছে। সিরিয়াল নম্বর ২, শনিবার, …। … আর কিছু লাগবে?'"""
    import booking
    try:
        return (f"ধন্যবাদ, আপনার অ্যাপয়েন্টমেন্ট কনফার্ম হয়েছে। সিরিয়াল নম্বর {booking.bn_num(result.get('serial', ''))}, "
                f"{booking.spoken_when_bn(args['date'], args['time'])}"
                + (f", ফি {booking.bn_num(result['fee'])} টাকা" if result.get("fee") else "")
                + "। দয়া করে সময়মতো, পনেরো মিনিট আগে চলে আসবেন। আর কিছু লাগবে?")
    except Exception:
        return ""


_ORDINALS = (("প্রথম", 0), ("১ম", 0), ("first", 0), ("দ্বিতীয়", 1), ("দ্বিতীয়", 1), ("২য়", 1), ("second", 1),
             ("তৃতীয়", 2), ("তৃতীয়", 2), ("৩য়", 2), ("third", 2), ("শেষ", -1), ("last", -1))


def _caller_asked_for(ctx: dict, query: str) -> bool:
    """Did the caller's own words in this call ask for what the model wants to look up? Small models invent a
    problem ('মাথা ব্যথা') from noise on the line; a lookup must come from something the caller said."""
    import booking, rag
    said = ctx.get("all_heard", "")
    if booking.find_doctors(ctx["business"], said).get("doctors"):
        return True                                 # the caller named a problem / department / doctor
    words = {w for w in rag.tokens((query or "").lower()) if len(w) >= 3} - booking._FIND_STOPWORDS
    said_l = said.lower()
    return any(w in said_l for w in words)


def _days_reply(ctx: dict, heard: str) -> str:
    """'হ্যাঁ' right after "ডা. X, কবে বসেন?" — say that doctor's sitting days instead of asking again."""
    import booking
    if not _YES.search(heard) or _NO.search(heard) or _slot_held_not_booked(ctx):
        return ""
    day, part = booking.when_from_text(heard)
    if day or part:
        return ""
    prev = ctx.get("prev_reply", "")
    named = [i for i, n in (ctx.get("doctor_names") or {}).items()
             if n.replace("ডা.", "").strip() and n.replace("ডা.", "").strip() in prev]
    if len(named) != 1:
        return ""
    doc = booking.doctor(named[0])
    days = booking.spoken_schedule_bn(doc["schedule"]) if doc else ""
    return f"{doc['name']} বসেন {days}। কোন দিন আসতে চান?" if days else ""


def _direct_tool(ctx: dict, heard: str) -> tuple[str, dict] | None:
    """Steps whose tool call is obvious from the caller's words — run them without waiting for the model:
    picking one of the times just offered, or naming a day for the doctor just suggested."""
    import booking
    if _NO.search(heard):
        return None
    t = heard.lower()
    offered = ctx.get("offered") or []
    if offered and ctx.get("offered_turn") == ctx["turn"] - 1:
        for word, i in _ORDINALS:
            if word in t:
                s = offered[i] if -len(offered) <= i < len(offered) else None
                if s:
                    return "hold_slot", {"doctor_id": s["doctor_id"], "date": s["date"], "time": s["time"]}
        digits = t.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
        for s in offered:                               # "৪টা ৪০" / "৪:৪০" / "৫টায়"
            h, m = (int(x) for x in s["time"].split(":"))
            h12 = h % 12 or 12
            pats = [rf"\b{h12}\s*[:.]\s*{m:02d}\b", rf"\b{h12}\s*টা\s*{m}\b"] if m else [rf"\b{h12}\s*টা(?!\s*\d)"]
            if any(re.search(p, digits) for p in pats):
                return "hold_slot", {"doctor_id": s["doctor_id"], "date": s["date"], "time": s["time"]}
    day, part = booking.when_from_text(heard)
    if (day or part) and not _slot_held_not_booked(ctx):
        named = [i for i, n in (ctx.get("doctor_names") or {}).items()
                 if n.replace("ডা.", "").strip() and n.replace("ডা.", "").strip() in ctx.get("prev_reply", "")]
        if len(named) == 1:
            args = {"doctor_id": named[0]}
            if day:
                args["date"] = day
            if part:
                args["part_of_day"] = part
            return "check_availability", args
    return None


_BOOKED_CLAIM = re.compile(r"কনফার্ম (?:করা )?হয়েছে|কনফার্ম হয়ে গেছে|বুক (?:করা )?হয়ে গেছে|বুক করা হয়েছে|বুকিং (?:হয়ে গেছে|সম্পন্ন|হয়েছে)"
                           r"|সিরিয়াল নম্বর|সিরিয়াল নং|is (?:now )?(?:booked|confirmed)|booking is confirmed|serial number", re.I)
_DOCTOR_NAMED = re.compile(r"ডা\.\s*\S|\bDr\.?\s+[A-Z]")
_SPEAK_CUT = re.compile(r"[,।?!\n]")


def _has_booking(ctx: dict) -> bool:
    return any(e.startswith("book_appointment") and '"booked"' in e for e in ctx.get("log", []))


def _not_booked_line(ctx: dict, heard: str) -> str:
    if caller_language(heard) == "en":
        return "Sorry, the appointment is not booked yet. Say yes if the details are right and I will book it now."
    if _slot_held_not_booked(ctx):
        return "দুঃখিত, বুকিংটা এখনো হয়নি। বিবরণ ঠিক থাকলে 'হ্যাঁ' বলুন, এখনই বুক করে দিচ্ছি।"
    return "দুঃখিত, এখনো কোনো অ্যাপয়েন্টমেন্ট বুক হয়নি। বুক করতে চাইলে বলুন।"


def _quick_reply(ctx: dict, results: list, heard: str, said: str, allow_hold: bool = True) -> str:
    """The answer after a slot check or a hold is always the same shape: say it from the result instead of
    asking the model again. '' when the model has to word it (English caller, notes, failures, several calls)."""
    import booking
    if caller_language(heard) == "en" or len(results) != 1 or len(said.strip()) > 40:
        return ""
    name, args, result = results[0]
    try:
        if name == "book_appointment" and result.get("status") == "booked" and "serial" in result:
            return booked_say_bn(args, result)
        if name == "hold_slot" and result.get("status") == "held" and allow_hold:
            return HOLD_QUESTION_BN if ctx.get("caller_phone") else HOLD_QUESTION_NO_PHONE_BN
        if name == "check_availability" and result.get("slots") and not result.get("note"):
            text = booking.spoken_slots_bn(result["slots"])
            day = result["slots"][0]["date"]
            ctx["offered"] = [{**s, "doctor_id": args.get("doctor_id")} for s in result["slots"] if s["date"] == day][:3]
            ctx["offered_turn"] = ctx["turn"]
            return text
    except Exception:
        return ""
    return ""


_BN_DIGIT_WORDS = {"শূন্য": "0", "জিরো": "0", "এক": "1", "দুই": "2", "তিন": "3", "চার": "4", "পাঁচ": "5",
                   "ছয়": "6", "ছয়": "6", "সাত": "7", "আট": "8", "নয়": "9", "নয়": "9"}


_DIGIT_WORD_BN = dict(zip("0123456789", ("শূন্য", "এক", "দুই", "তিন", "চার", "পাঁচ", "ছয়", "সাত", "আট", "নয়")))


def phone_from_speech(text: str) -> str:
    """A Bangladeshi mobile number the caller said, in digits or Bangla words ('শূন্য এক সাত …'), or ''."""
    digits = ""
    for tok in re.findall(r"[০-৯0-9]+|[^\s,।?০-৯0-9\-]+", text or ""):
        if re.fullmatch(r"[০-৯0-9]+", tok):
            digits += tok.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
        elif tok in _BN_DIGIT_WORDS:
            digits += _BN_DIGIT_WORDS[tok]
        elif digits and len(digits) < 11 and tok not in ("আর", "নম্বর", "নাম্বার", "হলো", "হল"):
            digits = "" if len(digits) < 3 else digits     # words between digit groups break a short run
    m = re.search(r"(?:88)?(01[3-9]\d{8})", digits)
    return m.group(1) if m else ""


def _details_from_read_back(ctx: dict) -> dict | None:
    """Booking details from the slot held earlier and the read-back the caller just agreed to:
    '… রোগী রহিম উদ্দিন, নম্বর এই নম্বরেই। ঠিক আছে?'. None when the read-back is not in that shape."""
    held, prev = ctx.get("held"), ctx.get("prev_reply", "")
    m = re.search(r"রোগী(?:র নাম)?\s*[:：]?\s*([^,।?—\n]+)", prev)
    if not (held and m):
        return None
    name = m.group(1).strip()
    if not name or len(name) > 40:
        return None
    args = {**held, "patient_name": name}
    if ctx.get("given_phone"):
        return {**args, "patient_phone": ctx["given_phone"]}
    tail = prev[m.end():]
    if re.search(r"এই নম্বর|একই নম্বর|আপনার নম্বর", tail):
        return args
    seg = re.search(r"নম্বর(.*)", tail)
    if not seg:
        return None
    digits = ""
    for tok in re.findall(r"[০-৯0-9]+|[^\s,।?০-৯0-9]+", seg.group(1)):
        if re.fullmatch(r"[০-৯0-9]+", tok):
            digits += tok.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
        elif tok in _BN_DIGIT_WORDS:
            digits += _BN_DIGIT_WORDS[tok]
    if len(digits) == 11 and digits.startswith("01"):
        args["patient_phone"] = digits
        return args
    return None


def _slot_held_not_booked(ctx: dict) -> bool:
    for entry in reversed(ctx["log"]):
        if entry.startswith("book_appointment") and '"booked"' in entry:
            return False
        if entry.startswith("hold_slot") and '"held"' in entry:
            return True
    return False


def _book_on_yes(cfg, ctx: dict, heard: str, msgs: list) -> str:
    """The caller said yes right after the details were read back: make the booking before the model speaks
    (small models often only SAY it is booked). Returns a note for the model with the real result, or ""."""
    import booking
    if not (_YES.search(heard) and not _NO.search(heard)):
        return ""
    if ctx.get("readback") and ctx.get("readback_turn") == ctx["turn"] - 1:
        args = ctx["readback_args"]
    elif "?" in ctx.get("prev_reply", "") and _slot_held_not_booked(ctx) and (args := _details_from_read_back(ctx)):
        pass                                        # read the details from the agent's own read-back: no model call
    elif "?" in ctx.get("prev_reply", "") and _slot_held_not_booked(ctx):
        # the model read the details back itself: ask it only for the booking call, with those details
        ask = msgs[:-1] + [{"role": "user", "content": msgs[-1]["content"] + (
            "\n\n(System: the caller has just confirmed the details you read back. Call book_appointment now "
            "with exactly those details. Do not say anything.)")}]
        tools = [openai_tool(d) for d in [booking.FIND_DOCTORS_DECL, *booking.TOOL_DECLARATIONS]]   # same as the
        calls = []                                                                  # turn: the cache still fits
        for delta in local_chat_stream(cfg, ask, max_tokens=120, tools=tools):
            if isinstance(delta, dict):
                calls = [c for c in delta["tool_calls"] if c["name"] == "book_appointment"]
        if not calls:
            return ""
        try:
            args = json.loads(calls[0]["arguments"] or "{}")
        except ValueError:
            return ""
    else:
        return ""
    t0 = time.monotonic()
    result = booking.run_tool("book_appointment", args, ctx)
    result.pop("appointment_id", None)
    ctx["readback"] = None
    log = _tool_brief("book_appointment", args, result)
    ctx["log"].append(log)
    if ctx.get("on_tool"):
        ctx["on_tool"]("book_appointment", log, int((time.monotonic() - t0) * 1000))
    if result.get("status") == "booked":
        ctx["booked_turn"] = ctx["turn"]
        ctx["booked_say"] = booked_say_bn(args, result)   # fixed: said without another model call
        return ("THE CALLER SAID YES AND THE APPOINTMENT IS NOW BOOKED (do not call book_appointment again): "
                + json.dumps(result, ensure_ascii=False) + ". Thank them, tell the serial, day, time and fee, ask them "
                "to come 15 minutes early, and ask if they need anything else.")
    return ("BOOKING FAILED: " + json.dumps(result, ensure_ascii=False)
            + ". Tell the caller briefly and offer the next step.")


def local_prefix(cfg: AgentConfig, ctx: dict | None) -> tuple[list, list | None]:
    """The start of every local-brain request in a call: system prompt (+ booking rules, no clock or caller)
    and the greeting. It is the same all day, so Ollama keeps it cached and only reads each turn's new words."""
    msgs = [{"role": "system", "content": cfg.full_system_prompt(plain=True)}]
    tools = None
    if ctx and ctx.get("booking"):
        import booking
        msgs[0]["content"] += booking.agent_instructions(ctx["business"], compact=True, stable=True)
        msgs[0]["content"] += ("\nUse the tools by calling them (never write a tool call as text). "
                               "Dates in tools are YYYY-MM-DD, times HH:MM 24 hour.")
        tools = [openai_tool(d) for d in [booking.FIND_DOCTORS_DECL, *booking.TOOL_DECLARATIONS]]
    if cfg.greeting.strip():                         # it was already said: the model must not greet again
        msgs.append({"role": "assistant", "content": cfg.greeting.strip()})
    return msgs, tools


def warm_local_brain(cfg: AgentConfig, ctx: dict | None) -> None:
    """Read the call's fixed prompt into Ollama's cache while the phone rings (first reply ~2 s faster)."""
    msgs, tools = local_prefix(cfg, ctx)
    msgs.append({"role": "user", "content": "(warm-up, reply with one word)"})
    try:
        for _ in local_chat_stream(cfg, msgs, max_tokens=1, tools=tools):
            pass
    except Exception:
        pass


def brain_stream(cfg: AgentConfig, history: list, wav: bytes | None = None, text: str | None = None,
                 ctx: dict | None = None):
    """Stream the agent's raw answer (HEARD/REPLY format) for this turn.

    history: list of (heard, reply) tuples from earlier turns.
    Either `wav` (caller audio) or `text` (typed test question) is the new turn.
    ctx (local brain): booking state from local_booking_ctx(); its "on_tool" callback gets (name, log, ms).
    """
    if cfg.brain_provider == "local":
        heard = text if text is not None else local_stt(cfg, wav or b"")
        if not heard.strip():
            yield "REPLY: \nHEARD: "
            return
        msgs, tools = local_prefix(cfg, ctx)
        state = ""                                   # per-turn facts go in the last message, so the
        if tools:                                    # system prompt stays the same and Ollama reuses its cache
            ctx["turn"] = ctx.get("turn", 0) + 1
            ctx["heard"], ctx["prev_reply"] = heard, (history[-1][1] if history else "")
            ctx["all_heard"] = (ctx.get("all_heard", "") + " " + heard).strip()
            import booking
            state += booking.call_facts(ctx.get("caller_phone", "")) + "\n"
            if (given := phone_from_speech(heard)):
                ctx["given_phone"] = given
            if ctx.get("given_phone") and not _has_booking(ctx):
                g = ctx["given_phone"]
                state += (f"The caller gave the patient's number {g} (say it back digit by digit in Bangla: "
                          f"{' '.join(_DIGIT_WORD_BN[d] for d in g)}); use it as patient_phone.\n")
            # Small models often skip the lookup: do it for them from the caller's own words.
            chosen = any(e.startswith(("check_availability", "hold_slot")) for e in ctx["log"])
            matched = [] if chosen else booking.find_doctors(ctx["business"], heard).get("doctors") or []
            shown = ctx.setdefault("shown_doctors", set())
            if matched and not {d["doctor_id"] for d in matched} <= shown:
                shown.update(d["doctor_id"] for d in matched)
                ctx.setdefault("doctor_names", {}).update({d["doctor_id"]: d["name"] for d in matched})
                ctx["log"].append(_tool_brief("find_doctors", {"query": heard}, {"doctors": matched}))
                state += ("DOCTORS FOR THE CALLER'S WORDS ARE ALREADY LOOKED UP (best match first, in the results "
                          "below) — suggest from them; call find_doctors only if none of them fits.\n")
            if ctx["log"]:
                state += ("TOOL RESULTS EARLIER IN THIS CALL (the booking state so far):\n"
                          + "\n".join(ctx["log"][-6:]) + "\n\n")
        found = retrieve_context(cfg, heard, history)
        if found:
            state += ("RELEVANT BUSINESS INFORMATION (searched from the knowledge base for this question; "
                      "answer from it, and if it does not contain the answer say a representative will confirm):\n"
                      + found + "\n\n")
        for h, r in history[-LOCAL_HISTORY_TURNS:]:          # the model's memory is 8192 tokens
            msgs.append({"role": "user", "content": h})
            msgs.append({"role": "assistant", "content": r})
        note = ("(Reply ONLY in English, in English letters.)" if caller_language(heard) == "en"
                else "(Reply ONLY in Bangla; write any English word in Bangla letters.)")
        if tools:
            note += (" (Booking: never make up doctors, days or free times — call find_doctors / check_availability "
                     "to know them, hold_slot when a time is chosen, book_appointment only after the caller "
                     "confirms. Call the tool now, in this reply, not later.)")
        msgs.append({"role": "user", "content": (f"[{state.strip()}]\n\nCALLER SAID: " if state else "")
                                                + f"{heard}\n\n{note}"})
        if tools:
            just_booked = _book_on_yes(cfg, ctx, heard, msgs)
            say = ctx.pop("booked_say", "")
            if say and caller_language(heard) != "en":
                yield "REPLY: " + say + "\nHEARD: " + heard
                return
            if just_booked:
                msgs[-1]["content"] = f"[{just_booked}]\n\n" + msgs[-1]["content"]
            elif caller_language(heard) != "en" and (days := _days_reply(ctx, heard)):
                yield "REPLY: " + days + "\nHEARD: " + heard
                return
            elif (direct := _direct_tool(ctx, heard)):
                import booking
                name, args = direct
                t0 = time.monotonic()
                result = booking.run_tool(name, args, ctx)
                log = _tool_brief(name, args, result)
                ctx["log"].append(log)
                if ctx.get("on_tool"):
                    ctx["on_tool"](name, log, int((time.monotonic() - t0) * 1000))
                if name == "hold_slot" and result.get("status") == "held":
                    ctx["held"] = {k: args.get(k) for k in ("doctor_id", "date", "time")}
                quick = _quick_reply(ctx, [(name, args, result)], heard, "")
                if quick:
                    yield "REPLY: " + quick + "\nHEARD: " + heard
                    return
                msgs[-1]["content"] = f"[TOOL RESULT JUST NOW: {log}]\n\n" + msgs[-1]["content"]
        yield "REPLY: "
        nudged, done = False, []
        # nobody named a problem, department or doctor yet: the model must not pick a doctor on its own
        no_doctor_basis = bool(tools) and not ctx.get("doctor_names") and not _caller_asked_for(ctx, "")
        for round_no in range(LOCAL_TOOL_ROUNDS + 1):
            said, calls, out, claimed = "", [], "", False
            guard = bool(tools) and not _has_booking(ctx)
            for delta in local_chat_stream(cfg, msgs, tools=tools if round_no < LOCAL_TOOL_ROUNDS else None):
                if isinstance(delta, dict):
                    calls = delta["tool_calls"]
                    continue
                said += delta
                if not guard:
                    yield delta.replace("HEARD:", "")
                    continue
                # nothing is booked yet: speak up to each comma / sentence end only after checking it
                # does not claim a booking (small models sometimes "confirm" without booking)
                out += delta
                if _BOOKED_CLAIM.search(out):
                    claimed = True
                    break
                if no_doctor_basis and _DOCTOR_NAMED.search(out):
                    claimed = "doctor"                  # a doctor picked from noise on the line
                    break
                cuts = [m.end() for m in _SPEAK_CUT.finditer(out)]
                if cuts:
                    yield out[:cuts[-1]].replace("HEARD:", "")
                    out = out[cuts[-1]:]
            if claimed == "doctor":
                said = ("Sorry, I didn't catch that. What problem are you having?" if caller_language(heard) == "en"
                        else "দুঃখিত, ঠিক বুঝতে পারিনি। আপনার কী সমস্যা, একটু বলবেন?")
                yield " " + said
                break
            if claimed:
                said = _not_booked_line(ctx, heard)
                yield " " + said
                break
            if out:
                yield out.replace("HEARD:", "")
            if not calls:
                # "জি, দেখছি…" and then nothing: small models announce the lookup but forget to make it.
                if (tools and round_no < LOCAL_TOOL_ROUNDS and not nudged
                        and re.search(r"(দেখছি|চেক করছি|ধরে রাখছি|বুক করছি|খুঁজছি|checking|let me check)[^।?!]{0,25}$",
                                      said.strip())):
                    nudged = True
                    msgs.append({"role": "assistant", "content": said})
                    msgs.append({"role": "user", "content": "(System: you said you would check — call the needed "
                                                            "tool now, then answer the caller with its result.)"})
                    yield " "
                    continue
                break
            if said and not said.rstrip().endswith(("।", "?", "!", ".")):
                yield " "
            import booking
            msgs.append({"role": "assistant", "content": said or None, "tool_calls": [
                {"id": c["id"] or f"call_{round_no}_{i}", "type": "function",
                 "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for i, c in enumerate(calls)]})
            for i, c in enumerate(calls):
                t0 = time.monotonic()
                try:
                    args = json.loads(c["arguments"] or "{}")
                except ValueError:
                    args = {}
                args = args if isinstance(args, dict) else {}
                if c["name"] == "check_availability":
                    # the caller said the day ("শনিবার বিকেলে") but the small model left it out
                    day, part = booking.when_from_text(heard)
                    if day and not args.get("date"):
                        args["date"] = day
                    if part and not args.get("part_of_day"):
                        args["part_of_day"] = part
                if c["name"] == "book_appointment" and ctx.get("given_phone"):
                    args["patient_phone"] = ctx["given_phone"]      # the number as the caller said it
                if c["name"] == "find_doctors" and not _caller_asked_for(ctx, args.get("query", "")):
                    result = {"doctors": [], "note": (
                        "The caller has not said a health problem, department or doctor yet (the line may be "
                        "unclear). Do not suggest a doctor: ask in one short sentence what problem they have.")}
                elif c["name"] == "book_appointment" and ctx.get("booked_turn") == ctx.get("turn"):
                    result = {"status": "booked", "note": "Already booked this turn — see above. Do not book again."}
                elif c["name"] == "book_appointment" and not _read_back_done(ctx, args):
                    result = {"status": "not_booked_yet", "next": (
                        "Before booking, read the details back to the caller in one sentence — doctor, day, time, "
                        "patient name and phone number — and ask 'ঠিক আছে?'. Book only after they say yes.")}
                else:
                    result = booking.run_tool(c["name"], args, ctx)
                if c["name"] == "book_appointment":
                    result.pop("appointment_id", None)    # small models read it out as the serial
                log = _tool_brief(c["name"], args, result)
                ctx["log"].append(log)
                if ctx.get("on_tool"):
                    ctx["on_tool"](c["name"], log, int((time.monotonic() - t0) * 1000))
                msgs.append({"role": "tool", "tool_call_id": c["id"] or f"call_{round_no}_{i}",
                             "content": json.dumps(result, ensure_ascii=False)})
                done.append((c["name"], args, result))
                if c["name"] == "hold_slot" and result.get("status") == "held":
                    ctx["held"] = {k: args.get(k) for k in ("doctor_id", "date", "time")}
                if c["name"] == "find_doctors":
                    ctx.setdefault("doctor_names", {}).update(
                        {d["doctor_id"]: d["name"] for d in result.get("doctors") or []})
            # the caller may have given the name already: after a hold the model words the next question
            quick = _quick_reply(ctx, done[-len(calls):], heard, said, allow_hold=False)
            if quick:                                # a fixed answer: no second model round (~2 s saved)
                yield quick
                break
        if "[END]" in said and not said.replace("[END]", "").strip():
            yield " ধন্যবাদ, ভালো থাকবেন।"          # never hang up in silence
        yield "\nHEARD: " + heard
        return
    system = cfg.full_system_prompt()
    if cfg.brain_provider == "gemini":
        contents = []
        for heard, reply in history:
            contents.append({"role": "user", "parts": [{"text": f"(caller said) {heard}"}]})
            contents.append({"role": "model", "parts": [{"text": reply}]})
        if wav is not None:
            parts = [{"text": "Caller audio for this turn:"},
                     {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(wav).decode("ascii")}}]
        else:
            parts = [{"text": f"(caller said) {text}"}]
        contents.append({"role": "user", "parts": parts})
        yield from stream_gemini(cfg.gemini_api_key, cfg.gemini_model, system, contents)
        return

    msgs: list = [{"role": "system", "content": system}]
    for heard, reply in history:
        msgs.append({"role": "user", "content": f"(caller said) {heard}"})
        msgs.append({"role": "assistant", "content": reply})
    if wav is not None:
        msgs.append({"role": "user", "content": [
            {"type": "text", "text": "Caller audio for this turn:"},
            {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav).decode("ascii"), "format": "wav"}},
        ]})
    else:
        msgs.append({"role": "user", "content": f"(caller said) {text}"})
    yield from stream_chat(cfg.api_key, cfg.llm_model, msgs)


def _voice_key(cfg) -> str:
    """Identifies the voice, so cached greeting/filler clips are remade when it changes."""
    if cfg.uses_local_voice():
        return f"local:{cfg.local_voice}:{cfg.local_speaker}"
    if cfg.brain_provider == "local" and cfg.local_voice == "gemini":
        return f"gemini:{cfg.gemini_tts_model}:{cfg.gemini_tts_voice}"
    if cfg.brain_provider == "local" and cfg.local_voice == "elevenlabs":
        return f"elevenlabs:{cfg.elevenlabs_model}:{cfg.elevenlabs_voice}"
    if cfg.brain_provider == "local" and cfg.local_voice == "openai":
        return f"openai:{cfg.realtime_voice}"
    return f"{cfg.tts_model}|{cfg.tts_voice}"


def greeting_cache_path(cfg: AgentConfig):
    voice = _voice_key(cfg)
    key = hashlib.sha1(f"{voice}|{cfg.greeting}".encode("utf-8")).hexdigest()[:16]
    return SOUNDS_DIR / f"ai-greet-{key}.ulaw"


# ---------------------------------------------------------------------------
# Live agent session (one per call)
# ---------------------------------------------------------------------------

_SENTENCE_END = re.compile(r"([।!?\.]+)(\s|$)|\n")
_FIRST_CHUNK_END = re.compile(r"[,，;]\s")


@dataclass
class _Turn:
    heard: str = ""
    reply: str = ""


class AgentSession:
    """Runs the conversation on an answered IvrCall's RTP socket."""

    FRAME = 160  # 20 ms of 8 kHz audio

    def __init__(self, cfg: AgentConfig):
        self.cfg = cfg
        self.history: list[_Turn] = []
        self._out = bytearray()              # mu-law waiting to be sent
        self._out_lock = threading.Lock()
        self._speaking_gen = 0               # bumps on barge-in to cancel in-flight TTS
        self._greeting_ulaw: bytes | None = None
        self._greeting_thread: threading.Thread | None = None
        self._first_audio_at = 0.0
        self._end_requested = False
        self._reply_busy = threading.Event()
        self._busy_gen = -1
        self.frames_played = 0               # agent audio frames actually sent to the caller
        self._audio_started_gen = -1         # last reply generation that actually produced sound
        self._last_turn_samples: array | None = None
        self._last_turn_gen = -2
        self._last_turn_end = 0.0
        self._turn_fillers: list[bytes] = []   # "জি…/হ্যাঁ…" clips said the instant the caller stops
        self._last_turn_filler = -1
        self.caller_phone = ""                 # set by call_runner: bookings default to this number
        self.db_call_id = None                 # bookings are linked to this call
        self.ctx: dict | None = None           # local brain booking state (created on the first turn)

    def _booking_ctx(self, call=None) -> dict | None:
        if self.cfg.brain_provider != "local":
            return None
        if self.ctx is None:
            self.ctx = local_booking_ctx(self.cfg, self.caller_phone, self.db_call_id)
        if call is not None and "on_tool" not in self.ctx:
            def on_tool(name, log, ms):
                kind = "ai_booking" if name in ("book_appointment", "cancel_appointment") else "ai_tool"
                call._emit(kind, detail=log, response_ms=ms)
            self.ctx["on_tool"] = on_tool
        return self.ctx

    # -- greeting is prepared while the phone rings -------------------------
    def prepare(self) -> None:
        def work():
            try:
                ensure_dirs()
                path = greeting_cache_path(self.cfg)
                if path.exists() and path.stat().st_size > 0:
                    self._greeting_ulaw = path.read_bytes()
                    return
                data = voice_to_ulaw(self.cfg, self.cfg.greeting)
                if data and not voice_fell_back(self.cfg):       # never cache the stand-in voice
                    path.write_bytes(data)
                if data:
                    self._greeting_ulaw = data
            except Exception:
                self._greeting_ulaw = None
        if self.cfg.greeting.strip():
            self._greeting_thread = threading.Thread(target=work, daemon=True)
            self._greeting_thread.start()
        if self.cfg.fillers and self.cfg.brain_provider == "local":
            threading.Thread(target=self._prepare_turn_fillers, daemon=True).start()
        if self.cfg.brain_provider == "local":           # read the fixed prompt into the model's cache now
            threading.Thread(target=warm_local_brain, args=(self.cfg, self._booking_ctx()), daemon=True).start()

    def _prepare_turn_fillers(self) -> None:
        """Short filler clips in the agent's own voice (cached on disk)."""
        from realtime_agent import FILLER_WORDS, trim_silence
        ensure_dirs()
        voice = _voice_key(self.cfg)
        clips = []
        for word in FILLER_WORDS:
            path = SOUNDS_DIR / f"ai-filler-{hashlib.sha1(f'{voice}|{word}'.encode('utf-8')).hexdigest()[:16]}.ulaw"
            try:
                if path.exists() and path.stat().st_size > 0:
                    clips.append(path.read_bytes())
                    continue
                data = trim_silence(voice_to_ulaw(self.cfg, word))
                if data and len(data) < 8000 * 2:
                    if not voice_fell_back(self.cfg):
                        path.write_bytes(data)
                    clips.append(data)
            except Exception:
                continue
        self._turn_fillers = clips

    def _say_turn_filler(self, gen: int) -> None:
        if not self._turn_fillers:
            return
        import random
        choices = [i for i in range(len(self._turn_fillers)) if i != self._last_turn_filler] or [0]
        i = random.choice(choices)
        self._last_turn_filler = i
        with self._out_lock:                   # not counted as "the AI answered" (keeps turn merging)
            if gen == self._speaking_gen:
                self._out += self._turn_fillers[i]

    # -- output queue --------------------------------------------------------
    def _enqueue(self, ulaw: bytes, gen: int) -> None:
        with self._out_lock:
            if gen != self._speaking_gen:
                return
            if not self._first_audio_at and ulaw:
                self._first_audio_at = time.monotonic()
            if ulaw:
                self._audio_started_gen = gen
            self._out += ulaw

    def _rtp_sender(self, call, remote_ip: str, remote_port: int, stop: threading.Event) -> None:
        """Send one RTP packet every 20 ms (silence when idle keeps NAT + jitter buffers happy)."""
        next_t = time.monotonic()
        marker = True
        while not stop.is_set():
            frame = self._take_frame()
            if frame is None:
                frame = b"\xff" * self.FRAME
                marker = True
            else:
                self.frames_played += 1
            pt_byte = (0x80 if marker else 0x00)
            marker = False
            pkt = struct.pack("!BBHII", 0x80, pt_byte, call._rtp_seq, call._rtp_ts, call._rtp_ssrc) + frame
            try:
                call.rtp.sendto(pkt, (remote_ip, remote_port))
            except OSError:
                pass
            call._rtp_seq = (call._rtp_seq + 1) & 0xFFFF
            call._rtp_ts = (call._rtp_ts + self.FRAME) & 0xFFFFFFFF
            next_t += 0.02
            delay = next_t - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.monotonic()

    def _take_frame(self) -> bytes | None:
        with self._out_lock:
            if not self._out:
                return None
            frame = bytes(self._out[: self.FRAME])
            del self._out[: self.FRAME]
        return frame.ljust(self.FRAME, b"\xff")

    def _is_speaking(self) -> bool:
        with self._out_lock:
            return bool(self._out)

    def _stop_speaking(self) -> None:
        with self._out_lock:
            self._out.clear()
            self._speaking_gen += 1

    # -- reply pipeline (runs in a worker thread per turn) ------------------
    def _speak_text(self, text: str, gen: int) -> None:
        text = text.replace("[END]", "").strip()
        if not text:
            return
        resampler = None
        for rate, chunk in voice_pcm(self.cfg, text):
            if gen != self._speaking_gen:
                return
            if resampler is None:
                resampler = Resampler(rate, 8000)
            samples = array("h")
            samples.frombytes(chunk)
            self._enqueue(pcm16_to_ulaw(resampler.feed(samples)), gen)

    def _reply_worker(self, wav: bytes, turn_end_at: float, gen: int, call) -> None:
        turn = _Turn()
        try:
            self._first_audio_at = 0.0
            raw = ""
            spoken_upto = 0          # index into reply text already sent to TTS
            sentences: "queue.Queue[str | None]" = queue.Queue()

            def tts_loop():
                while True:
                    s = sentences.get()
                    if s is None:
                        return
                    try:
                        self._speak_text(s, gen)
                    except Exception as exc:
                        call._emit("ai_error", detail=f"TTS: {exc}")

            tts_thread = threading.Thread(target=tts_loop, daemon=True)
            tts_thread.start()

            def reply_text(txt: str) -> str:
                return split_answer(txt)[1]

            history = [(t.heard, t.reply) for t in self.history[-self.cfg.max_history_turns:]]
            for delta in brain_stream(self.cfg, history, wav=wav, ctx=self._booking_ctx(call)):
                if gen != self._speaking_gen:
                    break
                raw += delta
                rep = reply_text(raw)
                pending = rep[spoken_upto:]
                # Send every complete sentence to TTS immediately; for the very first
                # chunk a comma is enough, so the caller hears something sooner.
                while True:
                    m = _SENTENCE_END.search(pending)
                    if spoken_upto == 0:
                        c = _FIRST_CHUNK_END.search(pending)
                        if c and c.end() >= 8 and (not m or c.end() < m.end()):
                            m = c
                    if not m:
                        break
                    sentence = pending[: m.end()].strip()
                    spoken_upto += m.end()
                    pending = rep[spoken_upto:]
                    if sentence:
                        sentences.put(sentence)
            if gen != self._speaking_gen:
                sentences.put(None)          # superseded by a newer caller turn
                return
            rep = reply_text(raw)
            tail = rep[spoken_upto:].strip()
            if tail and gen == self._speaking_gen:
                sentences.put(tail)
            sentences.put(None)

            turn.heard = split_answer(raw)[0]
            turn.reply = rep.replace("[END]", "").strip()
            if "[END]" in raw:
                self._end_requested = True

            tts_thread.join(timeout=60)
            if turn.reply or turn.heard:
                self.history.append(turn)
            latency = int(((self._first_audio_at or time.monotonic()) - turn_end_at) * 1000)
            call._emit("ai_heard", detail=turn.heard or "(nothing)")
            call._emit("ai_reply", detail=turn.reply or "(silent)", response_ms=latency if turn.reply else 0)
        except Exception as exc:
            call._emit("ai_error", detail=str(exc))
        finally:
            if self._busy_gen == gen:
                self._reply_busy.clear()

    # -- main loop -----------------------------------------------------------
    def run(self, call, remote_ip: str, remote_port: int, result) -> None:
        cfg = self.cfg
        stop = threading.Event()

        send_thread = threading.Thread(target=self._rtp_sender, args=(call, remote_ip, remote_port, stop), daemon=True)
        send_thread.start()

        # Greeting (prepared while ringing; wait briefly if still generating).
        if self._greeting_thread is not None:
            self._greeting_thread.join(timeout=8)
        if self._greeting_ulaw:
            self._enqueue(self._greeting_ulaw, self._speaking_gen)
            call._emit("ai_reply", detail=cfg.greeting, response_ms=0)
        elif cfg.greeting.strip():
            call._emit("ai_error", detail="greeting TTS failed; listening anyway")

        started = time.monotonic()
        noise_floor = 200.0
        speech = array("h")
        in_speech = False
        voiced_ms = 0
        silence_ms = 0
        barge_ms = 0
        pre_roll: list[array] = []

        try:
            while not call.cancel_requested:
                if time.monotonic() - started > cfg.max_call_s:
                    call._emit("ai_end", detail="max AI call duration reached")
                    break
                if self._end_requested and not self._reply_busy.is_set() and not self._is_speaking():
                    time.sleep(0.4)
                    call._emit("completed", detail="agent ended the conversation")
                    result.reached_terminal = True
                    break

                got_packet = False
                for _ in range(32):
                    try:
                        data, _addr = call.rtp.recvfrom(2048)
                    except (BlockingIOError, OSError):
                        break
                    got_packet = True
                    if len(data) < 12:
                        continue
                    pt = data[1] & 0x7F
                    cc = data[0] & 0x0F
                    payload = data[12 + 4 * cc:]
                    if pt not in (0, 8) or not payload:
                        continue
                    if call.record:
                        call._recording.extend(payload if pt == 0 else pcm16_to_ulaw(decode_g711(payload, 8)))
                    samples = decode_g711(payload, pt)
                    frame_ms = max(1, len(samples) // 8)
                    level = _rms(samples)
                    threshold = max(cfg.vad_min_rms, noise_floor * 3.0)
                    voiced = level > threshold
                    if not voiced and not in_speech:
                        noise_floor = 0.95 * noise_floor + 0.05 * level

                    agent_talking = self._is_speaking() or self._reply_busy.is_set()

                    if agent_talking and not cfg.barge_in:
                        continue

                    if voiced:
                        if agent_talking:
                            barge_ms += frame_ms
                            pre_roll.append(samples)
                            pre_roll = pre_roll[-20:]
                            # While audio plays, demand 300 ms (avoid reacting to echo/noise);
                            # while the AI is still thinking, react almost at once.
                            needed = 300 if self._is_speaking() else 80
                            if barge_ms >= needed:
                                self._stop_speaking()
                                self._busy_gen = -1          # the cancelled reply no longer counts
                                self._reply_busy.clear()
                                call._emit("ai_barge_in", detail="caller interrupted")
                                in_speech = True
                                speech = array("h")
                                for p in pre_roll:
                                    speech.extend(p)
                                voiced_ms, silence_ms, barge_ms = barge_ms, 0, 0
                                pre_roll = []
                            continue
                        if not in_speech:
                            in_speech = True
                            speech = array("h")
                            for p in pre_roll[-10:]:   # keep ~200 ms before onset
                                speech.extend(p)
                            voiced_ms, silence_ms = 0, 0
                        speech.extend(samples)
                        voiced_ms += frame_ms
                        silence_ms = 0
                    else:
                        barge_ms = max(0, barge_ms - frame_ms // 2)   # short dips between words don't reset
                        if in_speech:
                            speech.extend(samples)
                            silence_ms += frame_ms
                        else:
                            pre_roll.append(samples)
                            pre_roll = pre_roll[-10:]

                    too_long = in_speech and len(speech) >= cfg.max_utterance_s * 8000
                    if in_speech and (silence_ms >= cfg.silence_ms or too_long):
                        in_speech = False
                        if voiced_ms >= cfg.min_speech_ms:
                            turn_end = time.monotonic()
                            # Caller paused mid-sentence and went on before the AI said anything:
                            # treat both parts as one question.
                            if (self._last_turn_samples is not None
                                    and self._audio_started_gen != self._last_turn_gen
                                    and turn_end - self._last_turn_end < 8):
                                merged = array("h", self._last_turn_samples)
                                merged.extend(speech)
                                speech = merged
                            wav = pcm8k_to_wav(speech)
                            self._stop_speaking()       # never talk over a new turn
                            gen = self._speaking_gen
                            self._last_turn_samples = speech
                            self._last_turn_gen = gen
                            self._last_turn_end = turn_end
                            self._busy_gen = gen
                            self._reply_busy.set()
                            if cfg.fillers and cfg.brain_provider == "local":
                                self._say_turn_filler(gen)
                            threading.Thread(
                                target=self._reply_worker, args=(wav, turn_end, gen, call), daemon=True
                            ).start()
                        speech = array("h")
                        voiced_ms = silence_ms = 0

                call._poll_sip_bye()
                if not got_packet:
                    time.sleep(0.01)
        finally:
            # let the last words finish (max 15 s) unless the caller hung up
            deadline = time.monotonic() + 15
            while (not call.cancel_requested and time.monotonic() < deadline
                   and (self._is_speaking() or self._reply_busy.is_set())):
                call._poll_sip_bye()
                time.sleep(0.05)
            stop.set()
            send_thread.join(timeout=1)
            result.last_node_id = None
            if self.ctx and self.ctx.get("hold_ref"):
                try:
                    import booking
                    booking.release_holds(self.ctx["hold_ref"])     # unconfirmed slot holds are freed at hang-up
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Text-only test (Settings page): what would the agent answer?
# ---------------------------------------------------------------------------

def test_reply(cfg: AgentConfig, user_text: str) -> tuple[str, int]:
    t0 = time.monotonic()
    ctx = local_booking_ctx(cfg) if cfg.brain_provider == "local" else None
    try:
        text = "".join(brain_stream(cfg, [], text=user_text, ctx=ctx))
    finally:
        if ctx and ctx.get("hold_ref"):
            import booking
            booking.release_holds(ctx["hold_ref"])
    reply = split_answer(text)[1].replace("[END]", "").strip()
    return reply, int((time.monotonic() - t0) * 1000)
