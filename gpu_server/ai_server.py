"""C-Call local AI server (runs on the GPU box next to the C-Call app).

Endpoints (all on one port, default 127.0.0.1:8100):
  GET  /health                 -> what is loaded
  POST /stt?language=bn        -> body: WAV bytes (any rate) -> {"text", "ms"}
  POST /v1/chat/completions    -> streamed pass-through to Ollama (OpenAI format)
  POST /tts                    -> {"text", "voice": "mms"|"parler"|"kokoro", "speaker"} -> raw PCM16 mono
                                  (Content-Type: audio/pcm; rate=<hz>)

Optional auth: set AI_SERVER_TOKEN and send "Authorization: Bearer <token>".
"""
from __future__ import annotations

import io
import os
import threading
import time

import httpx
import numpy as np
import soundfile as sf
import torch
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
TOKEN = os.environ.get("AI_SERVER_TOKEN", "").strip()
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "large-v3-turbo")   # beat large-v3 on 8 kHz Bangla in tests
WARM_LLM = os.environ.get("WARM_LLM", "hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB")
PRELOAD_PARLER = os.environ.get("PRELOAD_PARLER", "0") == "1"   # Indic Parler is gated: needs HF_TOKEN
HISHAB_URL = os.environ.get("HISHAB_URL", "http://127.0.0.1:8101/stt")   # blank = Whisper only
KOKORO_URL = os.environ.get("KOKORO_URL", "http://127.0.0.1:8102/tts")   # Kokoro-82M service (kokoro_tts.py)
BN_PROMPT =os.environ.get("WHISPER_BN_PROMPT", "আসসালামু আলাইকুম। জি, বলুন। আমি বাংলায় কথা বলছি।")
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

app = FastAPI(title="C-Call AI server")
_gpu_lock = threading.Lock()        # one GPU job at a time for STT/TTS (they are short)
_models: dict = {}


def _auth(request: Request) -> None:
    if TOKEN and request.headers.get("authorization", "") != f"Bearer {TOKEN}":
        raise HTTPException(401, "bad token")


# ---------------------------------------------------------------- speech to text
def _whisper():
    if "whisper" not in _models:
        from faster_whisper import WhisperModel
        _models["whisper"] = WhisperModel(WHISPER_MODEL, device=DEVICE,
                                          compute_type="float16" if DEVICE == "cuda" else "int8")
    return _models["whisper"]


def _to_16k(data: np.ndarray, rate: int) -> np.ndarray:
    if data.ndim > 1:
        data = data.mean(axis=1)
    if rate == 16000:
        return data.astype(np.float32)
    n = int(len(data) * 16000 / rate)
    return np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)


@app.post("/stt")
async def stt(request: Request, language: str = "bn"):
    _auth(request)
    raw = await request.body()
    t0 = time.monotonic()
    if language == "bn" and HISHAB_URL:          # Hishab FastConformer: far better phone Bangla
        try:
            r = await _client.post(HISHAB_URL, content=raw, timeout=10)
            if r.status_code == 200:
                return {"text": r.json().get("text", ""), "ms": int((time.monotonic() - t0) * 1000),
                        "engine": "hishab"}
        except Exception as exc:
            print("hishab failed, using whisper:", exc)
    data, rate = sf.read(io.BytesIO(raw), dtype="float32")
    audio = _to_16k(data, rate)

    def run():
        with _gpu_lock:
            segs, _info = _whisper().transcribe(
                audio, language=language or None, beam_size=1, vad_filter=False,
                # a Bangla-script prompt stops Whisper writing Bangla in Hindi/English letters
                initial_prompt=BN_PROMPT if language == "bn" else None,
                repetition_penalty=1.15, no_repeat_ngram_size=4,   # no "ন্ন্ন্ন্…" loops
                condition_on_previous_text=False, without_timestamps=True, temperature=0.0)
            # drop what Whisper invents on noise ("ধন্যবাদ", "subscribe"...)
            return " ".join(s.text.strip() for s in segs
                            if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)).strip()

    import anyio
    text = await anyio.to_thread.run_sync(run)
    return {"text": text, "ms": int((time.monotonic() - t0) * 1000)}


# ---------------------------------------------------------------- LLM (Ollama proxy)
_client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5))


@app.post("/v1/chat/completions")
async def chat(request: Request):
    _auth(request)
    body = await request.body()
    req = _client.build_request("POST", f"{OLLAMA}/v1/chat/completions", content=body,
                                headers={"Content-Type": "application/json"})
    resp = await _client.send(req, stream=True)
    if resp.status_code != 200:
        detail = (await resp.aread()).decode("utf-8", "replace")[:300]
        await resp.aclose()
        return JSONResponse({"error": {"message": f"Ollama {resp.status_code}: {detail}"}}, status_code=502)

    async def relay():
        try:
            async for chunk in resp.aiter_raw():
                yield chunk
        finally:
            await resp.aclose()
    return StreamingResponse(relay(), media_type="text/event-stream")


# ---------------------------------------------------------------- text to speech
def _mms():
    if "mms" not in _models:
        from transformers import AutoTokenizer, VitsModel
        tok = AutoTokenizer.from_pretrained("facebook/mms-tts-ben")
        model = VitsModel.from_pretrained("facebook/mms-tts-ben").to(DEVICE).eval()
        _models["mms"] = (tok, model)
    return _models["mms"]


def _parler():
    if "parler" not in _models:
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer
        name = "ai4bharat/indic-parler-tts"
        model = ParlerTTSForConditionalGeneration.from_pretrained(
            name, torch_dtype=torch.float16 if DEVICE == "cuda" else torch.float32).to(DEVICE).eval()
        tok = AutoTokenizer.from_pretrained(name)
        desc_tok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
        _models["parler"] = (tok, desc_tok, model)
    return _models["parler"]


DEFAULT_SPEAKER = ("Aditi speaks in a warm, friendly and natural Bengali voice at a moderate pace, "
                   "close to the microphone, with very clear audio and no background noise.")


def _tts_pcm(text: str, voice: str, speaker: str) -> tuple[bytes, int]:
    with _gpu_lock, torch.inference_mode():
        if voice == "parler":
            tok, desc_tok, model = _parler()
            torch.manual_seed(7)                       # same seed -> same voice every time
            d = desc_tok(speaker or DEFAULT_SPEAKER, return_tensors="pt").to(DEVICE)
            p = tok(text, return_tensors="pt").to(DEVICE)
            wav = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                 prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask)
            audio = wav.float().cpu().numpy().squeeze()
            rate = model.config.sampling_rate
        else:
            tok, model = _mms()
            torch.manual_seed(7)
            inputs = tok(text, return_tensors="pt").to(DEVICE)
            audio = model(**inputs).waveform.float().cpu().numpy().squeeze()
            rate = model.config.sampling_rate
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0:
        audio = audio * (0.9 / peak)
    return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes(), int(rate)


@app.post("/tts")
async def tts(request: Request):
    _auth(request)
    body = await request.json()
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "text is empty")
    if body.get("voice") == "kokoro":
        import httpx
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(KOKORO_URL, json={"text": text, "speaker": body.get("speaker", "")})
        if r.status_code != 200:
            raise HTTPException(502, f"kokoro: {r.text[:200]}")
        return Response(r.content, media_type=r.headers.get("content-type", "audio/pcm; rate=24000"))
    import anyio
    pcm, rate = await anyio.to_thread.run_sync(
        _tts_pcm, text, body.get("voice", "mms"), body.get("speaker", ""))
    return Response(pcm, media_type=f"audio/pcm; rate={rate}")


# ---------------------------------------------------------------- health / warm-up
@app.get("/health")
async def health():
    return {"device": DEVICE, "gpu": torch.cuda.get_device_name(0) if DEVICE == "cuda" else "",
            "loaded": sorted(_models), "whisper": WHISPER_MODEL}


@app.on_event("startup")
def warm_up() -> None:
    def work():
        try:
            _whisper().transcribe(np.zeros(16000, dtype=np.float32), language="bn", beam_size=1)
        except Exception as exc:
            print("whisper warm-up failed:", exc)
        for voice in ("mms", "parler") if PRELOAD_PARLER else ("mms",):
            try:
                _tts_pcm("জি, বলছি।", voice, "")
            except Exception as exc:
                print(f"{voice} warm-up failed:", exc)
        try:   # load the LLM into GPU memory now, not on the first call
            httpx.post(f"{OLLAMA}/api/generate", json={"model": WARM_LLM, "prompt": "hi",
                       "keep_alive": -1, "options": {"num_predict": 1}}, timeout=300)
        except Exception as exc:
            print("LLM warm-up failed:", exc)
        print("warm-up done:", sorted(_models))
    threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("AI_SERVER_HOST", "127.0.0.1"),
                port=int(os.environ.get("AI_SERVER_PORT", "8100")))
