# Patient Voice Tester

An automated "patient" that phones a medical practice's AI receptionist, holds a realistic
conversation for one of 14 scenarios, records both sides, and flags bugs in the receptionist's
behavior.

Built with **LiveKit Agents (pipeline mode)**: Deepgram Nova-3 STT → OpenAI `gpt-4.1-mini` → Deepgram
Aura-2 TTS, with Silero VAD and LiveKit's semantic turn detector. Calls go out over a Twilio
Elastic SIP trunk connected to LiveKit. See [ARCHITECTURE.md](ARCHITECTURE.md) for why.

## Quick start

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python agent.py download-files      # local turn-detector / VAD weights
cp .env.example .env                # then fill it in (see below)

python call.py --all                # place every scenario call, one after another
python analyze.py                   # LLM triage of transcripts -> calls/FINDINGS.md
```

Other commands:

```bash
python call.py --list               # list scenarios
python call.py refill_basic cancel  # run specific scenarios
```

Each call is saved to `calls/call-NN-<scenario>/`:
- `recording.ogg`: stereo Opus recording (left: clinic, right: patient bot)
- `transcript.txt`: timestamped transcript of both sides
- `analysis.md`: automated findings (after `analyze.py`)

The bot will only ever dial the assessment number (`+1-805-439-8008`); this is hard-coded in `call.py`.

## Setup: accounts and keys

| Variable | Where to get it |
|---|---|
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | cloud.livekit.io → your project → Settings → API Keys |
| `DEEPGRAM_API_KEY` | console.deepgram.com → API Keys |
| `OPENAI_API_KEY` | platform.openai.com → API Keys |
| `SIP_OUTBOUND_TRUNK_ID` | created in the steps below (starts with `ST_`) |
| `PATIENT_NAME`, `PATIENT_DOB`, `PATIENT_PHONE` | optional: the patient you registered in the practice's test portal, used for existing-patient scenarios |

### Connecting to the phone network (Twilio → LiveKit)

1. **Twilio**: upgrade from trial (trial accounts can't call unverified numbers and play a trial
   message on every call) and buy one US voice number.
2. **Twilio → Elastic SIP Trunking → Trunks → Create new SIP Trunk**.
   - *Termination*: set a Termination SIP URI, e.g. `my-patient-bot.pstn.twilio.com`.
   - *Termination → Authentication → Credential Lists*: create a username + password.
   - *Numbers*: attach the number you bought.
3. **LiveKit Cloud → Telephony → SIP trunks → Create new trunk → Outbound**:
   - Address: the Termination SIP URI from step 2
   - Numbers: your Twilio number in E.164 (e.g. `+18055551234`)
   - Username / password: the credential list from step 2
4. Copy the trunk ID (`ST_...`) into `SIP_OUTBOUND_TRUNK_ID`.

## Project layout

| File | What it does |
|---|---|
| `agent.py` | LiveKit worker: dials out, runs the STT→LLM→TTS pipeline, saves recording and transcript |
| `scenarios.py` | 14 patient personas: goals, hidden details, and the specific behaviors each one probes |
| `call.py` | One command to start the worker, dispatch scenario calls, and wait for each to finish |
| `analyze.py` | Sends each transcript to a stronger LLM for a first-pass bug review |
| `BUG_REPORT.md` | Verified bugs, each checked against the recording |
