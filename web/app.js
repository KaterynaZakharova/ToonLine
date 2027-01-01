const $ = (id) => document.getElementById(id);
let live = false,
  key = "",
  result,
  busy = false,
  timer;
function show(id) {
  for (const n of ["start", "during", "dashboard"]) $(n).hidden = n !== id;
  document.body.classList.toggle("active", id !== "start");
  $("error").textContent = "";
  window.scrollTo(0, 0);
}
function node(tag, text, cls) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
async function api(path, body) {
  const headers = key ? { "X-Call-Key": key } : {};
  const opts = { headers, signal: AbortSignal.timeout(18000) };
  if (body) {
    opts.method = "POST";
    opts.body = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, opts);
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || "Could not reach the park.");
  return data;
}
function error(e) {
  $("error").textContent = e.message;
}
function bubble(text, me = false) {
  const box = $("transcript");
  box.append(node("p", text, me ? "me" : ""));
  box.scrollTop = box.scrollHeight;
}
let selected;
async function init() {
  const park = await api("/api/park");
  const picker = document.querySelector("select[name=character]");
  picker.replaceChildren(
    ...park.characters.map((c) => new Option(c.name, c.id)),
  );
  $("parkName").textContent = park.name;
  document.querySelector(".rides").textContent =
    park.visit.join(" · ") || "Open visit · no preset rides";
  function select() {
    selected = park.characters.find((c) => c.id === picker.value);
    $("heroName").textContent = $("activeName").textContent = selected.name;
    const image = document.querySelector("aside img");
    image.src = selected.image;
    image.alt = selected.name;
  }
  picker.onchange = select;
  select();
  const first = park.visit[0] || park.rides[0];
  const choices = first
    ? [[first, first + " was great! But the line took forever."]]
    : [];
  if (park.visit[1])
    choices.push([
      park.visit[1],
      park.visit[1] +
        (park.visit[1] === "Dino River"
          ? " was amazing! I love dinosaurs."
          : " was amazing!"),
    ]);
  choices.push(
    ["Park news", "What is the latest news?"],
    ["Offers", "What offers are available?"],
  );
  for (const [title, text] of choices) {
    const b = node("button", title);
    b.onclick = () => speak(text);
    $("presets").append(b);
  }
  live = (await api("/health")).live;
  $("mode").textContent = live ? "Phone line" : "Rehearsal";
  $("mode").classList.toggle("live", live);
  $("intro").textContent = live
    ? "Your character is ready to hear about your park visit. Pick up the phone and jump into the story."
    : "Step into Max’s shoes after a day at the park. Tell your character what made you laugh, scream or wish the line moved faster.";
  $("liveFields").hidden = $("liveFields").disabled = !live;
  $("cta").textContent = live ? "Call me" : "Start rehearsal";
  $("note").textContent = live
    ? "One call, up to 4 minutes. This app saves structured feedback, not audio."
    : "Text demo with scripted replies. No phone call or AI service.";
  $("launch").disabled = false;
}
const labels = {
  calling: "Calling…",
  ringing: "Ringing…",
  connected: "Connected",
  analyzing: "Preparing feedback…",
  completed: "Call completed",
  busy: "Line busy",
  failed: "Call failed",
  "no-answer": "No answer",
  canceled: "Call cancelled",
};
async function poll() {
  try {
    const data = await api("/calls/report");
    $("error").textContent = "";
    $("status").textContent = labels[data.status];
    if (data.report) {
      result = data.report;
      $("chat").hidden = true;
      $("hint").textContent =
        "The visit report is ready. See what your character learned.";
      $("open").hidden = false;
      return;
    }
    if (["busy", "failed", "no-answer", "canceled"].includes(data.status)) {
      $("hint").textContent =
        "The conversation didn’t connect. Check the number and try again later.";
      document.querySelector("#during .reset").hidden = false;
      return;
    }
    if (data.status === "connected")
      $("hint").textContent =
        "Try interrupting your character to ask about park news. Hang up when you’re ready to see feedback.";
  } catch (e) {
    error(e);
    document.querySelector("#during .reset").hidden = false;
  }
  timer = setTimeout(poll, 1200);
}
$("dial").onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  $("launch").disabled = true;
  try {
    const data = live
      ? await api("/calls/outbound", {
          number: f.get("number"),
          code: f.get("code"),
          character: f.get("character"),
          visit: f.get("visit"),
          consent: f.has("consent"),
          recall: f.has("recall"),
        })
      : await api("/practice", { character: f.get("character") });
    key = data.id;
    e.target.reset();
    e.target.elements.character.value = selected.id;
    show("during");
    $("chat").hidden = live;
    $("status").textContent = live ? "Calling…" : "On the line";
    $("hint").textContent = live
      ? "Pick up your phone to talk to " + selected.name + "."
      : "Choose a reply or type your own. End the rehearsal to see the visit report.";
    if (live) poll();
    else bubble(data.reply);
  } catch (e) {
    error(e);
  } finally {
    $("launch").disabled = false;
  }
};
async function speak(text) {
  if (!text.trim() || busy) return;
  busy = true;
  bubble(text, true);
  $("text").value = "";
  try {
    const data = await api("/practice/turn", { text });
    bubble(data.reply);
    if (data.ended) await poll();
  } catch (e) {
    error(e);
    document.querySelector("#during .reset").hidden = false;
  } finally {
    busy = false;
  }
}
$("reply").onsubmit = (e) => {
  e.preventDefault();
  speak($("text").value);
};
$("end").onclick = () => speak("Goodbye!");
$("open").onclick = () => {
  show("dashboard");
  $("reportLabel").textContent = live ? "Visit report" : "Rehearsal report";
  $("summary").textContent = result.summary;
  const cards = new Map();
  for (const r of result.feedback) {
    if (!cards.has(r.name)) {
      const card = node("article", "");
      card.append(node("h2", r.name));
      cards.set(r.name, card);
      $("cards").append(card);
    }
    const row = node("div", "", "row");
    const issue =
      { long_wait: " · Long wait", too_intense: " · Too intense" }[r.issue] ||
      "";
    row.append(
      node(
        "span",
        (r.category === "ride" ? "Ride experience" : "Queue") + issue,
      ),
      node("span", r.sentiment, r.sentiment),
    );
    cards.get(r.name).append(row);
  }
  for (const [k, v] of [
    ["Saved interests", result.saved.join(", ") || "None"],
    ["Next ride", result.recommended || "No suggestion"],
    ["Issues to review", result.issues.length],
  ]) {
    $("details").append(node("dt", k), node("dd", v));
  }
  $("stats").textContent =
    (live
      ? result.turns + " turns · " + result.interruptions + " interruptions"
      : "Scripted rehearsal · " + result.turns + " turns") +
    (result.incomplete
      ? " · Partial analysis"
      : result.fallback
        ? " · Basic extraction used"
        : "");
};
document.querySelectorAll(".reset").forEach(
  (b) =>
    (b.onclick = () => {
      clearTimeout(timer);
      location.reload();
    }),
);
init().catch(error);
