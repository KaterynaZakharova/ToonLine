# ToonLine runtime notes

## Real-time path

A signed setup frame selects a prepared session by a random opaque ID and binds it to the provider call. A separate bearer key, returned to the browser only, grants report access through the X-Call-Key header. The app stores its digest. Browser refresh loses that access key.

Relay owns audio, endpointing and TTS using the configured service defaults. TAC builds the Connect XML and parses incoming messages. The session reader stays live while a cancellable task streams text. A new final prompt cancels unfinished generation. Partial prompts never start generation.

An interrupt invalidates the generation counter, cancels the writer, closes the old text cycle and keeps only a matching prefix from utteranceUntilInterrupt. An absent or mismatched prefix discards the reply. Completed text also stays provisional until the next caller turn. Without an interrupt event, the next final prompt implies that completed playback was heard. This assumption needs handset testing. A spoken goodbye sends an end frame and the signed Connect action returns a closing Say and Hangup. That short closing phrase may use a different stock voice.

## Dialogue and analytics

The system layers policy, puffin lore, mode, objective, visit, park guide, remembered interests, state and recent history. Stage changes guide the model. Questions take precedence over survey objectives and a refusal switches to chat. Only post_visit and free_chat are enabled.

The tools read context and preferences once. Only validated categories, summaries and interest codes reach SQLite. Gemini 3.5 Flash-Lite receives a stateless request per eligible turn. The [Interactions API](https://ai.google.dev/gemini-api/docs/interactions) uses store=false, the 2026-05-20 API revision and minimal thinking. The app streams text from model_output steps only, preserving the initial content and subsequent deltas. It omits thought steps and rebuilds history from heard text after an interruption.

During speech a local parser updates provisional reactions. At the end of a post-visit call, ToonLine sends at most twelve eligible caller turns with their ride context and turn numbers for one structured extraction. The app discards those texts after the request. A five-second timeout, malformed response or quota failure leaves the local results available. The report marks fallback and partial analysis. A 429 on dialogue stops further Gemini requests for this call. There is no paid failover. Inbound free chat skips extraction. Confidence and scores are estimates.

## Boundaries for this pilot

- Limit this professional demo to invited adults. The web checkbox and inbound keypad prompt collect self-attestation. Neither verifies identity or age. Keep the number private and never deploy this Gemini integration to an audience likely to include minors. Follow [Google’s terms](https://ai.google.dev/gemini-api/terms).
- Twilio and its speech providers process audio. The Gemini API receives the fictional dialogue and park context. Filtering is heuristic and can miss identifying information. Never share real details. Setting store=false disables interaction history retrieval. Free-tier data may still be reviewed by people and used for product improvement.
- SQLite contains synthetic profiles and visit history, provider IDs, delivery metadata, per-call reports and optional interest codes. A keyed number digest supports opt-in return calls. Caller ID may be spoofed or reassigned. Inbound calls never disclose the nickname, historical visit or feedback and cannot write new interests. The six allowed interests contain no free text. Up to three are recalled. Unchecking recall on a later outbound call bypasses recall for that call and does not erase prior data.
- The app retains up to twelve recent messages in memory for an active session. No app audio capture, full transcript table or raw telephone field is present. A production launch needs server-side verification of phone ownership, data deletion and retention controls, moderation, independent review and distributed limits. For a disposable demo, stop the service and remove its dedicated SQLite database and sidecars only when ready to discard all demo data. Provider records remain separate.
- The local rehearsal uses scripted replies and the deterministic parser. It can miss negation, indirect references and sarcasm. Its timings do not represent phone latency. It uses a new synthetic profile each run.
- A single worker owns active sessions. A restart marks unfinished database records failed. No automatic redial or recovery of interrupted speech is attempted. Outbound calls are capped at four minutes and the socket handler has a 245-second timeout.
