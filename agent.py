"""The patient bot: a LiveKit Agents worker that dials the test line and plays a scenario.

Run it with `python agent.py start` (or let `call.py` start it for you). Each call is a
LiveKit "job": call.py dispatches the job with the scenario id in its metadata, this
worker joins a fresh room, dials out over SIP, and talks to whoever answers.

Pipeline: Deepgram STT -> OpenAI LLM -> Deepgram TTS, with Silero VAD and LiveKit's
turn detector deciding when the other side has finished speaking.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from livekit import api
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    cli,
    function_tool,
    get_job_context,
    inference,
    room_io,
)
from livekit.plugins import deepgram, openai, silero

from scenarios import Scenario, apply_registered_identity, build_instructions, get_scenario

load_dotenv()
logger = logging.getLogger("patient-bot")

AGENT_NAME = "patient-bot"
CALLEE_IDENTITY = "clinic"
CALLS_DIR = Path(__file__).parent / "calls"
MAX_CALL_SECONDS = 4 * 60  # hard stop so a stuck call can't run up the phone bill
SILENCE_NUDGE_SECONDS = 7  # say "hello?" if nobody talks after pickup


class PatientAgent(Agent):
    def __init__(self, scenario: Scenario) -> None:
        # The clinic is in California; give the patient today's local date so it doesn't
        # invent weekdays (call 1: it claimed Dec 22, 2026 was a Friday).
        today = datetime.now(ZoneInfo("America/Los_Angeles"))
        super().__init__(instructions=build_instructions(scenario, today))
        self.scenario = scenario

    @function_tool
    async def end_call(self, ctx: RunContext) -> str | None:
        """Hang up the phone. Only call this once the receptionist has confirmed what you
        needed and you have already said goodbye out loud."""
        # Let the goodbye finish playing before we drop the line.
        await ctx.wait_for_playout()

        # Calls 3 and 5: the model hung up mid-booking ("Please move the 9:45 one then." *click*)
        # without hearing the confirmation or saying goodbye. Refuse unless the last thing the
        # patient actually said was a goodbye.
        last = next((i.text_content or "" for i in reversed(ctx.session.history.items)
                     if i.type == "message" and i.role == "assistant"), "")
        if not any(w in last.lower() for w in ("bye", "take care", "have a good", "have a great")):
            logger.info("end_call refused: no goodbye yet (last line: %r)", last[-80:])
            # Phrased so the model just carries on, instead of apologising out loud
            # (call 10: "Sorry, I didn't get to say goodbye...").
            return ("The call is still connected. Don't mention this note. Keep listening and "
                    "respond naturally to the receptionist; end with a goodbye before hanging up.")

        await asyncio.sleep(1.0)  # let the clinic's own goodbye land, like a person would
        logger.info("patient ended the call")
        await hang_up()
        return None


async def hang_up() -> None:
    ctx = get_job_context()
    # Deleting the room disconnects the SIP participant, which hangs up the phone call.
    await ctx.api.room.delete_room(api.DeleteRoomRequest(room=ctx.room.name))


def prewarm(proc) -> None:
    # Load the VAD model once per process instead of on every call.
    proc.userdata["vad"] = silero.VAD.load()


# One idle process is plenty: we place one call at a time.
server = AgentServer(setup_fnc=prewarm, num_idle_processes=1)


async def on_session_end(ctx: JobContext) -> None:
    """Save the stereo recording and a timestamped transcript once the call is over."""
    meta = json.loads(ctx.job.metadata or "{}")
    report = ctx.make_session_report()

    # Nothing was said (the call failed or never connected): don't save an empty folder.
    if not any(i.type == "message" for i in report.chat_history.items):
        logger.warning("no conversation happened, not saving this call")
        return

    CALLS_DIR.mkdir(exist_ok=True)
    n = len([p for p in CALLS_DIR.iterdir() if p.is_dir()]) + 1
    out = CALLS_DIR / f"call-{n:02d}-{meta.get('scenario', 'unknown')}"
    out.mkdir()

    if report.audio_recording_path and Path(report.audio_recording_path).exists():
        shutil.copy(report.audio_recording_path, out / "recording.ogg")

    t0 = report.audio_recording_started_at or report.started_at or 0
    lines = []
    gaps = []  # seconds between the clinic finishing and the patient starting to speak
    clinic_stopped = None
    for item in report.chat_history.items:
        if item.type != "message" or item.role not in ("user", "assistant"):
            continue
        text = (item.text_content or "").strip()
        if not text:
            continue
        # From the bot's point of view the clinic is the "user" and the patient is the "assistant".
        speaker = "PATIENT" if item.role == "assistant" else "CLINIC"
        started = item.metrics.get("started_speaking_at") or item.created_at
        if speaker == "CLINIC":
            clinic_stopped = item.metrics.get("stopped_speaking_at")
        elif clinic_stopped and started > clinic_stopped:
            gaps.append(started - clinic_stopped)
            clinic_stopped = None
        secs = max(0, int(started - t0))
        cut = " [interrupted]" if item.interrupted else ""
        lines.append(f"[{secs // 60}:{secs % 60:02d}] {speaker}: {text}{cut}")

    scenario = get_scenario(meta["scenario"]) if "scenario" in meta else None
    header = [
        f"Scenario: {scenario.id} - {scenario.title}" if scenario else "Scenario: unknown",
        f"Date: {datetime.now():%Y-%m-%d %H:%M}",
        f"Duration: {int(report.duration or 0)}s",
        f"Patient response latency: median {_median(gaps):.2f}s over {len(gaps)} turns"
        if gaps else "Patient response latency: n/a",
        "Timestamps mark when each turn started, relative to the start of recording.ogg.",
        "",
    ]
    (out / "transcript.txt").write_text("\n".join(header + lines) + "\n")
    (out / "meta.json").write_text(json.dumps(
        {**meta, "duration_s": report.duration, "response_latency_s": gaps}, indent=2))
    logger.info("saved call to %s", out)


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    return s[len(s) // 2] if s else 0.0


@server.rtc_session(agent_name=AGENT_NAME, on_session_end=on_session_end)
async def entrypoint(ctx: JobContext) -> None:
    meta = json.loads(ctx.job.metadata or "{}")
    scenario = apply_registered_identity(get_scenario(meta["scenario"]))
    phone_number = meta["phone_number"]
    logger.info("starting scenario %s, dialing %s", scenario.id, phone_number)

    session = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=deepgram.STT(model="nova-3", language="en-US", smart_format=True),
        llm=openai.LLM(model=os.getenv("LLM_MODEL", "gpt-4.1-mini"), temperature=0.7),
        tts=deepgram.TTS(model=scenario.voice or os.getenv("TTS_VOICE", "aura-2-orion-en")),
        turn_handling={
            # Semantic turn detection: waits if the clinic pauses mid-sentence ("let me check..."),
            # responds fast when they clearly finished a question.
            "turn_detection": inference.TurnDetector(),
            # Call 1: at 0.4s the patient cut in during the clinic's mid-turn pauses
            # ("One moment while I set that up... [pause]") and the STT transcript sometimes
            # landed after the turn was already committed. 0.8s fixed both without feeling slow.
            "endpointing": {"min_delay": 0.8, "max_delay": 4.0},
            # Start drafting a reply while the clinic is still finishing, to cut latency.
            "preemptive_generation": {"enabled": True},
        },
    )

    # Track whether the clinic has said anything yet, for the silence nudge.
    clinic_spoke = asyncio.Event()

    @session.on("user_input_transcribed")
    def _on_transcribed(ev) -> None:
        if ev.is_final and ev.transcript.strip():
            clinic_spoke.set()

    if scenario.barge_in:
        setup_barge_in(session)

    # Join the room first; the session needs a live connection to publish audio.
    await ctx.connect()

    # Start listening before dialing so we never miss the clinic's greeting.
    await session.start(
        agent=PatientAgent(scenario),
        room=ctx.room,
        room_options=room_io.RoomOptions(
            participant_identity=CALLEE_IDENTITY,
            delete_room_on_close=True,  # if the clinic hangs up, end the job too
        ),
    )

    try:
        await ctx.api.sip.create_sip_participant(
            api.CreateSIPParticipantRequest(
                room_name=ctx.room.name,
                sip_trunk_id=os.environ["SIP_OUTBOUND_TRUNK_ID"],
                sip_call_to=phone_number,
                participant_identity=CALLEE_IDENTITY,
                participant_name="Clinic",
                wait_until_answered=True,
            )
        )
    except api.TwirpError as e:
        logger.error("call failed: %s (SIP status %s)", e.message, e.metadata.get("sip_status_code"))
        ctx.shutdown()
        return

    logger.info("call answered")
    asyncio.create_task(_hard_stop())

    # The clinic normally greets first; if the line stays silent, prompt it like a person would.
    try:
        await asyncio.wait_for(clinic_spoke.wait(), timeout=SILENCE_NUDGE_SECONDS)
    except asyncio.TimeoutError:
        session.generate_reply(instructions="The line is quiet. Just say 'Hello?' and nothing else.")


def setup_barge_in(session: AgentSession) -> None:
    """Once per call, cut the clinic off mid-sentence, like an impatient caller.

    We wait until the clinic has been talking for a couple of seconds (so it's a real
    interruption, not just a quick reply), then make the patient speak over it.
    """
    state = {"done": False, "task": None}

    async def interrupt_after_delay() -> None:
        await asyncio.sleep(2.5)
        if not state["done"]:
            state["done"] = True
            logger.info("barge-in: interrupting the clinic")
            # allow_interruptions=False: the clinic is still talking, and normally that
            # would immediately cancel our reply. Here we want to talk over it on purpose.
            session.generate_reply(
                instructions="Cut in mid-sentence, impatiently: say something like "
                "'Sorry, sorry, actually,' and then change or redirect your request. Keep it short.",
                allow_interruptions=False,
            )

    @session.on("user_state_changed")
    def _on_state(ev) -> None:
        # Only start interrupting after the first exchange so the call gets going normally.
        if state["done"] or len(session.history.items) < 4:
            return
        if ev.new_state == "speaking":
            state["task"] = asyncio.create_task(interrupt_after_delay())
        elif state["task"]:
            state["task"].cancel()


async def _hard_stop() -> None:
    await asyncio.sleep(MAX_CALL_SECONDS)
    logger.warning("max call duration reached, hanging up")
    await hang_up()


if __name__ == "__main__":
    cli.run_app(server)
