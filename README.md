# C-Call IVR

C-Call IVR is a self-hosted Flask web console for outbound SIP voice calls, one-way voice broadcasts, editable IVR menus, Bangla TTS prompts, ecommerce order calls, and call analytics.

It runs with local SQLite by default, so a new Windows user can usually start it by double-clicking `run.bat`.

## What Is Included

- **Outbound SIP calling** with your own SIP trunk credentials.
- **Direct voice broadcasts** to one number or bulk numbers.
- **Text-to-speech audio** using gTTS, ElevenLabs, or Google Gemini TTS.
- **Audio upload support** with automatic FFmpeg conversion to 8 kHz mu-law for RTP playback.
- **Editable IVR flow builder** with menu, message, transfer, and hangup nodes.
- **Editable demo IVR template** for a Bangla solar panel business.
- **Node editing** for prompt text, node name, type, transfer number, timeout, retries, uploaded audio, and regenerated TTS audio.
- **Flow deletion** from the Flows page or Edit Flow page.
- **DTMF/keypad tracking** for customer journeys.
- **Call recordings** and playback when recording is enabled.
- **Ecommerce order-call API** with API key generation, WooCommerce example, and a local test-order form.
- **Bangla in-app guide** for first-time users.
- **Provider transfer support** using SIP REFER when available.
- **App-side bridge fallback** that can dial an agent and relay RTP audio if SIP REFER is blocked.
- **SQLite by default**, with optional PostgreSQL/Docker mode through `DATABASE_URL`.
- **AI phone agent** that holds a live Bangla/English conversation on outbound calls (see below).

## Transfer and Bridging Notes

Transfer nodes work in two stages:

1. The app first tries a normal SIP blind transfer using `REFER`.
2. If the provider does not support `REFER`, the app tries app-side bridging:
   - keeps the customer call alive,
   - places a second outbound call to the agent number,
   - relays RTP audio between customer and agent.

Important limitation: app-side bridging needs your SIP account/provider to allow two simultaneous outbound calls from the same account. If the provider blocks concurrent calls, the bridge may fail with an agent-call timeout or rejection. For production-grade call-center transfer, Asterisk or FreeSWITCH is still the most reliable option.

## Windows Quick Start

1. Download or clone this repository.
2. Double-click:

```bat
run.bat
```

The launcher will:

- check for Python and try to install Python 3.12 with `winget` if missing,
- check for FFmpeg and try to install it with `winget` if missing,
- create `.venv`,
- install Python packages from `requirements.txt`,
- create `.env` from `.env.example` if needed,
- initialize the database,
- start the app at `http://127.0.0.1:5000`.

If `winget` is not available, install Python 3.10+ and FFmpeg manually, then run `run.bat` again.

## First Setup in the Web UI

Open `http://127.0.0.1:5000`, then go to **Settings**.

Configure:

- `SIP_DOMAIN`
- `SIP_PORT`
- `SIP_USER`
- `SIP_PASSWORD`
- `Dial Format`

For Bangladesh numbers, try `Local BD` first. If calls fail, try `E.164` or `Digits only`, depending on your provider.

For TTS:

- gTTS works without an API key and is a good default.
- ElevenLabs needs an ElevenLabs API key. Use **Test API**, **Fetch Voices**, and **Test Voice**.
- Gemini needs a Google AI Studio API key. The recommended model is `gemini-2.5-flash-preview-tts`.

## Demo IVR

Go to **Flows** and click:

```text
Add Bangla Solar Panel Demo IVR
```

This creates an editable Bangla IVR flow for a solar panel business:

- `1` new quotation
- `2` package information
- `3` service support
- `4` EMI/payment information
- `0` representative transfer
- `9` return to main menu from submenus

The demo intentionally does not include a real transfer phone number. Edit the transfer node and add your own agent number before testing transfer/bridge.

## Ecommerce Order Call API

The Ecommerce page creates an API key and exposes:

```http
POST /api/v1/order-call
```

You can authenticate with:

```http
X-API-Key: YOUR_API_KEY
```

Example JSON:

```json
{
  "phone": "+8801700000000",
  "order_id": "ORD-1001",
  "customer_name": "Test Customer",
  "total_amount": "500 BDT",
  "items": "Solar package",
  "message": "Optional custom message"
}
```

Use the **Test Order Call** form on the Ecommerce page before integrating WooCommerce, Shopify, n8n, Zapier, or a custom backend.

## AI Phone Agent

The **AI Agent Call** button on the Dashboard places a call where an AI talks with the customer: it listens,
answers in Bangla or English (matching the caller), and hangs up when the customer says goodbye.
Configure it in **Settings → AI Agent**.

### Recommended setup: own GPU server (fastest, ~0.4–0.6 s per reply)

| Part | What runs it |
| --- | --- |
| Hearing (speech-to-text) | Hishab FastConformer on the GPU (Bangla), Whisper large-v3-turbo as backup |
| Brain | NVIDIA Nemotron 3.5 Bolt E4B through Ollama on the GPU |
| Voice | ElevenLabs `eleven_v4_turbo` (Bangladeshi voices, ~0.15 s), or Kokoro-82M / MMS on the GPU (free), or Gemini TTS |
| Phone line | The C-Call SIP engine on the same GPU server; SIP/RTP leaves through a Bangladesh VPS over WireGuard so BD SIP providers accept it |

**GPU needed:** ~7 GB VRAM (8 GB card works, 12 GB is comfortable), ~25 GB disk. Use a *dedicated* GPU: shared/time-sliced
GPUs pause for 30–70 s at random, which makes calls go silent.

**Install on the GPU server** (Ubuntu 22.04/24.04 with an NVIDIA driver):

```bash
git clone https://github.com/Ronyah390/C-Call.git && cd C-Call
VPS_IP=<your BD VPS IP> VPS_WG_PUBKEY=<VPS WireGuard public key> bash gpu_server/setup_gpu.sh
```

On the Bangladesh VPS, allow the GPU through (the setup script prints the GPU's public key):

```bash
GPU_WG_PUBKEY=<key printed by setup_gpu.sh> bash gpu_server/setup_vps_route.sh
```

This installs Ollama + the E4B model, Hishab, Whisper, Kokoro and the app, and starts them as services
(`ccall-ai`, `ccall-hishab`, `ccall-kokoro`, `ccall-app`). The panel listens only on the server itself; open it from your PC with:

```bash
ssh -L 5000:127.0.0.1:5000 -p <ssh port> ubuntu@<gpu ip>
```

then browse `http://127.0.0.1:5000`.

**Then in Settings → AI Agent:**

1. Brain: **Own GPU server**, address `http://127.0.0.1:8100`, model `hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB`.
2. Voice: **ElevenLabs** (paste API key, voice id, model `eleven_v4_turbo`), or **Kokoro** for a free local voice.
3. Fill **Knowledge base** with your real business facts (hours, prices, address). The agent never invents
   business facts; if something is missing it says a representative will confirm.
4. Optional: greeting on/off, barge-in (caller can interrupt).

Then enter a number on the Dashboard and press **AI Agent Call**. Every turn (what the caller said, the reply and
the response time) is shown on the call's detail page.

### Cloud-only options (no GPU)

In Settings → AI Agent you can instead pick **OpenAI Realtime**, **Google Gemini** or **OpenRouter** as the brain.
These need only API keys, but replies take ~1–2 s.

### Running cost (measured)

- ElevenLabs `eleven_v4_turbo`: ~65 credits per call minute (≈ $0.01/min on the Creator plan).
- Hearing and brain on your own GPU: no per-minute cost, only the GPU rental.

### Licences

Hishab FastConformer is CC-BY-NC (non-commercial): ask Hishab before commercial use, or use Whisper.
Nemotron Bolt E4B (NVIDIA open model licence) and Kokoro-82M (Apache-2.0) allow commercial use.

## Manual Install

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python app.py
```

Open:

```text
http://127.0.0.1:5000
```

## Optional PostgreSQL Mode

By default the app uses SQLite at:

```text
instance/c_call_ivr.db
```

To use PostgreSQL, set `DATABASE_URL` in `.env`:

```env
DATABASE_URL=postgresql://ivr:ivr@127.0.0.1:5432/ivr
```

Then run `run.bat`. If Docker is available, the launcher can start the included `docker-compose.yml`.

## Files

| File | Purpose |
| --- | --- |
| `app.py` | Flask routes, settings, dashboard, flows, ecommerce API |
| `ivr_engine.py` | SIP/RTP IVR engine, DTMF, REFER transfer, app-side bridge |
| `direct_sip_call.py` | Direct one-way SIP call helper |
| `call_runner.py` | Background call orchestration |
| `audio.py` | TTS generation, audio conversion, phone helpers |
| `db.py` | SQLite/PostgreSQL database wrapper |
| `templates/` | Web UI templates |
| `static/style.css` | UI styling |
| `run.bat` / `run.ps1` | Windows one-click launcher |
| `seed_demo.py` | Optional solar-panel demo seeder |
| `ai_agent.py` | AI phone agent: turn-taking, hearing/brain/voice providers, prompts |
| `realtime_agent.py` | OpenAI Realtime speech-to-speech agent |
| `gpu_server/ai_server.py` | GPU AI server: speech-to-text, Ollama proxy, local voices |
| `gpu_server/hishab_stt.py` | Hishab Bangla speech-to-text service |
| `gpu_server/kokoro_tts.py` | Kokoro-82M voice service |
| `gpu_server/setup_gpu.sh` | One-shot GPU server install (AI, SIP app, WireGuard route) |
| `gpu_server/setup_vps_route.sh` | Bangladesh VPS side of the SIP route |

## What Is Not Committed

The repository intentionally ignores:

- `.env`
- `.venv/`
- `instance/`
- generated audio
- uploaded audio
- recordings
- local database files
- logs
- API key files such as `*-api.json`

This prevents saved SIP credentials, API keys, phone numbers, recordings, and local call history from being pushed.

## Troubleshooting

- **No SIP ready status:** Check SIP domain, username, password, and port.
- **SIP 503 or call rejected:** Change Dial Format in Settings.
- **TTS preview fails:** Test API key from Settings, fetch voices, and try another model/voice.
- **Call audio is distorted:** If Settings preview is clean, it is usually RTP/network/provider jitter.
- **Transfer failed: REFER timed out:** Provider likely blocks SIP REFER. The app will try bridge fallback.
- **Bridge failed:** Provider may block two simultaneous calls, or the agent did not answer.
- **Audio conversion fails:** Install FFmpeg or set `FFMPEG_PATH` in `.env`.
- **AI agent call is silent:** check `journalctl -u ccall-ai` on the GPU server. "waiting for a GPU slot" means the
  GPU is shared and paused; move to a dedicated GPU.
- **AI agent answers in the wrong language or invents facts:** fill the Knowledge base and keep replies short.

## License

MIT
