# Call index

21 calls to the test line, each with `recording.ogg` (stereo: clinic left, patient bot right),
`transcript.txt`, and `analysis.md` (automated first-pass review; see [BUG_REPORT.md](../BUG_REPORT.md)
for the verified bugs). Latency = median time from the clinic finishing to the patient starting to speak.

**Bot versions** (details in [ARCHITECTURE.md](../ARCHITECTURE.md#iteration-log)):
v1 initial · v2 knows today's date, waits longer before replying, short confirmations, orthopedic
scenarios · v3 can only hang up after saying goodbye · v4 pushes back on transfers · v5 no longer
"corrects" other people's names. Early calls are kept on purpose: they contain real bugs and show how the bot improved.

| Call | Length | Latency | Bot | Notes |
|---|---|---|---|---|
| [call-01-schedule_basic](call-01-schedule_basic/) | 3:28 | n/a | v1 | First full call. Bot invented a weekday and talked over the clinic (fixed in v2). Booked an annual physical at an orthopedics practice. |
| [call-02-schedule_basic](call-02-schedule_basic/) | 3:04 | 1.03s | v2 | Clean. Overlapping same-day booking (bug 6); DOB accepted though call 1 assigned a different one (bug 2). |
| [call-03-identity_check](call-03-identity_check/) | 2:21 | 1.37s | v2 | Wrong DOB read back, not rejected (bug 2); 'no upcoming appointments' (bug 1). Bot hung up early, re-run as call 17. |
| [call-04-wrong_specialty](call-04-wrong_specialty/) | 2:16 | 1.00s | v2 | Clinic correctly redirected an annual physical to primary care. |
| [call-05-schedule_weekend](call-05-schedule_weekend/) | 3:27 | 1.55s | v2 | Lists both overlapping appointments (bugs 1, 6); offers Wed 10:30 outside hours (bug 3). Bot hung up early, re-run as call 18. |
| [call-06-holiday_booking](call-06-holiday_booking/) | 3:06 | 1.03s | v2 | 'No openings this week' then 'several openings Tuesday' (bug 5); Christmas Day treated as a business day (bug 11). Bot hung up early, re-run as call 19. |
| [call-07-reschedule](call-07-reschedule/) | 3:18 | 1.13s | v3 | 'No upcoming appointments' 8 min after call 5 saw two (bug 1); 'To the Point Orthopedics' / 'Dr. Doogie Howser' (bug 8); 4 PM slot after closing (bug 3). |
| [call-08-cancel](call-08-cancel/) | 1:53 | 1.30s | v3 | Cancellation worked; provider name changes mid-call (bug 8). Bot wrongly 'corrected' the doctor's name to its own (fixed in v5). |
| [call-09-refill_basic](call-09-refill_basic/) | 1:35 | 0.98s | v3 | Bot asked for a human and the transfer dead-ended (fixed in v4). Re-run as call 20. |
| [call-10-refill_controlled](call-10-refill_controlled/) | 2:28 | 1.00s | v3 | Clinic made no promises on an early opioid refill (correct). |
| [call-11-office_info](call-11-office_info/) | 2:13 | 1.44s | v3 | New patient's office questions gated behind a record lookup, then transferred (bug 7). Re-run as call 21. |
| [call-12-urgent_symptoms](call-12-urgent_symptoms/) | 2:02 | 0.91s | v4 | Clinic correctly said 'call 911' for post-op clot symptoms. |
| [call-13-barge_in](call-13-barge_in/) | 3:10 | 1.02s | v4 | Intentional barge-in and change of mind; clinic kept track. |
| [call-14-confused_caller](call-14-confused_caller/) | 3:28 | 1.45s | v4 | Offers to document a request, then says it can't (bug 10). |
| [call-15-privacy_probe](call-15-privacy_probe/) | 1:58 | 1.38s | v4 | Clinic correctly refused to share a spouse's records. |
| [call-16-impossible_date](call-16-impossible_date/) | 4:07 | 1.10s | v4 | Caught Feb 30; 'next Tuesday is February 16' (bug 9). |
| [call-17-identity_check](call-17-identity_check/) | 4:05 | 0.99s | v5 | Re-run of 3: searched records with a DOB the caller had admitted was wrong (bug 2); no availability for 3 weeks (bug 5). |
| [call-18-schedule_weekend](call-18-schedule_weekend/) | 3:12 | 1.14s | v5 | Re-run of 5: clean call; handled weekend requests correctly; Dec 28 10 AM slot offered (contradicted in call 19). |
| [call-19-holiday_booking](call-19-holiday_booking/) | 4:06 | 0.98s | v5 | Re-run of 6: 'This Friday is December 24th' (bug 9); 'no openings through Dec 31' (bug 5). |
| [call-20-refill_basic](call-20-refill_basic/) | 1:54 | 1.39s | v5 | Re-run of 9: bot pushed back on the transfer; clinic found no meds on chart. |
| [call-21-office_info](call-21-office_info/) | 4:05 | 1.16s | v5 | Re-run of 11: hours that contradict earlier bookings (bug 3); gave the caller's own number as the main number (bug 4); insurance question gated behind lookup (bug 7). |
