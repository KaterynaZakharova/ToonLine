# ToonLine · Character Calls

**ToonLine turns a visit to Starfall Kingdom into a call with a puffin pilot.** Tell Captain Pipflare the coaster was brilliant but the line took forever. He can commiserate, get interrupted mid-story, and pick up the new question. The park sees two distinct reactions in the visit report. On a return call, he can remember an interest in dinosaurs.

Built for [Twilio Voice AI Hackathon, Track 2](https://twilio.devpost.com/). This is a supervised adult demo with fictional visit data. The app has real provider adapters and a separate scripted rehearsal. A real handset call still needs verification with configured accounts.

## Gemini free tier

Create a key for an eligible **Free Tier** project in [Google AI Studio](https://aistudio.google.com/apikey), leave billing disabled, and put it in GEMINI_API_KEY in the server’s .env file. The default GEMINI_MODEL is `gemini-3.5-flash-lite`. Check [active limits](https://aistudio.google.com/rate-limit) before the demo. A paid project's key can incur charges for the same model. Twilio Voice, Relay and hosting have separate costs.

Keep this professional hackathon demo private to invited adults using fictional details. [Google’s terms](https://ai.google.dev/gemini-api/terms) prohibit use in applications directed at or likely to be accessed by people under 18. Unpaid service data may be used for product improvement and human review. Never submit personal, sensitive or confidential information. See [regional limits and setup](docs/setup.md).

## Try it locally

Use Python 3.12. From the extracted project directory, run the following commands.

~~~sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:create_app --factory --ws websockets-sansio --no-access-log --port 8000
~~~

On Windows PowerShell, use `.\.venv\Scripts\Activate.ps1` in place of the second command, or run the remaining commands using `.\.venv\Scripts\python.exe` directly.

Open [localhost:8000](http://localhost:8000). Select **Start rehearsal**, then **Meteor Mountain**, ask “Who is Professor Nova?”, then select **Dino River**, **End rehearsal** and **View visitor feedback**. The scripted text rehearsal runs without phone numbers, API keys or paid calls. It shares the call controller, feedback tools, storage and report UI. It cannot demonstrate voice timing or barge-in.

**For real calls, follow [setup and deployment](docs/setup.md).** See the [handset test and demo script](docs/demo-flow.md) and [API review and implementation plan](IMPLEMENTATION_PLAN.md).

## Manage your park

1. For an existing installation, keep your server’s `.env` and SQLite database. Run `python -m pip install -r requirements.txt` in the project environment to include Pillow. The server adds tables to the existing database automatically.
2. Set `ADMIN_PASSWORD` in `.env` to a unique secret of at least 12 characters, different from `DEMO_CODE`. Sign-in stays disabled until configured. Restart the single server worker.
3. Open [Park studio](http://localhost:8000/admin) and sign in as `admin`. With `LIVE=true`, use the HTTPS address of your Cloudflare tunnel followed by `/admin`. The session expires after eight hours, another login or a server restart.
4. In **Characters**, upload a still PNG, JPEG or WebP (up to 5 MB and 16 megapixels), enter a name and select a voice. Add a short personality if desired. Key 1 belongs to Captain Pipflare. Keys 2–9 are assigned automatically. Visitors select a character before requesting a call. Incoming callers press the announced key to confirm adult consent and select a character.
5. In **Park information**, enter the park name and up to 30 attractions. Check **Visited** for the attractions in Max’s sample visit. Each ride has an internal ID so feedback stays associated with it. Type or import UTF-8 text files for offers, rewards, news and other information. Save, then refresh the visitor page to see the changes.

### ElevenLabs voices

Keep the first entry in `app/voices.json`. Fill the blank values with 20-character ElevenLabs voice IDs, rename the labels as desired and restart. Empty entries stay disabled. ToonLine appends `-v4-0.35_0.8` to each chosen ID for Twilio. Reassign existing characters through the editor if changing IDs in the file. Text rehearsal does not synthesize audio.

### What the character knows

The server takes a snapshot when a call starts. Gemini receives the park guide as reference material on each turn. Keep updates concise, include offer dates and eligibility, and remove expired items manually. Each section allows 1,500 characters. The combined limit for updates, ride names and descriptions is 10,000 characters. Only enter fictional, visitor-safe information. Characters can describe rewards but cannot grant them. Rehearsal uses scripted replies and can show saved notes when asked about a category.

## How the call works

~~~mermaid
flowchart TD
  A[Judge page] -->|Consent and phone| B[FastAPI]
  B -->|Calls API with inline TwiML| C[Twilio Programmable Voice]
  P[Phone] <--> C
  C -->|Incoming webhook| B
  B -->|Agent Connect TwiML| C
  C <--> R[Conversation Relay]
  R <-->|Signed WSS and TAC event models| S[Call session]
  S <-->|Text deltas| M[Gemini 3.5 Flash-Lite]
  S -->|In parallel| F[Structured extraction and tools]
  F --> D[(SQLite)]
  D --> V[Private visit report]
~~~

- **Programmable Voice** owns dialing, inbound number routing, call progress and hangup. The app never requests call recording.
- **Agent Connect** supplies the Python Conversation Relay TwiML builder and typed setup, prompt and interrupt messages. The app drives the WebSocket directly. There is no second hosted agent or TAC server to provision.
- **Conversation Relay** handles speech recognition, speech synthesis, greeting and audio interruption. The controller forwards deltas immediately and keeps output provisional until a final caller turn or interrupt.
- **Gemini 3.5 Flash-Lite** streams character dialogue through the Interactions API. The same model handles one structured feedback request after the call. A local parser provides immediate context and fallback. Visitor IDs, actual numbers, credentials and call identifiers stay out of model inputs.
- **SQLite** keeps synthetic visits, call records, structured feedback and opt-in interests. The report uses a separate random access key kept in the page's memory. Keep the page open until the demo finishes.

## Judge flow

1. Enter your own number and private demo code. Opt into the AI call and optionally interest recall. Choose **Call me**.
2. Answer as Max. Say “Scary-good, but the line took forever.”
3. Interrupt with “Wait, who is Professor Nova?” Listen for a direct answer.
4. Say “Dino River was amazing. I love dinosaurs.” Hang up and open the report.
5. Call the park number from the same line and press 1 to confirm adult consent and try opt-in recall. An unknown caller gets free chat.

## Engineering checks

~~~sh
python -m pytest -q
python -m ruff check app tests
~~~

Tests include a real local HTTP/WebSocket loop with fake telephony, signed callback fixtures, streaming Gemini events, late interruption, privacy checks, persisted preferences and dashboard data. No paid provider operations run in tests. [Architecture notes](docs/architecture.md) explain limits and failure cases.

The repository includes an MIT license for review before publication. The mascot artwork was generated for this project. Use only original or authorized assets in the submission.
