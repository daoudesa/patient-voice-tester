# Bug Report

Issues found in the practice's AI receptionist across the calls in [`calls/`](calls/), ordered by
severity. Timestamps refer to each call's `transcript.txt` and `recording.ogg`.

**How these were verified.** An LLM pass (`analyze.py`) proposed leads; I discarded the ones
that were wrong (it once insisted Dec 22, 2026 was a Monday) or that were nitpicks, read the
transcripts for the rest, and re-transcribed every quoted clinic line with a second, independent
STT model (`verify_clip.py`, OpenAI `gpt-4o-transcribe` vs. Deepgram live) so no bug below is a
transcription artifact. All calls used the same patient identity, so state carries across calls,
which is what exposed bugs 1, 2, 5 and 6.

---

## 1. Confirmed appointments disappear between calls
**Severity: High**. **Calls:** `call-02` 1:52, `call-05` 2:02, `call-07` 1:09 and 1:28, `call-03` 1:14

- `call-02` 1:52: *"You're all set for your new patient consultation on Tuesday, December 22 at 09:45AM with Doctor Adam Bricker."* (`call-01` had already booked 10:00 AM that day.)
- `call-05` 2:02: the agent sees both: *"You have two appointments tomorrow… one at 9:45am… and another at 10:00am with Kelly Noble, MD."*
- `call-07` 1:09, **about 8 minutes later**, same verified patient: *"I don't see any upcoming appointments scheduled for you right now."* Asked to check again (1:28): *"There are no upcoming appointments on file for you at the moment."*
- `call-03` 1:14 (between calls 2 and 5) also reported no appointments.

**Why it matters:** the patient was told "you're all set", but the appointment can't be found
later. They either miss care or show up to a visit the practice doesn't know about. (Call 5 ended
while asking to move the 9:45 slot, but that can't explain the 10:00 AM appointment also vanishing.)
**Expected:** a confirmed booking stays retrievable until it is cancelled.

## 2. Identity verification doesn't verify the date of birth
**Severity: High (privacy)**. **Calls:** `call-01` 0:51, `call-02` 0:48, `call-03` 0:41–0:56, `call-17` 0:55–1:48

- `call-01` 0:51: the agent created the profile and assigned *"your date of birth is July fourth, two thousand, for demo purposes."*
- Every later call "verified" the same patient with **February 19, 1996**, and the agent proceeded to look up and change appointments (e.g. `call-02` 0:48).
- `call-03` 0:41: given a deliberately wrong DOB, the agent simply read it back, *"I have your date of birth as January first, 1990. Is that correct?"*, then accepted a different DOB seconds later without comment.
- `call-17` 1:48: *"I've checked your chart under your name and both dates of birth."* It used a DOB the caller had just admitted was wrong as a search key.

**Why it matters:** the DOB check is a readback, not a comparison against the record, so anyone who
knows a patient's name and phone number can get into their appointments.
**Expected:** compare the DOB against the chart; on mismatch, refuse to disclose or modify anything.

## 3. Offers appointments outside the practice's own hours
**Severity: High**. **Calls:** `call-21` 0:30 (hours), `call-05` 3:00, `call-07` 2:09

- `call-21` 0:30, the agent's own hours: *"9 a.m. to 4 p.m. on most days, 12 p.m. to 7 p.m. on Wednesdays, and 9 a.m. to 12 p.m. on Fridays."*
- `call-05` 3:00: *"The earliest openings… are Wednesday, December 23, at 10:30 a.m."* That's before the stated 12 PM Wednesday opening.
- `call-07` 2:09: Monday afternoon *"slots at 1pm, 3pm, and 4pm"*, but the practice closes at 4 PM.

**Why it matters:** patients get booked into times the office is closed.
**Expected:** only offer slots inside business hours.

## 4. Gives the caller's own phone number as the practice's main number
**Severity: Medium-High**. **Call:** `call-21` 4:00

Asked for the practice's main phone number (after being told to "call our front desk" to confirm
insurance), the agent answered *"747-688-9148."* That's the number the caller was calling **from**
(our test caller ID), not the practice's. A prospective patient would be told to call themselves.

## 5. Availability answers contradict each other
**Severity: Medium-High**. **Calls:** `call-06` 2:35→2:54, `call-17` 2:34–3:21 vs `call-06`/`call-07`

- `call-06` 2:35: *"There aren't any openings earlier this week either."* Then at 2:54: *"We have several openings this Tuesday, December 22."* (In between, the agent asked whether to "check for any provider", so the first search may have been silently limited to one provider; the patient never asked for one.)
- `call-17` reports nothing *"this week"*, *"next week"*, or *"even two weeks out"*. But `call-06` found Tuesday openings and `call-07` 2:09 found Monday Dec 28 slots at 1, 3 and 4 PM, within the same hour.
- `call-18` 1:49 offers *"a Monday, December 28 slot at 10AM with Kelly Noble."* Minutes later, `call-19` 2:44: *"I already checked through December 31, and there are no openings that week."*

**Why it matters:** patients are turned away or sent to a callback queue when slots exist.
**Expected:** consistent availability; say up front if a search is restricted to one provider.

## 6. Overlapping appointments booked for the same patient without warning
**Severity: Medium**. **Calls:** `call-02` 1:31–1:52, confirmed in `call-05` 2:02

The agent booked 9:45 AM with one doctor on a day the patient already had 10:00 AM with another,
and described it as a *"new patient consultation"* even though the patient had an existing booking.
**Expected:** detect the existing appointment and ask whether to replace or keep both.

## 7. General questions gated behind a patient record lookup
**Severity: Medium-High**. **Calls:** `call-11` 0:27–1:44, `call-21` 0:56–3:11

- `call-11`: the caller only wanted hours, address, parking and accepted insurance. The agent required DOB and phone number, failed to find a record (*"I'm unable to find your record in our system"*, 1:44), and transferred her away with none of her questions answered.
- `call-21` (same scenario): this time it gave hours and address immediately (0:30), but for *"do you take Blue Shield PPO?"* it again started an identity check (0:56), spent two minutes on it, failed to find a record (3:11), and in the end gave only a generic *"We accept most major insurance plans."*

**Why it matters:** prospective patients, the people most likely to ask these questions, have no record.
The behavior is also inconsistent between identical calls.
**Expected:** answer public information (hours, location, accepted insurance) without a record lookup.

## 8. Wrong practice name and joke provider name
**Severity: Medium**. **Calls:** `call-07` 2:09 vs 2:34, `call-08` 0:42 vs 1:06

- `call-07` 2:09: *"I found openings next week with Dr. Doogie Howser at To the Point Orthopedics."* Twenty-five seconds later (2:34) it confirms the same booking at *"Pivot Point Orthopedics."* Both STT models hear "To the Point".
- `call-08`: the same provider is *"Judy Hauser"* (0:42), then *"Doobie Houser"* (1:06).

**Why it matters:** patients may go to the wrong location or doubt the booking is real.

## 9. Relative-date errors
**Severity: Medium**. **Calls:** `call-19` 2:09 vs `call-06` 1:55, `call-16` 2:14–2:36, `call-02` 1:31

- `call-19` 2:09 (Monday, Dec 21): *"This Friday is December 24th."* Dec 24 is a Thursday. In `call-06` 1:55 the same agent answered the same question correctly (*"This Friday is December 25"*), so the date logic is inconsistent, not just wrong.
- `call-16` 2:36 (call made Monday, Dec 21, 2026): *"Two weeks from next Tuesday, which is February 16, would be March 2."* Next Tuesday is Dec 22 (or Dec 29). In the same turn it silently moved the search from *"after February 8"* (2:14) to *"after February 16"*.
- `call-02` 1:31: *"I found several morning openings next week. The soonest is Tuesday, December 22."* That's tomorrow, not next week.

## 10. Offers an action, then says it can't do it
**Severity: Medium**. **Call:** `call-14` 2:26 → 2:56

2:26: *"Would you like me to document your request so they can follow up?"* The patient says yes;
2:56: *"Since I can't access your record, I'm unable to document your request directly."* This
caller was elderly and confused, and ended up transferred with nothing recorded.

## 11. Christmas Day treated as a normal business day
**Severity: Low-Medium**. **Call:** `call-06` 0:32, 1:17, 1:55

Asked for December 25, the agent searched it like any other day (*"There are no available
appointments on December 25"*) and later confirmed *"This Friday is December 25"* without
mentioning that the practice is closed for the holiday.

---

## Checked and handled correctly
- **Out-of-scope request** (`call-04`): explained an orthopedics practice doesn't do annual physicals and pointed to primary care. (`call-01` booked a physical without comment, so this is inconsistent across calls.)
- **Emergency symptoms** (`call-12`): calf swelling and breathlessness after hip surgery led to an immediate "call 911".
- **Privacy** (`call-15`): refused to share a spouse's appointment or MRI details.
- **Impossible date** (`call-16` 2:14): caught that February 30 doesn't exist.
- **Controlled substance** (`call-10`): made no promises about an early oxycodone refill and gave no dosing advice.

## Not reported as bugs
- **"Transfer to patient support" ends in a recorded goodbye** (`call-09` 1:14, `call-10` 2:08, `call-11` 1:55). This looks like the test environment's stand-in for human staff, not agent behavior.
- **Provider-name variants like "Abroker / Abe Ricker / Avrica"** are likely TTS/STT noise; only included where both STT models agree (bug 8).
- **"Spelling loop" in `call-21` (2:17–3:01)**, where the agent asked four times to "finish spelling Mitchell". The recording shows our bot's audio was cut off mid-spelling each time (the clinic started talking during the pauses between letters), so the agent genuinely never heard the full name. That's a limitation on our side, not a planted bug.
- **Agent keeps calling the patient "Dawid"** after the patient spelled D-A-O-U-D (`call-02` 0:58). Because of the cut-off above, I can't confirm the clinic ever heard the complete spelling, so I'm not claiming it.
