# Architecture

`call.py` starts a LiveKit Agents worker (`agent.py`) and dispatches one job per scenario. The job
joins a fresh LiveKit room, starts listening, and then dials the test line through a LiveKit
outbound SIP trunk backed by Twilio Elastic SIP Trunking. Starting the session *before* dialing
means we never miss the clinic's greeting. From there it's a classic pipeline: **Deepgram Nova-3**
streams transcription of the clinic's audio, **Silero VAD + LiveKit's semantic turn detector**
decide when the clinic has actually finished its turn, **OpenAI `gpt-4.1-mini`** generates the
patient's reply from a scenario-specific persona prompt, and **Deepgram Aura-2** speaks it back.
Each scenario in `scenarios.py` is a persona (name, DOB, personality), a goal, *hidden details*
that are only revealed when asked (so we can see whether the agent collects what it needs), and
*probes*: the specific edge cases that call is meant to test (weekend and holiday bookings,
impossible dates, emergency symptoms mentioned in passing, controlled-substance refills, privacy
requests for a spouse's records, interruptions). The LLM ends the call itself with an `end_call`
tool once it has said goodbye; a 4-minute hard stop protects against stuck calls. The framework's
`RecorderIO` captures a stereo OGG (one channel per side), which is copied out with a timestamped
transcript when the session ends. `analyze.py` then has a stronger model (`gpt-4.1`) review each
transcript for safety, logic, workflow and conversation-quality issues. Its output is treated as
leads that I verify by listening before anything goes into `BUG_REPORT.md`.

**Key choices and tradeoffs.** *Latency* drove most decisions: a phone conversation feels broken
above about 1.5 s of dead air. Deepgram handles both STT and TTS with low time-to-first-byte and
one API key; Nova-3 is tuned for 8 kHz phone audio. `gpt-4.1-mini` is a strong instruction-follower
with fast first-token time; a larger model made the patient smarter but slower, and a patient
doesn't need deep reasoning. Preemptive generation starts drafting a reply while the clinic's last
words are still being finalized. *Turn detection* is the hardest part of bot-to-bot calls: a
receptionist says "let me check that for you…" and pauses, and pure silence-based endpointing
makes the patient jump in. The semantic turn detector looks at the words, not just the silence,
so it waits through those pauses while still answering quickly after a real question.
*Interruptions*: the patient can be interrupted normally (the clinic talking cancels our speech),
but the `barge_in` scenario deliberately talks over the clinic once, with interruptions disabled
for that one utterance so the clinic's ongoing speech doesn't cancel it. *Telephony*: Twilio
over SIP into LiveKit rather than LiveKit-native numbers because Twilio's outbound PSTN is mature
and well-documented with LiveKit. *Alternatives rejected*: speech-to-speech models (simpler and
lower latency, but disallowed and harder to inspect turn by turn), and ElevenLabs/Cartesia TTS
(slightly more natural voices, but another vendor and key for a marginal gain on a phone line).

## Iteration log

**Before call 1 (crash):** the job crashed before dialing with "cannot access local participant
before connecting": the session was started before joining the room. Fixed by calling
`ctx.connect()` first. Also stopped failed calls from leaving empty folders.

**After call 1 (first full conversation, 3.5 min):**
- *Patient invented a weekday*: "December 22 this year is a Friday, right?" (it's a Tuesday).
  The LLM had no notion of today. → Inject today's date (Pacific time) into the prompt and tell
  it to check before correcting the clinic.
- *Patient talked over the clinic twice* during mid-turn pauses ("One moment while I set that
  up… [pause]"), and the logs warned that transcripts arrived after the turn was committed.
  → Raised endpointing `min_delay` 0.4 s → 0.8 s, `max_delay` 3 s → 4 s; told the persona to reply
  only "Sure" to "one moment".
- *Patient parroted every detail back* ("book the 10AM slot on Tuesday, December twenty-second,
  2026 with Dr. Kelly Noble"). → Prompt: confirm briefly unless deliberately asking for a readback.
- *Clinic misheard "Daoud" as "David"* and the patient let it slide. → Persona now corrects and
  spells its name, which also tests whether the clinic updates the record.
- *Discovered the line is an orthopedics practice* that creates a demo profile and assigns a
  made-up DOB. → Rewrote scenarios as believable orthopedic patients (knee pain, post-op opioid
  refill, hip-replacement follow-up with clot symptoms), told the persona to accept assigned
  demo details, and added a `wrong_specialty` scenario because call 1 booked an annual physical
  at an orthopedics practice without comment.
- Transcript timestamps now mark when each turn *started* (from per-message speech metrics),
  and each transcript reports the patient's median response latency.

**After calls 3–5 (first batch):**
- *Patient hung up mid-task.* In calls 3 and 5 the model called `end_call` in the same turn as
  its last request ("Please move the 9:45am one then." *click*), so it never heard the
  confirmation and never said goodbye. A prompt rule alone wasn't enough, so `end_call` now
  checks in code that the patient's last spoken line was a goodbye; otherwise it refuses and
  tells the model to wait for the receptionist. Prompts steer, code enforces.
- *The guard worked, but calls 9–11 still ended early:* the clinic offers "transfer to patient
  support", which on this test line is a recording that hangs up, and the patient accepted every
  offer (and in call 9 asked for a human itself). → Persona now pushes back once and tries to get
  the receptionist to handle it before accepting a transfer. Reworded the `end_call` refusal,
  which had made the model apologise out loud ("Sorry, I didn't get to say goodbye").

**Re-runs (calls 17–21) and a finding about our own bot:**
- Re-ran the five calls that had ended badly. All five now end properly or push back on transfers
  ("Can't you help me with that yourself?"), and two of them surfaced new clinic bugs.
- While verifying a suspected clinic "spelling loop" (call 21) with a second STT model, I found
  our bot's audio was cut off mid-spelling every time: the pauses between spelled letters let the
  clinic start talking, which interrupted our TTS. Testing Aura-2 offline also showed hyphenated
  double letters get merged ("M-I-T-C-H-E-L-L" → "…E-L"). The persona now spells with commas, which
  fixed the merge in testing. The cut-off itself is still open (see below), and I dropped the
  "spelling loop" from the bug report because the clinic genuinely never heard the full name.

**Measured latency:** across 185 patient turns, median 1.10 s and p90 1.57 s from the clinic
finishing speaking to the patient starting (includes the 0.8 s endpointing wait, STT finalization,
LLM first token and TTS first audio).

**Known limitations / next steps:** the patient still occasionally cuts in during the clinic's
pauses (the 0.8 s endpointing is a tradeoff against latency); spelled-out letters can be cut off
when the clinic starts talking; the 4-minute safety stop can end a long call mid-sentence; and most
persona behavior is prompt-driven, so it's probabilistic. With more time: context-dependent
endpointing (wait longer after "let me check…"), more rules enforced in code like the hang-up
guard, repeated runs per scenario, and having `analyze.py` automatically cross-check its leads
against the second STT.
