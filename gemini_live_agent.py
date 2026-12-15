"""Gemini Live (native audio) agent for live SIP calls.

One WebSocket does everything: the caller's audio is streamed to Gemini as 8 kHz PCM, Gemini
detects the end of speech itself, thinks, and streams its own spoken answer back (24 kHz PCM,
resampled to 8 kHz mu-law for RTP). Barge-in is handled by Gemini ("interrupted").

Business knowledge comes from the RAG knowledge base (rag.py) through a `search_knowledge`
tool: Gemini says a short "একটু দেখে বলছি…" and calls the tool; the hybrid search + reranker
result goes back as the tool response and Gemini answers from it.

The WebSocket is opened and configured while the phone is still ringing.
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
from array import array

import websocket  # websocket-client

from ai_agent import AgentConfig, AgentSession, Resampler, decode_g711, pcm16_to_ulaw

LIVE_URL = ("wss://generativelanguage.googleapis.com/ws/"
            "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}")
# Models that accept the Live WebSocket, with what we measured on a Bangla booking dialog (first audio after a turn).
LIVE_MODELS = (
    ("gemini-4-live", "fastest (~0.4 s), best at booking — recommended"),
    ("gemini-3.8-live", "stable (~0.7 s)"),
    ("gemini-2.5-flash-native-audio-preview-12-2025", "native-audio preview, most natural voice (~1.1 s)"),
    ("gemini-2.5-flash-native-audio-preview-09-2025", "older native-audio preview"),
    ("gemini-3.1-flash-live-preview", "preview — skipped slot checks in tests"),
)
LIVE_VOICES = ("Kore", "Zephyr", "Puck", "Charon", "Fenrir", "Leda", "Orus", "Aoede")

_VOICE_RULES = (
    "\n\nYou are speaking on a live phone call. Speak natural, fluent Bangladeshi Bangla with a native accent, "
    "a calm medium pace and a warm, friendly customer-care tone, unless the caller uses another language "
    "(then answer in their language). Keep every answer short: usually one or two short sentences. "
    "Never read out lists, markdown, symbols or emojis. "
    "This is a two-way conversation: the caller may speak while you are talking, and then you are cut off. "
    "When that happens, do NOT start your previous sentence again — listen to what they just said and answer "
    "that. Never repeat a sentence you already said in this call; if you must come back to a point, say it "
    "differently and shorter. "
    "General knowledge questions may be answered briefly. Business facts are different: NEVER invent the "
    "business's prices, doctors, schedules, address, phone numbers, offers, stock, warranty or delivery times. "
    "When the caller says goodbye or the conversation is clearly finished, say a short goodbye and then call "
    "the end_call function."
)

_RAG_RULES = (
    "\n\nKNOWLEDGE BASE TOOL: for ANY question about this business (services, prices, fees, doctors or staff, "
    "schedules, availability, address, policies, products, offers), first say a very short natural phrase "
    "such as 'একটু দেখে বলছি…' or 'জি, দেখছি…' (in English: 'Let me check…'), then call search_knowledge with a clear search query "
    "(the caller's question, rewritten to be self-contained, in Bangla or English). Answer ONLY from what "
    "the tool returns, in one or two short sentences. If the result does not contain the answer, say "
    "politely that a representative will confirm it. Do not search for greetings or small talk. "
    "While waiting you may ask for a detail you still need (for example the preferred day or time)."
)


# Played by the app the moment a knowledge search starts, if the agent has not said anything yet
# this turn, so the caller never sits in silence while the search + answer run (~1-1.5 s).
SEARCH_FILLERS = ("একটু দেখে বলছি…", "জি, দেখছি…", "এক সেকেন্ড, দেখে নিচ্ছি…")


def search_filler_clips(cfg: AgentConfig) -> list[bytes]:
    """8 kHz mu-law filler clips in the Live voice (made once with Gemini TTS, then cached on disk)."""
    import hashlib
    from ai_agent import DEFAULT_GEMINI_TTS_MODEL, stream_gemini_tts_pcm
    from audio import SOUNDS_DIR, ensure_dirs
    from realtime_agent import trim_silence
    ensure_dirs()
    model = cfg.gemini_tts_model or DEFAULT_GEMINI_TTS_MODEL
    clips = []
    for text in SEARCH_FILLERS:
        key = hashlib.sha1(f"live-filler|{model}|{cfg.live_voice}|{text}".encode("utf-8")).hexdigest()[:16]
        path = SOUNDS_DIR / f"ai-live-filler-{key}.ulaw"
        try:
            if path.exists() and path.stat().st_size > 0:
                clips.append(path.read_bytes())
                continue
            resampler, ulaw = None, bytearray()
            for rate, chunk in stream_gemini_tts_pcm(cfg.gemini_api_key, model, cfg.live_voice, text):
                resampler = resampler or Resampler(rate, 8000)
                samples = array("h")
                samples.frombytes(chunk)
                ulaw += pcm16_to_ulaw(resampler.feed(samples))
            data = trim_silence(bytes(ulaw))
            if data and len(data) < 8000 * 3:            # a filler must be short (< 3 s)
                path.write_bytes(data)
                clips.append(data)
        except Exception:
            continue
    return clips


def call_context(cfg: AgentConfig, caller_phone: str = "", call_id: int | None = None) -> dict:
    """Per-call state shared by the tools: which features are on, who is calling, the slot-hold key."""
    import booking
    use_booking = cfg.booking and bool(booking.doctors(cfg.kb, active_only=True))
    import realestate
    return {"business": cfg.kb, "caller_phone": caller_phone, "call_id": call_id,
            "hold_ref": booking.new_hold_ref(), "rag": _rag_ready(cfg), "booking": use_booking,
            "realestate": realestate.is_real_estate(cfg.kb), "customer_name": cfg.customer_name}


def live_instructions(cfg: AgentConfig, ctx: dict) -> str:
    prompt = cfg.system_prompt.strip()
    if cfg.knowledge.strip():
        prompt += ("\n\nALWAYS-TRUE BUSINESS FACTS (use for questions about the business):\n"
                   + cfg.knowledge.strip())
    prompt += _VOICE_RULES
    if ctx.get("rag"):
        prompt += _RAG_RULES
    if ctx.get("booking"):
        import booking
        prompt += booking.agent_instructions(cfg.kb, ctx.get("caller_phone", ""))
    if ctx.get("realestate"):
        import realestate
        prompt += realestate.agent_instructions(cfg.kb, ctx)
    return prompt


def _tools(ctx: dict) -> list:
    decls = [{
        "name": "end_call",
        "description": "Hang up the phone call. Call this only after you have said goodbye.",
        "behavior": "BLOCKING",
    }]
    if ctx.get("rag"):
        decls.insert(0, {
            "name": "search_knowledge",
            "description": ("Search the business knowledge base (documents about services, prices, doctors, "
                            "schedules, policies). Returns the most relevant passages."),
            "behavior": "BLOCKING",
            "parameters": {
                "type": "OBJECT",
                "properties": {"query": {"type": "STRING",
                                         "description": "Self-contained search query in Bangla or English."}},
                "required": ["query"],
            },
        })
    if ctx.get("booking"):
        import booking
        decls[:0] = [{**d, "behavior": "BLOCKING"} for d in booking.TOOL_DECLARATIONS]
    if ctx.get("realestate"):
        import realestate
        decls[:0] = [{**d, "behavior": "NON_BLOCKING" if d["name"] in realestate.SILENT_TOOLS else "BLOCKING"}
                     for d in realestate.TOOL_DECLARATIONS]
    return [{"functionDeclarations": decls}]


def _rag_ready(cfg: AgentConfig) -> bool:
    if not cfg.rag:
        return False
    try:
        import rag
        return rag.has_documents(cfg.kb)
    except Exception:
        return False


def setup_message(cfg: AgentConfig, ctx: dict, transcribe_input: bool = True) -> dict:
    speech: dict = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": cfg.live_voice or "Kore"}}}
    if cfg.live_language.strip():
        speech["languageCode"] = cfg.live_language.strip()
    setup: dict = {
        "model": f"models/{cfg.live_model}",
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": speech},
        "systemInstruction": {"parts": [{"text": live_instructions(cfg, ctx)}]},
        "tools": _tools(ctx),
        "outputAudioTranscription": {},
        "realtimeInputConfig": {
            "automaticActivityDetection": {
                "silenceDurationMs": max(200, int(cfg.silence_ms)),
                "prefixPaddingMs": 200,
            },
            "activityHandling": "START_OF_ACTIVITY_INTERRUPTS" if cfg.barge_in else "NO_INTERRUPTION",
        },
    }
    # Fast turn-taking: notice the caller's first syllable at once (barge-in) and end their turn as soon as
    # the silence window has passed.
    vad = setup["realtimeInputConfig"]["automaticActivityDetection"]
    vad["startOfSpeechSensitivity"] = "START_SENSITIVITY_HIGH"
    vad["endOfSpeechSensitivity"] = "END_SENSITIVITY_HIGH"
    if "2.5" in cfg.live_model:
        # The 2.5 native-audio models think before speaking unless told not to: that is ~1-3 s of silence.
        setup["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
    if transcribe_input:
        setup["inputAudioTranscription"] = {}
    return {"setup": setup}


def run_tool(cfg: AgentConfig, name: str, args: dict, ctx: dict) -> tuple[dict, str]:
    """Execute one function call. Returns (response object, log line)."""
    if name == "search_knowledge":
        query = str((args or {}).get("query") or "").strip()
        try:
            import rag
            found = rag.search(query, kb=cfg.kb, top_k=3, fast=True)
            context = rag.context_block(found["results"])
            mode = found.get("mode", "")
            ms = found.get("timing", {}).get("total_ms", 0)
        except Exception as exc:
            context, mode, ms = "", f"error: {exc}", 0
        result = context or "No matching information was found in the knowledge base."
        return {"result": result}, f"search: {query} → {len(context)} chars ({mode}, {ms} ms)"
    if name == "end_call":
        return {"result": "ok"}, "end_call"
    import realestate
    if name in realestate.TOOL_NAMES:
        result = realestate.run_tool(name, args, ctx)
        return result, f"{name} {json.dumps(args, ensure_ascii=False)} → {json.dumps(result, ensure_ascii=False)}"
    import booking
    if name in booking.TOOL_NAMES:
        result = booking.run_tool(name, args, ctx)
        brief = {k: result[k] for k in ("status", "error", "when", "serial", "note") if result.get(k)}
        if "slots" in result:
            brief["slots"] = [s["label"] for s in result["slots"]]
        return result, f"{name} {json.dumps(args, ensure_ascii=False)} → {json.dumps(brief, ensure_ascii=False)}"
    return {"error": f"unknown function {name}"}, f"unknown function {name}"


def function_response(fc: dict, response: dict) -> dict:
    """A tool result for Gemini. Note-taking tools answer silently, so the agent doesn't speak again after them."""
    import realestate
    out = {"id": fc.get("id", ""), "name": fc.get("name", ""), "response": response}
    if fc.get("name") in realestate.SILENT_TOOLS:
        out["scheduling"] = "SILENT"
    return out


def _connect(cfg: AgentConfig, ctx: dict, transcribe_input: bool = True, timeout: float = 15):
    ws = websocket.create_connection(LIVE_URL.format(key=cfg.gemini_api_key), timeout=timeout,
                                     enable_multithread=True)
    ws.send(json.dumps(setup_message(cfg, ctx, transcribe_input)))
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        raw = ws.recv()
        if not raw:
            continue
        msg = json.loads(raw)
        if "setupComplete" in msg:
            ws.settimeout(None)
            return ws
        if "error" in msg:
            raise RuntimeError(json.dumps(msg["error"])[:300])
    raise RuntimeError("Gemini Live setup timed out")


def _rate_of(mime: str) -> int:
    m = re.search(r"rate=(\d+)", mime or "")
    return int(m.group(1)) if m else 24000


class GeminiLiveSession(AgentSession):
    """Same call interface as AgentSession (prepare / run), powered by the Gemini Live API."""

    def __init__(self, cfg: AgentConfig):
        super().__init__(cfg)
        self.ws: websocket.WebSocket | None = None
        self._connect_thread: threading.Thread | None = None
        self._connect_error = ""
        self.caller_phone = ""                # set by call_runner before prepare()
        self.db_call_id: int | None = None
        self.ctx: dict = {}
        self._resampler: Resampler | None = None
        self._resampler_rate = 0
        self._heard = ""                      # caller words of the current turn (input transcription)
        self._said = ""                       # agent words of the current turn (output transcription)
        self._last_heard_at = 0.0
        self._turn_audio_started = 0.0
        self._send_lock = threading.Lock()
        self._search_fillers: list[bytes] = []
        self._last_filler = -1

    # -- connection (runs while the phone rings) -----------------------------
    def prepare(self) -> None:
        self.ctx = call_context(self.cfg, self.caller_phone, self.db_call_id)
        if (self.ctx["rag"] or self.ctx["booking"]) and self.cfg.fillers:
            def fillers():
                self._search_fillers = search_filler_clips(self.cfg)
            threading.Thread(target=fillers, daemon=True).start()

        def connect():
            try:
                self.ws = _connect(self.cfg, self.ctx)
            except websocket.WebSocketBadStatusException as exc:
                self._connect_error = f"HTTP {exc.status_code}: {exc}"
            except Exception as exc:
                self._connect_error = str(exc)
        self._connect_thread = threading.Thread(target=connect, daemon=True)
        self._connect_thread.start()

    def _send(self, msg: dict) -> None:
        if self.ws is None:
            return
        try:
            with self._send_lock:
                self.ws.send(json.dumps(msg))
        except Exception:
            pass

    # -- server messages -----------------------------------------------------
    def _play(self, pcm: bytes, rate: int) -> None:
        if self._resampler is None or self._resampler_rate != rate:
            self._resampler = Resampler(rate, 8000)
            self._resampler_rate = rate
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) & ~1])
        self._enqueue(pcm16_to_ulaw(self._resampler.feed(samples)), self._speaking_gen)

    def _flush_turn(self, call) -> None:
        if self._heard.strip():
            call._emit("ai_heard", detail=self._heard.strip())
        if self._said.strip():
            latency = 0
            if self._turn_audio_started and self._last_heard_at:
                latency = max(0, int((self._turn_audio_started - self._last_heard_at) * 1000))
            call._emit("ai_reply", detail=self._said.strip(), response_ms=latency)
        if self.ctx and self.ctx.get("realestate"):
            import realestate
            if self._heard.strip():
                self.ctx.setdefault("heard_log", []).append(self._heard.strip())
            try:
                cb = realestate.ensure_promised_callback(self.ctx, self._said)
                if cb:
                    call._emit("ai_tool", detail=f"request_expert_callback (auto-saved: the agent promised a call) "
                                                 f"→ {json.dumps(cb, ensure_ascii=False)}")
            except Exception as exc:
                print(f"[realestate] callback safety net failed: {exc}", flush=True)
        self._heard = ""
        self._said = ""
        self._turn_audio_started = 0.0

    def _play_search_filler(self) -> None:
        if not self._search_fillers or self._turn_audio_started or self._is_speaking():
            return
        import re as _re
        if _re.search(r"[A-Za-z]{3}", self._heard) and not _re.search(r"[\u0980-\u09FF]", self._heard):
            return                                   # an English-speaking caller: no Bangla filler clip
        import random
        choices = [i for i in range(len(self._search_fillers)) if i != self._last_filler] or [0]
        i = random.choice(choices)
        self._last_filler = i
        self._enqueue(self._search_fillers[i], self._speaking_gen)

    def _handle_tool_calls(self, calls: list, call) -> None:
        import booking
        # Lookups that take a moment get an instant "জি, দেখছি…" so the caller never hears silence.
        if any(fc.get("name") == "search_knowledge" or fc.get("name") in booking.SLOW_TOOLS for fc in calls):
            self._play_search_filler()

        def work():
            responses = []
            for fc in calls:
                t0 = time.monotonic()
                name = fc.get("name", "")
                if name == "end_call" and self._said.strip().endswith(("?", "?")):
                    # the agent just asked something: hanging up now would cut the caller off mid-answer
                    response, log = ({"result": "Not ended: you just asked a question. Wait for the answer."},
                                     "end_call refused (question pending)")
                    call._emit("ai_tool", detail=log, response_ms=0)
                    responses.append(function_response(fc, response))
                    continue
                response, log = run_tool(self.cfg, name, fc.get("args") or {}, self.ctx)
                ms = int((time.monotonic() - t0) * 1000)
                if name == "end_call":
                    self._end_requested = True
                elif name in ("book_appointment", "cancel_appointment"):
                    call._emit("ai_booking", detail=log, response_ms=ms)
                else:
                    call._emit("ai_tool", detail=log, response_ms=ms)
                responses.append(function_response(fc, response))
            self._send({"toolResponse": {"functionResponses": responses}})
        threading.Thread(target=work, daemon=True).start()

    def _receiver(self, call, stop: threading.Event) -> None:
        while not stop.is_set() and self.ws is not None:
            try:
                raw = self.ws.recv()
            except Exception:
                if not stop.is_set():
                    call._emit("ai_error", detail="Gemini Live connection closed")
                    stop.set()
                return
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue

            sc = msg.get("serverContent")
            if sc:
                if sc.get("interrupted"):
                    if self._is_speaking():
                        call._emit("ai_barge_in", detail="caller interrupted")
                    self._stop_speaking()
                    self._resampler = None
                    self._reply_busy.clear()
                it = sc.get("inputTranscription") or {}
                if it.get("text"):
                    self._heard += it["text"]
                    self._last_heard_at = time.monotonic()
                ot = sc.get("outputTranscription") or {}
                if ot.get("text"):
                    self._said += ot["text"]
                for part in (sc.get("modelTurn") or {}).get("parts") or []:
                    blob = part.get("inlineData") or {}
                    if blob.get("data"):
                        if not self._turn_audio_started:
                            self._turn_audio_started = time.monotonic()
                        self._reply_busy.set()
                        self._play(base64.b64decode(blob["data"]), _rate_of(blob.get("mimeType", "")))
                if sc.get("turnComplete"):
                    self._reply_busy.clear()
                    self._flush_turn(call)
                continue

            if "toolCall" in msg:
                self._handle_tool_calls((msg["toolCall"] or {}).get("functionCalls") or [], call)
            elif "goAway" in msg:
                call._emit("ai_error", detail=f"Gemini Live will close soon ({(msg['goAway'] or {}).get('timeLeft', '')})")
            elif "error" in msg:
                call._emit("ai_error", detail=f"Gemini Live: {json.dumps(msg['error'])[:300]}")

    # -- call loop -------------------------------------------------------------
    def run(self, call, remote_ip: str, remote_port: int, result) -> None:
        cfg = self.cfg
        stop = threading.Event()
        send_thread = threading.Thread(target=self._rtp_sender, args=(call, remote_ip, remote_port, stop), daemon=True)
        send_thread.start()

        if self._connect_thread is not None:
            self._connect_thread.join(timeout=15)
        if self.ws is None:
            call._emit("ai_error", detail=f"Gemini Live connect failed: {self._connect_error or 'timeout'}")
            stop.set()
            send_thread.join(timeout=1)
            return

        recv_thread = threading.Thread(target=self._receiver, args=(call, stop), daemon=True)
        recv_thread.start()

        # The agent speaks first.
        greet = cfg.greeting.strip()
        self._send({"clientContent": {"turns": [{"role": "user", "parts": [{"text": (
            f"(The phone call has just connected.) Greet the caller now. Say exactly this, naturally: {greet}"
            if greet else "(The phone call has just connected.) Greet the caller briefly in Bangla and ask how you can help.")}]}],
            "turnComplete": True}})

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
                    batch += decode_g711(payload, pt).tobytes()      # 8 kHz PCM16 little-endian
                    if call.record:
                        call._recording.extend(payload if pt == 0 else pcm16_to_ulaw(decode_g711(payload, pt)))
                if len(batch) >= 640:   # send every ~40 ms
                    self._send({"realtimeInput": {"audio": {
                        "data": base64.b64encode(bytes(batch)).decode("ascii"),
                        "mimeType": "audio/pcm;rate=8000"}}})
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
            if self.ctx.get("hold_ref"):
                import booking
                booking.release_holds(self.ctx["hold_ref"])    # unconfirmed slot holds are freed at hang-up


def live_conversation(cfg: AgentConfig, turns: list[str], caller_phone: str = "",
                      wav_path: str | None = None) -> dict:
    """Typed multi-turn conversation with Gemini Live over one session (tests, Settings → Ask).

    Each caller turn is sent after the agent finished the previous answer; tool calls (knowledge search,
    booking) run exactly as in a phone call. Returns {"connect_ms", "turns": [{"caller", "agent",
    "first_audio_ms", "total_ms", "tools"}]}; with wav_path the whole spoken side is saved as a WAV.
    """
    ctx = call_context(cfg, caller_phone)
    t0 = time.monotonic()
    ws = _connect(cfg, ctx, transcribe_input=False, timeout=30)
    connect_ms = int((time.monotonic() - t0) * 1000)
    pcm, rate, out = bytearray(), 24000, []
    try:
        ws.settimeout(60)
        for text in turns:
            t0 = time.monotonic()
            first_audio, reply, tools = None, "", []
            ws.send(json.dumps({"clientContent": {"turns": [{"role": "user", "parts": [{"text": text}]}],
                                                  "turnComplete": True}}))
            while True:
                raw = ws.recv()
                if not raw:
                    raise RuntimeError("Gemini closed the connection")
                msg = json.loads(raw)
                sc = msg.get("serverContent")
                if sc:
                    for part in (sc.get("modelTurn") or {}).get("parts") or []:
                        blob = part.get("inlineData") or {}
                        if blob.get("data"):
                            first_audio = first_audio or time.monotonic()
                            rate = _rate_of(blob.get("mimeType", ""))
                            pcm += base64.b64decode(blob["data"])
                    reply += (sc.get("outputTranscription") or {}).get("text", "")
                    if sc.get("turnComplete"):
                        break
                elif "toolCall" in msg:
                    responses = []
                    for fc in (msg["toolCall"] or {}).get("functionCalls") or []:
                        t1 = time.monotonic()
                        response, log = run_tool(cfg, fc.get("name", ""), fc.get("args") or {}, ctx)
                        tools.append({"call": log, "ms": int((time.monotonic() - t1) * 1000),
                                      "at_ms": int((t1 - t0) * 1000)})
                        responses.append(function_response(fc, response))
                    ws.send(json.dumps({"toolResponse": {"functionResponses": responses}}))
                elif "error" in msg:
                    raise RuntimeError(json.dumps(msg["error"])[:300])
            out.append({"caller": text, "agent": reply.strip(), "tools": tools,
                        "first_audio_ms": int((first_audio - t0) * 1000) if first_audio else None,
                        "total_ms": int((time.monotonic() - t0) * 1000)})
    finally:
        ws.close()
        if ctx.get("hold_ref"):
            import booking
            booking.release_holds(ctx["hold_ref"])
    if wav_path and pcm:
        import wave
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(pcm))
    return {"connect_ms": connect_ms, "turns": out}


def live_test_reply(cfg: AgentConfig, user_text: str, wav_path: str | None = None) -> dict:
    """One typed question (Settings → Ask): {"reply", "first_audio_ms", "total_ms", "searches", "connect_ms"}."""
    res = live_conversation(cfg, [user_text], wav_path=wav_path)
    turn = res["turns"][0]
    return {"reply": turn["agent"], "searches": turn["tools"], "connect_ms": res["connect_ms"],
            "first_audio_ms": turn["first_audio_ms"], "total_ms": turn["total_ms"]}
