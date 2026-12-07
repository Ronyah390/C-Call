"""OpenAI Realtime (speech-to-speech) agent for live SIP calls.

One WebSocket does everything: the caller's 8 kHz mu-law RTP audio is streamed to
the model as-is (audio/pcmu), the model detects end of speech itself (server VAD),
thinks, and streams its spoken answer back as mu-law, which goes straight to RTP.
No transcoding, no separate STT/TTS hops: the lowest-latency path we have.

The WebSocket is opened and configured while the phone is still ringing.
"""
from __future__ import annotations

import base64
import json
import queue
import threading
import time
import urllib.request
from array import array

import websocket  # websocket-client

from ai_agent import (_FIRST_CHUNK_END, _SENTENCE_END, AgentConfig, AgentSession, Resampler,
                      decode_g711, pcm16_to_ulaw, stream_tts_pcm)

REALTIME_URL = "wss://api.openai.com/v1/realtime?model={model}"
OPENAI_TTS_URL = "https://api.openai.com/v1/audio/speech"
OPENAI_TTS_MODEL = "gpt-4o-mini-tts"
REALTIME_VOICES = ("marin", "cedar", "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse")

_COMMON_RULES = (
    "Keep every answer short: usually one or two short sentences. Never use lists, markdown or emojis. "
    "General knowledge questions (for example the capital of a country) may be answered normally and briefly. "
    "Only business facts are restricted: NEVER invent the company's address, prices, phone numbers, offers, "
    "stock, warranty or delivery times. If those are not in the KNOWLEDGE BASE, say politely that a "
    "representative will confirm it. "
    "When the caller says goodbye or the conversation is clearly finished, say a short goodbye "
    "and then call the end_call function."
)

# OpenAI speaks itself: voice style instructions make sense.
_VOICE_RULES = (
    "\n\nYou are speaking on a live phone call. Speak natural, fluent Bangladeshi Bangla with a native "
    "accent, a calm medium pace and a warm, friendly customer-care tone, unless the caller uses another "
    "language. " + _COMMON_RULES
)

# OpenAI writes text that a separate voice (Fish) reads aloud: no stage directions.
_TEXT_RULES = (
    "\n\nYou are on a live phone call. Your text is read aloud to the caller by a speech engine, word "
    "for word. Write only the exact words to say, in natural spoken Bangladeshi Bangla (or the caller's "
    "language). Never describe your tone, pace, pauses or actions, and never write things like "
    "'একটু থেমে ভাবছি' or comments about how you speak. Never repeat a sentence. "
    "The phone system already says a short filler word (জি / হ্যাঁ / আচ্ছা) the moment the caller stops "
    "talking, so do NOT start your answer with জি, হ্যাঁ, আচ্ছা or ঠিক আছে: start directly with the answer. "
    + _COMMON_RULES
)


def realtime_instructions(cfg: AgentConfig) -> str:
    prompt = cfg.system_prompt.strip()
    if cfg.knowledge.strip():
        prompt += ("\n\nKNOWLEDGE BASE (use this for questions about the business):\n"
                   + cfg.knowledge.strip())
    if cfg.realtime_voice_engine == "fish":
        if cfg.greeting.strip():
            prompt += f"\n\nAt the start of the call you already greeted the caller with: \"{cfg.greeting.strip()}\""
        return prompt + _TEXT_RULES
    return prompt + _VOICE_RULES


def stream_openai_tts(api_key: str, text: str, voice: str):
    """Yield (24000, pcm16 chunk) from OpenAI text-to-speech (used as the Fish fallback)."""
    body = {"model": OPENAI_TTS_MODEL, "input": text, "voice": voice or "marin", "response_format": "pcm",
            "instructions": "Speak natural, warm Bangladeshi Bangla at a calm pace."}
    req = urllib.request.Request(OPENAI_TTS_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        leftover = b""
        while True:
            chunk = resp.read(4096)
            if not chunk:
                break
            chunk = leftover + chunk
            cut = len(chunk) & ~1
            leftover = chunk[cut:]
            if cut:
                yield 24000, chunk[:cut]


_CANCELLED = object()   # queue marker: the answer was cancelled, speak nothing more

# Said the moment the caller stops talking (Fish voice), while the real answer is prepared.
FILLER_WORDS = ("জি…", "হ্যাঁ…", "আচ্ছা…", "জি, বলছি…")


def trim_silence(ulaw: bytes, threshold: int = 300, keep_tail_ms: int = 60) -> bytes:
    """Cut leading/trailing near-silence from a mu-law clip so fillers play instantly."""
    from ai_agent import ULAW_DECODE
    frame = 80   # 10 ms
    loud = [i for i in range(0, len(ulaw), frame)
            if max(abs(ULAW_DECODE[b]) for b in ulaw[i:i + frame]) > threshold]
    if not loud:
        return ulaw
    start = max(0, loud[0] - frame)
    end = min(len(ulaw), loud[-1] + frame + keep_tail_ms * 8)
    return ulaw[start:end]


class RealtimeSession(AgentSession):
    """Same call interface as AgentSession (prepare / run), powered by OpenAI Realtime."""

    def __init__(self, cfg: AgentConfig):
        super().__init__(cfg)
        self.ws: websocket.WebSocket | None = None
        self._connect_thread: threading.Thread | None = None
        self._connect_error = ""
        self._cur_item = ""
        self._item_start_frame = 0
        self._cancelled_items: set[str] = set()
        self._speech_stopped_at = 0.0
        self._pending_latency: int | None = None
        self.event_log: list | None = None     # set to [] to record server event types (debugging)
        # Voice: "fish" = OpenAI writes text, Fish Audio speaks it; "openai" = realtime voice.
        self.fish = cfg.realtime_voice_engine == "fish"
        self._resp_qs: dict[str, queue.Queue] = {}      # response id -> text deltas for its worker
        self._fillers: list[bytes] = []                  # short "জি…" clips in the Fish voice
        self._last_filler = -1
        self._filler_until = 0.0                         # monotonic time the current filler ends

    # -- connection (runs while the phone rings) -----------------------------
    def _session_config(self) -> dict:
        cfg = self.cfg
        session = {
            "type": "realtime",
            "model": cfg.realtime_model,
            "output_modalities": ["audio"],
            "instructions": realtime_instructions(cfg),
            "audio": {
                "input": {
                    "format": {"type": "audio/pcmu"},
                    "turn_detection": {
                        "type": "server_vad",
                        "threshold": 0.5,
                        "prefix_padding_ms": 300,
                        "silence_duration_ms": max(200, int(cfg.silence_ms)),
                        "create_response": True,
                        "interrupt_response": bool(cfg.barge_in),
                    },
                    "transcription": {"model": "gpt-4o-mini-transcribe", "language": "bn"},
                },
                "output": {"format": {"type": "audio/pcmu"}, "voice": cfg.realtime_voice or "marin"},
            },
            "tools": [{
                "type": "function",
                "name": "end_call",
                "description": "Hang up the phone call. Call this only after you have said goodbye.",
                "parameters": {"type": "object", "properties": {}, "required": []},
            }],
            "tool_choice": "auto",
        }
        if self.fish:
            session["output_modalities"] = ["text"]
            del session["audio"]["output"]
        return session

    def prepare(self) -> None:
        if self.fish:
            AgentSession.prepare(self)      # Fish greeting, generated + cached while ringing
            if self.cfg.fillers:
                threading.Thread(target=self._prepare_fillers, daemon=True).start()
        def connect():
            try:
                ws = websocket.create_connection(
                    REALTIME_URL.format(model=self.cfg.realtime_model),
                    header=[f"Authorization: Bearer {self.cfg.openai_api_key}"],
                    timeout=15,
                    enable_multithread=True,
                )
                ws.send(json.dumps({"type": "session.update", "session": self._session_config()}))
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    ev = json.loads(ws.recv())
                    if ev.get("type") == "session.updated":
                        break
                    if ev.get("type") == "error":
                        raise RuntimeError(ev.get("error", {}).get("message", "session.update failed"))
                ws.settimeout(None)
                self.ws = ws
            except Exception as exc:
                self._connect_error = str(exc)
        self._connect_thread = threading.Thread(target=connect, daemon=True)
        self._connect_thread.start()

    def _send(self, event: dict) -> None:
        if self.ws is not None:
            try:
                self.ws.send(json.dumps(event))
            except Exception:
                pass

    # -- server events -------------------------------------------------------
    def _played_ms_of_current_item(self) -> int:
        return max(0, (self.frames_played - self._item_start_frame) * 20)

    def _receiver(self, call, stop: threading.Event) -> None:
        while not stop.is_set() and self.ws is not None:
            try:
                raw = self.ws.recv()
            except Exception:
                if not stop.is_set():
                    call._emit("ai_error", detail="realtime connection closed")
                    stop.set()
                return
            if not raw:
                continue
            try:
                ev = json.loads(raw)
            except ValueError:
                continue
            t = ev.get("type", "")
            if self.event_log is not None:
                self.event_log.append((round(time.monotonic(), 2), t, ev.get("error") or ""))

            if t == "response.output_audio.delta":
                item = ev.get("item_id", "")
                if item in self._cancelled_items:
                    continue
                if item != self._cur_item:
                    self._cur_item = item
                    with self._out_lock:
                        queued = len(self._out) // self.FRAME
                    self._item_start_frame = self.frames_played + queued
                if self._speech_stopped_at and self._pending_latency is None:
                    self._pending_latency = int((time.monotonic() - self._speech_stopped_at) * 1000)
                self._enqueue(base64.b64decode(ev.get("delta", "")), self._speaking_gen)

            elif t == "input_audio_buffer.speech_started":
                self._speech_stopped_at = 0.0
                self._pending_latency = None
                if self.fish:
                    if self.cfg.barge_in and (self._is_speaking() or self._reply_busy.is_set()):
                        was_speaking = self._is_speaking()
                        self._stop_speaking()          # also cancels Fish TTS still downloading
                        self._cancel_fish_replies()
                        self._reply_busy.clear()
                        self._send({"type": "response.cancel"})
                        if was_speaking:
                            call._emit("ai_barge_in", detail="caller interrupted")
                elif self._is_speaking() and self.cfg.barge_in:
                    played = self._played_ms_of_current_item()
                    self._stop_speaking()
                    if self._cur_item:
                        self._cancelled_items.add(self._cur_item)
                        # Tell the model how much of its answer the caller actually heard.
                        self._send({"type": "conversation.item.truncate", "item_id": self._cur_item,
                                    "content_index": 0, "audio_end_ms": played})
                    call._emit("ai_barge_in", detail="caller interrupted")

            elif t == "input_audio_buffer.speech_stopped":
                self._speech_stopped_at = time.monotonic()
                self._pending_latency = None
                if self.fish:
                    self._play_filler()

            elif t == "conversation.item.input_audio_transcription.completed":
                text = (ev.get("transcript") or "").strip()
                if text:
                    call._emit("ai_heard", detail=text)

            elif t == "response.output_audio_transcript.done":
                text = (ev.get("transcript") or "").strip()
                if text:
                    call._emit("ai_reply", detail=text, response_ms=self._pending_latency or 0)
                self._speech_stopped_at = 0.0
                self._pending_latency = None

            elif t == "response.created":
                self._reply_busy.set()
                if self.fish:
                    rid = (ev.get("response") or {}).get("id", "")
                    if self._resp_qs:
                        # A newer answer replaces any older one still in progress (never mix texts).
                        self._cancel_fish_replies()
                        if not self._filler_playing():
                            self._stop_speaking()
                    q: queue.Queue = queue.Queue()
                    self._resp_qs[rid] = q
                    turn_end = self._speech_stopped_at or time.monotonic()
                    gen = self._speaking_gen
                    threading.Thread(target=self._fish_reply_worker, args=(q, gen, turn_end, call),
                                     daemon=True).start()

            elif t == "response.output_text.delta":
                if self.fish:
                    q = self._resp_qs.get(ev.get("response_id", ""))
                    if q is not None:
                        q.put(ev.get("delta", ""))

            elif t == "response.done":
                resp = ev.get("response") or {}
                if self.fish:
                    q = self._resp_qs.pop(resp.get("id", ""), None)
                    if q is not None:
                        # Cancelled answers are dropped; finished ones get spoken to the end.
                        q.put(_CANCELLED if resp.get("status") in ("cancelled", "failed") else None)
                else:
                    self._reply_busy.clear()
                if resp.get("status") == "failed":
                    details = resp.get("status_details") or {}
                    err = (details.get("error") or {}).get("message") or json.dumps(details)[:200]
                    call._emit("ai_error", detail=f"response failed: {err}")
                for out in resp.get("output") or []:
                    if out.get("type") == "function_call" and out.get("name") == "end_call":
                        self._end_requested = True

            elif t == "response.function_call_arguments.done":
                if ev.get("name") == "end_call":
                    self._end_requested = True

            elif t == "error":
                err = ev.get("error") or {}
                if err.get("code") not in ("response_cancel_not_active",):
                    call._emit("ai_error", detail=f"realtime: {err.get('message', err)}")

    # -- Fish voice ------------------------------------------------------------
    def _speak(self, text: str, gen: int, call) -> None:
        """Speak `text` with Fish S3; on failure fall back to OpenAI TTS so the caller never hears silence."""
        text = text.strip()
        if not text or gen != self._speaking_gen:
            return

        def play(stream) -> bool:
            resampler = None
            produced = False
            for rate, chunk in stream:
                if gen != self._speaking_gen:
                    return True
                if resampler is None:
                    resampler = Resampler(rate, 8000)
                samples = array("h")
                samples.frombytes(chunk)
                self._enqueue(pcm16_to_ulaw(resampler.feed(samples)), gen)
                produced = True
            return produced

        try:
            if play(stream_tts_pcm(self.cfg.api_key, self.cfg.tts_model, text, self.cfg.tts_voice)):
                return
            raise RuntimeError("no audio returned")
        except Exception as exc:
            call._emit("ai_error", detail=f"Fish voice failed ({exc}); using OpenAI voice for this reply")
        try:
            play(stream_openai_tts(self.cfg.openai_api_key, text, self.cfg.realtime_voice))
        except Exception as exc:
            call._emit("ai_error", detail=f"fallback voice failed: {exc}")

    def _cancel_fish_replies(self) -> None:
        for q in self._resp_qs.values():
            q.put(_CANCELLED)
        self._resp_qs.clear()

    # -- fillers ("জি…") ------------------------------------------------------
    def _prepare_fillers(self) -> None:
        """Make the filler clips in the same Fish voice (cached on disk, so later calls are instant)."""
        import hashlib
        from audio import SOUNDS_DIR, ensure_dirs
        from ai_agent import tts_to_ulaw
        ensure_dirs()
        clips = []
        for word in FILLER_WORDS:
            key = hashlib.sha1(f"{self.cfg.tts_model}|{self.cfg.tts_voice}|{word}".encode("utf-8")).hexdigest()[:16]
            path = SOUNDS_DIR / f"ai-filler-{key}.ulaw"
            try:
                if path.exists() and path.stat().st_size > 0:
                    clips.append(path.read_bytes())
                    continue
                data = trim_silence(tts_to_ulaw(self.cfg.api_key, self.cfg.tts_model, word, self.cfg.tts_voice))
                if data and len(data) < 8000 * 2:        # a filler must be short (< 2 s)
                    path.write_bytes(data)
                    clips.append(data)
            except Exception:
                continue
        self._fillers = clips

    def _filler_playing(self) -> bool:
        return time.monotonic() < self._filler_until and self._is_speaking()

    def _play_filler(self) -> None:
        """Say a short filler the instant the caller stops, unless the agent is already talking."""
        if not self._fillers or self._is_speaking():
            return
        import random
        choices = [i for i in range(len(self._fillers)) if i != self._last_filler] or [0]
        i = random.choice(choices)
        self._last_filler = i
        clip = self._fillers[i]
        self._enqueue(clip, self._speaking_gen)
        self._filler_until = time.monotonic() + len(clip) / 8000

    def _fish_reply_worker(self, q: queue.Queue, gen: int, turn_end: float, call) -> None:
        """Collect streamed reply text; speak the first phrase at once, the rest as one request."""
        text = ""
        spoken = 0
        done = False
        try:
            while not done:
                delta = q.get()
                if delta is _CANCELLED:
                    return                     # answer was cancelled: say nothing more
                if delta is None:
                    done = True
                else:
                    text += delta
                if gen != self._speaking_gen:
                    return
                if spoken == 0:
                    m = _SENTENCE_END.search(text)
                    c = _FIRST_CHUNK_END.search(text)
                    if c and c.end() >= 8 and (not m or c.end() < m.end()):
                        m = c
                    if m:
                        self._first_audio_at = 0.0
                        self._speak(text[: m.end()], gen, call)
                        spoken = m.end()
            rest = text[spoken:].strip()
            if rest:
                if spoken == 0:
                    self._first_audio_at = 0.0
                self._speak(rest, gen, call)
            if gen == self._speaking_gen and text.strip():
                latency = int(((self._first_audio_at or time.monotonic()) - turn_end) * 1000)
                call._emit("ai_reply", detail=text.strip(), response_ms=max(0, latency))
        finally:
            if gen == self._speaking_gen:
                self._reply_busy.clear()

    # -- call loop -------------------------------------------------------------
    def run(self, call, remote_ip: str, remote_port: int, result) -> None:
        cfg = self.cfg
        stop = threading.Event()
        send_thread = threading.Thread(target=self._rtp_sender, args=(call, remote_ip, remote_port, stop), daemon=True)
        send_thread.start()

        if self._connect_thread is not None:
            self._connect_thread.join(timeout=15)
        if self.ws is None:
            call._emit("ai_error", detail=f"realtime connect failed: {self._connect_error or 'timeout'}")
            stop.set()
            send_thread.join(timeout=1)
            return

        recv_thread = threading.Thread(target=self._receiver, args=(call, stop), daemon=True)
        recv_thread.start()

        # The agent speaks first.
        greet = cfg.greeting.strip()
        if self.fish:
            if self._greeting_thread is not None:
                self._greeting_thread.join(timeout=8)
            if self._greeting_ulaw:
                self._enqueue(self._greeting_ulaw, self._speaking_gen)
                call._emit("ai_reply", detail=greet, response_ms=0)
            elif greet:
                # Fish could not make the greeting: speak it now (Fish retry, then OpenAI voice).
                threading.Thread(target=self._speak, args=(greet, self._speaking_gen, call), daemon=True).start()
                call._emit("ai_reply", detail=greet, response_ms=0)
        else:
            self._send({"type": "response.create", "response": {
                "instructions": (f"Greet the caller now. Say exactly this, naturally: {greet}" if greet
                                 else "Greet the caller briefly in Bangla and ask how you can help."),
            }})

        started = time.monotonic()
        batch = bytearray()
        try:
            while not call.cancel_requested and not stop.is_set():
                if time.monotonic() - started > cfg.max_call_s:
                    call._emit("ai_end", detail="max AI call duration reached")
                    break
                if self._end_requested and not self._reply_busy.is_set() and not self._is_speaking():
                    time.sleep(0.4)
                    call._emit("completed", detail="agent ended the conversation")
                    result.reached_terminal = True
                    break

                got = False
                for _ in range(32):
                    try:
                        data, _addr = call.rtp.recvfrom(2048)
                    except (BlockingIOError, OSError):
                        break
                    got = True
                    if len(data) < 12:
                        continue
                    pt = data[1] & 0x7F
                    cc = data[0] & 0x0F
                    payload = data[12 + 4 * cc:]
                    if pt not in (0, 8) or not payload:
                        continue
                    if pt == 8:   # A-law from the far end: convert to mu-law for the model
                        payload = pcm16_to_ulaw(decode_g711(payload, 8))
                    batch += payload
                    if call.record:
                        call._recording.extend(payload)
                if len(batch) >= 320:   # send every ~40 ms
                    self._send({"type": "input_audio_buffer.append",
                                "audio": base64.b64encode(bytes(batch)).decode("ascii")})
                    batch.clear()
                call._poll_sip_bye()
                if not got:
                    time.sleep(0.01)
        finally:
            deadline = time.monotonic() + 10
            while (not call.cancel_requested and not stop.is_set() and time.monotonic() < deadline
                   and (self._is_speaking() or self._reply_busy.is_set())):
                call._poll_sip_bye()
                time.sleep(0.05)
            stop.set()
            try:
                if self.ws is not None:
                    self.ws.close()
            except Exception:
                pass
            send_thread.join(timeout=1)
            recv_thread.join(timeout=2)


def realtime_test_reply(cfg: AgentConfig, user_text: str) -> tuple[str, int]:
    """Text-only check of the realtime model with the agent's instructions (Settings → Ask)."""
    t0 = time.monotonic()
    ws = websocket.create_connection(
        REALTIME_URL.format(model=cfg.realtime_model),
        header=[f"Authorization: Bearer {cfg.openai_api_key}"], timeout=30)
    try:
        ws.send(json.dumps({"type": "session.update", "session": {
            "type": "realtime", "model": cfg.realtime_model, "output_modalities": ["text"],
            "instructions": realtime_instructions(cfg)}}))
        ws.send(json.dumps({"type": "conversation.item.create", "item": {
            "type": "message", "role": "user", "content": [{"type": "input_text", "text": user_text}]}}))
        ws.send(json.dumps({"type": "response.create"}))
        text = ""
        while True:
            ev = json.loads(ws.recv())
            t = ev.get("type", "")
            if t == "response.output_text.delta":
                text += ev.get("delta", "")
            elif t == "response.done":
                break
            elif t == "error":
                raise RuntimeError(ev.get("error", {}).get("message", "realtime error"))
        return text.strip(), int((time.monotonic() - t0) * 1000)
    finally:
        ws.close()
