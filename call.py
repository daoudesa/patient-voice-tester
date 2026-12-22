"""Place test calls: one command starts the worker, runs the scenarios, and waits for each call.

    python call.py --list                     # show scenarios
    python call.py schedule_basic             # one call
    python call.py schedule_basic cancel      # several, back to back
    python call.py --all                      # every scenario

Recordings and transcripts land in calls/call-NN-<scenario>/.
If you already run `python agent.py start` in another terminal, pass --no-worker.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from livekit import api

from agent import AGENT_NAME
from scenarios import SCENARIOS, get_scenario

load_dotenv()

# Safety rail: this bot must only ever call the assessment line.
TEST_LINE = "+18054398008"
ROOT = Path(__file__).parent


def start_worker() -> subprocess.Popen:
    """Run agent.py as a subprocess and block until it has registered with LiveKit."""
    (ROOT / "calls").mkdir(exist_ok=True)
    log = open(ROOT / "calls" / "worker.log", "a")
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "agent.py"), "start"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    ready = threading.Event()

    def pump() -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            log.write(line)
            log.flush()
            if "registered worker" in line:
                ready.set()
            # surface our own logs and errors, hide the framework's chatter
            if "patient-bot" in line or "ERROR" in line or "call failed" in line:
                print("  worker |", line.rstrip())

    threading.Thread(target=pump, daemon=True).start()
    print("Starting worker...")
    if not ready.wait(timeout=60):
        proc.terminate()
        sys.exit("Worker didn't register within 60s; see calls/worker.log")
    print("Worker ready.")
    return proc


async def run_call(lk: api.LiveKitAPI, scenario_id: str) -> None:
    room = f"call-{scenario_id}-{uuid.uuid4().hex[:6]}"
    calls_dir = ROOT / "calls"
    before = {p.name for p in calls_dir.iterdir() if p.is_dir()} if calls_dir.exists() else set()
    print(f"\n=== {scenario_id}: {get_scenario(scenario_id).title} (room {room})")
    await lk.agent_dispatch.create_dispatch(
        api.CreateAgentDispatchRequest(
            agent_name=AGENT_NAME,
            room=room,
            metadata=json.dumps({"scenario": scenario_id, "phone_number": TEST_LINE}),
        )
    )

    # The room exists while the call is live; when it's gone, the call is over.
    start = time.time()
    seen = False
    while True:
        await asyncio.sleep(3)
        rooms = await lk.room.list_rooms(api.ListRoomsRequest(names=[room]))
        if rooms.rooms:
            seen = True
        elif seen or time.time() - start > 60:
            break
    print(f"=== call ended after {int(time.time() - start)}s, waiting for recording...")

    # The worker saves files after the room closes; wait for the new call folder.
    for _ in range(30):
        new = [p for p in calls_dir.iterdir() if p.is_dir() and p.name not in before] \
            if calls_dir.exists() else []
        if new and (new[0] / "meta.json").exists():
            print(f"=== saved {new[0].relative_to(ROOT)}")
            return
        await asyncio.sleep(1)
    print("!!! no recording folder appeared; check calls/worker.log")


async def main(ids: list[str]) -> None:
    async with api.LiveKitAPI() as lk:
        for i, sid in enumerate(ids):
            await run_call(lk, sid)
            if i < len(ids) - 1:
                await asyncio.sleep(10)  # don't hammer the test line


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scenarios", nargs="*")
    p.add_argument("--all", action="store_true", help="run every scenario")
    p.add_argument("--list", action="store_true", help="list scenarios and exit")
    p.add_argument("--no-worker", action="store_true", help="use an already-running worker")
    args = p.parse_args()

    if args.list or not (args.scenarios or args.all):
        for s in SCENARIOS:
            print(f"  {s.id:20s} {s.title}")
        sys.exit(0)

    ids = [s.id for s in SCENARIOS] if args.all else args.scenarios
    for sid in ids:
        get_scenario(sid)  # fail fast on typos

    worker = None if args.no_worker else start_worker()
    try:
        asyncio.run(main(ids))
    finally:
        if worker:
            worker.terminate()
            worker.wait(timeout=20)
