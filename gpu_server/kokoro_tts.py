"""Kokoro-82M text-to-speech as a tiny HTTP service (Apache-2.0, ~80 ms per sentence on GPU).

POST /tts  body: {"text": "...", "speaker": "<optional English voice, e.g. am_michael>"}
           -> raw PCM16 mono, Content-Type "audio/pcm; rate=24000"
English sentences use a native English voice. Kokoro has no Bangla voice, so Bangla sentences are
turned into phonemes by espeak-ng (Bengali) and read by the Hindi voice: understandable, but accented.
Runs in its own venv (~/kokoro-venv) so its packages cannot clash with the main AI server.
"""
import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

import numpy as np
import torch
from kokoro import KModel, KPipeline
from misaki import espeak

HOST, PORT = "127.0.0.1", int(os.environ.get("KOKORO_PORT", "8102"))
EN_VOICE = os.environ.get("KOKORO_EN_VOICE", "af_heart")
BN_VOICE = os.environ.get("KOKORO_BN_VOICE", "hf_alpha")
SPEED = float(os.environ.get("KOKORO_SPEED", "1.0"))
RATE = 24000
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

model = KModel().to(DEVICE).eval()
en_pipe = KPipeline(lang_code="a", model=model)          # American English
hi_pipe = KPipeline(lang_code="h", model=False)          # only used to load Hindi voice packs
bn_g2p = espeak.EspeakG2P(language="bn")
lock = Lock()
_packs: dict = {}

BANGLA = re.compile(r"[ঀ-৿]")
SENTENCE = re.compile(r"(?<=[।.!?;])\s+")


def _pack(voice: str):
    if voice not in _packs:
        pipe = hi_pipe if voice.startswith("h") else en_pipe
        _packs[voice] = pipe.load_voice(voice).to(DEVICE)
    return _packs[voice]


def _bangla(text: str) -> np.ndarray:
    ps, _ = bn_g2p(text)
    ps = ps[:510]                                          # Kokoro's phoneme limit
    if not ps:
        return np.zeros(0, dtype=np.float32)
    out = model(ps, _pack(BN_VOICE)[len(ps) - 1], SPEED)
    return (out.audio if hasattr(out, "audio") else out).float().cpu().numpy()


def _english(text: str, voice: str) -> np.ndarray:
    parts = [r.audio.float().cpu().numpy() for r in en_pipe(text, voice=voice, speed=SPEED) if r.audio is not None]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def synth(text: str, speaker: str = "") -> bytes:
    voice = speaker if re.fullmatch(r"[ab][fm]_\w+", speaker or "") else EN_VOICE
    gap = np.zeros(int(RATE * 0.12), dtype=np.float32)
    chunks = []
    with lock, torch.inference_mode():
        for sent in (s.strip() for s in SENTENCE.split(text)):
            if not sent:
                continue
            audio = _bangla(sent) if BANGLA.search(sent) else _english(sent, voice)
            if audio.size:
                chunks += [audio, gap]
    audio = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    peak = float(np.max(np.abs(audio)))
    if peak > 0:
        audio = audio * (0.9 / peak)
    return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()


synth("জি, বলছি।")                                       # warm-up (loads both voices)
synth("Hello, how can I help you?")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        t0 = time.monotonic()
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            text = (body.get("text") or "").strip()
            if not text:
                raise ValueError("text is empty")
            out, code, ctype = synth(text, body.get("speaker", "")), 200, f"audio/pcm; rate={RATE}"
        except Exception as exc:
            out, code, ctype = json.dumps({"error": str(exc)}).encode(), 400, "application/json"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(out)))
        self.send_header("X-Synth-Ms", str(int((time.monotonic() - t0) * 1000)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Kokoro TTS on {HOST}:{PORT} ({DEVICE})", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
