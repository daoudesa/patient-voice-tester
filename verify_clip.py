"""Double-check a moment in a call with a second, independent speech-to-text model.

    python verify_clip.py calls/call-07-reschedule 2:09 15

Cuts `seconds` of audio starting at the timestamp, splits the two channels (clinic and
patient), and transcribes each with OpenAI's transcription model. If Deepgram (used live)
and OpenAI agree on what the clinic said, a bug isn't just a transcription glitch.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).parent / ".env")

# RecorderIO writes the remote participant (the clinic) on channel 0, our agent on channel 1.
CHANNELS = {"CLINIC": "c0", "PATIENT": "c1"}


def to_seconds(ts: str) -> float:
    m, s = ts.split(":")
    return int(m) * 60 + float(s)


def main(call_dir: str, ts: str, seconds: float = 15) -> None:
    rec = Path(call_dir) / "recording.ogg"
    client = OpenAI()
    with tempfile.TemporaryDirectory() as tmp:
        for speaker, ch in CHANNELS.items():
            clip = Path(tmp) / f"{speaker}.mp3"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", str(to_seconds(ts)), "-t", str(seconds),
                 "-i", str(rec), "-af", f"pan=mono|c0={ch}", str(clip)],
                check=True,
            )
            with open(clip, "rb") as f:
                text = client.audio.transcriptions.create(model="gpt-4o-transcribe", file=f).text
            print(f"{speaker}: {text.strip() or '(silence)'}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 15)
