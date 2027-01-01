# Setup and deployment

## 1. Start in rehearsal mode

Run the [README commands](../README.md) first. No environment file is necessary. The app creates the SQLite tables at startup, seeds five attractions and Captain Pipflare on first launch, and creates Max's seeded visit when a call starts. The static frontend and API share the same port. Check [health](http://localhost:8000/health) for a successful response with live set to false.

## 2. Prepare the adult phone demo

1. Open [Google AI Studio](https://aistudio.google.com/apikey). Create a Gemini API key in an eligible project showing **Free Tier**. Complete project verification if requested. Keep billing disabled. The API key determines the project and billing tier, and the app cannot verify that tier for you.
2. Check [API availability](https://ai.google.dev/gemini-api/docs/available-regions), [pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite) and [project rate limits](https://aistudio.google.com/rate-limit). Use only invited adult professionals with fictional data. [Google’s terms](https://ai.google.dev/gemini-api/terms) prohibit apps aimed at or likely to be used by minors and require paid services for users in the EEA, Switzerland and UK. Do not run the free Gemini demo for people in those regions. Unpaid inputs and responses may be reviewed by people. Never include confidential or personal data.
3. Use an upgraded, funded Twilio account and a voice-capable number. The [hackathon rules](https://twilio.devpost.com/rules) say trial accounts lack Conversation Relay. In Twilio Console, go to Voice → Settings → General, review and accept the Predictive and Generative AI/ML Features Addendum, then save. See [Relay onboarding](https://www.twilio.com/docs/voice/conversationrelay/onboarding).

Use your own adult test number, fictional visit details and an isolated project with spend alerts. Limit geographic dialing permissions to the destinations needed. Keep the demo code private. For the first run set ALLOWED_NUMBERS to your own E.164 number. Add test destinations explicitly or clear it for code-authorized judges. A code and a checkbox do not establish phone ownership. Never expose unrestricted public dialing.

## 3. Expose HTTPS and WSS

Install [ngrok](https://ngrok.com/docs/start), configure your own token locally, and keep the tunnel running in a separate terminal.

~~~sh
ngrok config add-authtoken YOUR_NGROK_TOKEN
ngrok http 8000
~~~

Use the tunnel's exact public HTTPS origin. Do not add a path, query, port or trailing slash. The server derives the corresponding WSS URL. Use a tunnel that passes WebSocket upgrades and Twilio signatures unchanged. Avoid request inspection and disable body logging wherever possible.

## 4. Configure the server

Stop the rehearsal server. Copy .env.example to .env using `cp .env.example .env` or PowerShell `Copy-Item .env.example .env`. Generate two independent values locally.

~~~sh
python -c "import secrets; print(secrets.token_urlsafe(18)); print(secrets.token_urlsafe(32))"
~~~

Use the first as DEMO_CODE and the second as IDENTITY_KEY. Keep the latter stable between restarts. Never put either value into the repository. Fill in the remaining settings.

| Variable | Value |
|---|---|
| LIVE | true |
| PUBLIC_BASE_URL | HTTPS origin from the tunnel |
| TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN | Account SID and matching Auth Token for the account owning the number. The latter verifies webhook signatures. |
| ADMIN_PASSWORD | Unique password for the optional [park studio](../README.md#manage-your-park), minimum 12 characters. |
| TWILIO_PHONE_NUMBER | Your voice-enabled Twilio number, including plus and country code |
| GEMINI_API_KEY | Free-tier AI Studio key. Keep it on the server. |
| GEMINI_MODEL | gemini-3.5-flash-lite for dialogue and the single post-call extraction |
| DATABASE_URL | sqlite:///toonline.db for local use |
| ALLOWED_NUMBERS | Optional comma-separated destinations without formatting characters |

Restart the same Uvicorn command with a single worker. Verify /health now says live is true. This only checks process readiness, not remote credentials or billing.

When migrating a local installation, update the model settings from .env.example. To keep existing approved demo records, retain the previous DATABASE_URL and IDENTITY_KEY. The default for a fresh installation is toonline.db.

## 5. Route the number

Twilio Console → Phone Numbers → Manage → Active numbers → select the number → Voice configuration. Under **A call comes in**, choose **Webhook**, method **HTTP POST**, and enter the full URL formed by appending `/voice/inbound` to PUBLIC_BASE_URL. Save. The endpoint returns TwiML directly, so no separate TwiML App is needed. The app configures the other URLs automatically.

| Endpoint | Use |
|---|---|
| POST /voice/consent | Signed inbound keypad response. Press the announced character key to confirm age and consent. Key 1 selects Pipflare. Unassigned keys or silence end the call. |
| POST /voice/status | Outbound progress and unsuccessful calls |
| WSS /voice/relay | Live text and interruption events |
| POST /voice/done | Connect action, final line and hangup |

On every tunnel hostname change update both the number configuration and PUBLIC_BASE_URL, then restart. Twilio signs the exact public URLs. HTTP and WSS signatures are checked even behind the proxy. Never disable this check to debug a mismatch.

## 6. Verify

Call the number first, press 1 to opt in, and ask who Professor Nova is. Then use the browser for the outbound flow in [demo-flow.md](demo-flow.md). Keep the browser tab open. Make a second inbound call to test memory. A code, funded Twilio account, Gemini free-tier key, reachable tunnel and handset are required for this part.

| Symptom | Check |
|---|---|
| No live form | Check the working directory, LIVE and server restart. |
| 403 or socket closes immediately | Check the public hostname, exact signed path, signature header, matching account token and number. A normal browser cannot open a Twilio-signed socket. |
| No ring or 502 | Review Twilio Voice call logs, account balance, enabled regions, allowed destinations and number format. Do not blindly retry a timed-out dial. |
| Ring with no greeting | Check Relay entitlement, AI/ML addendum, WSS route and Twilio Debugger. |
| Greeting followed by radio fallback | Check Gemini key activation, model access and generation_error. A gemini_quota_exceeded event means the app will stop sending requests for this call and keep local feedback. Wait for quota to reset. |
| Empty feedback | Give the ride name and a clear opinion. Check extraction_fallback and post_call_completed. |
| Outbound form returns 429 | Allow 45 seconds between calls to one number. The app permits 25 attempts per hour per process. |

## 7. Deploy on Render

Use a single always-on [web service](https://render.com/docs/websocket) with a [persistent disk](https://render.com/docs/disks). A paid disk-backed instance is required for durable local data. Prepare the repository without .env, databases or logs. Select its project root, choose Python, and set PYTHON_VERSION to 3.12.16. Set the build and start commands as follows.

~~~sh
python -m pip install -r requirements.txt
~~~

~~~sh
python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1 --ws websockets-sansio --no-access-log
~~~

Mount the disk at /var/data and set DATABASE_URL to `sqlite:////var/data/toonline.db`. Start with LIVE=false, obtain the host URL and verify /health. Set PUBLIC_BASE_URL to the service's HTTPS origin. Store credentials as Render secrets, enable LIVE, redeploy, and update the number's inbound webhook. Re-run both phone tests. Keep a single instance and avoid deployments during calls. Local session state and in-memory rate counters do not survive a restart.
