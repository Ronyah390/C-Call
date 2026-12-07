"""Bangla speech-to-text with Hishab's FastConformer (NVIDIA NeMo), as a tiny HTTP service.

POST /stt  body: WAV bytes (any rate)  ->  {"text": "...", "ms": 42}
Runs in its own venv (NeMo needs different library versions than the main AI server).
Model licence: CC-BY-NC-4.0 (non-commercial) - ask Hishab before commercial use.
"""
import io
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

import numpy as np
import soundfile as sf
import torch
import nemo.collections.asr as nemo_asr

MODEL = os.environ.get("HISHAB_MODEL", "hishab/titu_stt_bn_fastconformer")
model = nemo_asr.models.ASRModel.from_pretrained(MODEL).to("cuda" if torch.cuda.is_available() else "cpu").eval()
lock = Lock()


def to16k(data, rate):
    if data.ndim > 1:
        data = data.mean(axis=1)
    if rate == 16000:
        return data.astype(np.float32)
    n = int(len(data) * 16000 / rate)
    return np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)


def transcribe(audio):
    with lock, torch.inference_mode():
        r = model.transcribe([audio], verbose=False)[0]
    return (r.text if hasattr(r, "text") else str(r)).strip()


transcribe(np.zeros(16000, dtype=np.float32))     # warm-up


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        t0 = time.monotonic()
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            data, rate = sf.read(io.BytesIO(raw), dtype="float32")
            body = {"text": transcribe(to16k(data, rate)), "ms": int((time.monotonic() - t0) * 1000)}
            code = 200
        except Exception as exc:
            body, code = {"error": str(exc)}, 400
        out = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("Hishab STT ready:", MODEL, flush=True)
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("HISHAB_PORT", "8101"))), Handler).serve_forever()
