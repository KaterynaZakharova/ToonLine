# ToonLine handset test and two-minute demonstration

Keep the phone number and judge code out of the public video. Use an invited adult volunteer with consent. Keep the handset audible, hide credentials and phone numbers in the video, and use the live deployment. A scripted rehearsal cannot establish phone performance.

| Time | Action | What to check |
|---|---|---|
| 0:00–0:15 | Introduce the idea. “What if a character from the park called you after the visit?” Show the fictional visit and press Call me. | The phone rings. The page progresses from calling to connected after Relay setup. |
| 0:15–0:35 | Answer as Max. Say “The drop was scary.” Then “Scary-good, but the line took forever.” | The captain responds to both emotions without asking for a numeric rating. |
| 0:35–0:55 | During the next sentence, say “Wait, who is Professor Nova?” | Playback stops. The answer addresses the interruption and skips the discarded continuation. |
| 0:55–1:15 | Say “Dino River was amazing. I love dinosaurs.” Ask for a new ride. | The answer fits the park lore. |
| 1:15–1:35 | Hang up. Select View visitor feedback. | Meteor Mountain has a positive ride and negative queue with a long wait. Dino River has a positive reaction. Check the saved interest if opted in. |
| 1:35–2:00 | Call back from the same number and press 1 for adult consent. | The greeting can mention dinosaurs. A different caller gets generic free chat. |

For timing, compare the final utterance to first audible speech on the handset. Separately inspect the tts_first_text latency_ms log. This measures only final STT message receipt through first text sent to Relay. Check that interruption, call_ended and post_call_completed appear. Verify no raw transcript or phone number in app logs. Repeat with a busy or unanswered line and check the failure state.

## Submission checklist

Use the [official rules](https://twilio.devpost.com/rules) as the authority. Submit under Track 2 by January 25, 2027 at 5 pm Pacific. Provide the working phone number, testing URL and private judge code, project description, a public source repository with a visible open-source license, and a public YouTube video under three minutes showing actual device use. Make the judges' access free and keep the demo available through February 16, 2027. Review the included license before publishing. Never publish secrets, real caller data or the SQLite file.

## Local validation record

The desktop phone form was exercised in Chromium against Uvicorn with a simulated Calls transport and a signed local socket. The test followed Calling, Connected, then the report with two attractions and an opted-in interest. The text rehearsal was also exercised at 1340 and 390 pixels wide. Only the local application ran during these checks. Repeat the live test above using your account before recording.
