"use strict";
const $ = (id) => document.getElementById(id);
const el = (tag, text = "", cls = "") => {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = cls;
  return item;
};
let state,
  current,
  previewURL,
  timer,
  dirty = false;
const sections = {
  offers: "Offers",
  rewards: "Rewards",
  news: "News",
  notes: "Other park information",
};
const hints = {
  offers: "Example: Two-for-one evening admission on Fridays through May 31.",
  rewards: "Explain how to earn and redeem park rewards.",
  news: "Share event dates, seasonal changes or closures.",
  notes:
    "Include opening hours, meeting points and useful visitor information.",
};
function notify(text) {
  clearTimeout(timer);
  $("message").textContent = text;
  $("message").hidden = false;
  timer = setTimeout(() => ($("message").hidden = true), 4500);
}
function gate() {
  $("editor").close();
  $("studio").hidden = $("logout").hidden = true;
  $("gate").hidden = false;
  $("login").reset();
  state = null;
  dirty = false;
}
async function api(path, method = "GET", body) {
  const headers = { "X-ToonLine": "admin" };
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const response = await fetch("/api/admin/" + path, {
    method,
    headers,
    body,
    cache: "no-store",
  });
  const data = await response.json();
  if (response.status === 401 && path !== "login") gate();
  if (!response.ok)
    throw Error(data.detail || "Request failed. Please try again.");
  return data;
}
function tab(isGuide) {
  $("castPanel").hidden = isGuide;
  $("guide").hidden = !isGuide;
  $("guideTab").setAttribute("aria-pressed", String(isGuide));
  $("castTab").setAttribute("aria-pressed", String(!isGuide));
}
$("castTab").onclick = () => tab(false);
$("guideTab").onclick = () => tab(true);
$("login").onsubmit = async (e) => {
  e.preventDefault();
  $("gateError").textContent = "";
  try {
    await api("login", "POST", Object.fromEntries(new FormData(e.target)));
    e.target.reset();
    await load();
  } catch (err) {
    $("gateError").textContent = err.message;
  }
};
$("logout").onclick = async () => {
  if (dirty && !confirm("Discard unpublished park changes?")) return;
  try {
    await api("logout", "POST");
    gate();
  } catch (e) {
    notify(e.message);
  }
};
async function load() {
  state = await api("settings");
  $("gate").hidden = true;
  $("studio").hidden = $("logout").hidden = false;
  tab(false);
  renderCast();
  fillGuide();
}
function renderCast() {
  const roster = $("roster");
  roster.replaceChildren();
  $("count").textContent = state.characters.length;
  for (const c of state.characters) {
    const card = el("div", "", "card"),
      img = el("img"),
      body = el("div");
    img.src = c.image;
    img.alt = c.name;
    const voice = state.voices.find((v) => v.id === c.voice)?.name || c.voice;
    const edit = el("button", "Edit character", "outline");
    edit.onclick = () => editMember(c);
    body.append(
      el("span", "Key " + c.digit + (c.digit === 1 ? " · Default" : ""), "tag"),
      el("h3", c.name),
      el("p", voice + " · v4"),
      edit,
    );
    card.append(img, body);
    roster.append(card);
  }
  const full = state.characters.length >= 9;
  $("add").disabled = full;
  if (!full) {
    const slot = el("button", "", "addCard");
    slot.append(
      el("b", "+"),
      el("span", "Add a character"),
      el("small", "Upload a portrait and select a voice"),
    );
    slot.onclick = () => editMember();
    roster.append(slot);
  }
}
$("add").onclick = () => editMember();
const member = $("member"),
  voice = member.elements.voice;
function voiceDetail() {
  $("voiceDetail").textContent = voice.value
    ? voice.value + " · v4 · Stability 0.35 · Similarity 0.8"
    : "Choose a configured ElevenLabs voice.";
}
voice.onchange = voiceDetail;
function editMember(c) {
  current = c;
  member.reset();
  $("editorError").textContent = "";
  $("heading").textContent = c ? "Edit character" : "Add character";
  $("publish").textContent = c ? "Save character" : "Add character";
  $("remove").hidden = !c || c.digit === 1;
  $("image").required = !c;
  $("preview").hidden = !c;
  if (c) $("preview").src = c.image;
  member.elements.name.value = c?.name || "";
  member.elements.persona.value = c?.persona || "";
  voice.replaceChildren(new Option("Choose a voice", ""));
  for (const v of state.voices) {
    const opt = new Option(v.name + (v.enabled ? "" : " · ID needed"), v.id);
    opt.disabled = !v.enabled;
    voice.add(opt);
  }
  if (c) voice.value = c.voice;
  voiceDetail();
  $("editor").showModal();
}
$("editor").querySelector(".close").onclick = () => $("editor").close();
$("editor").onclose = () => {
  if (previewURL) URL.revokeObjectURL(previewURL);
  member.reset();
};
$("image").onchange = () => {
  const file = $("image").files[0];
  if (previewURL) URL.revokeObjectURL(previewURL);
  if (!file) {
    $("preview").hidden = !current;
    if (current) $("preview").src = current.image;
    return;
  }
  if (file.size > 5242880) {
    $("image").value = "";
    $("editorError").textContent = "The file exceeds 5 MB.";
    $("image").onchange();
    return;
  }
  $("editorError").textContent = "";
  previewURL = URL.createObjectURL(file);
  $("preview").src = previewURL;
  $("preview").hidden = false;
};
async function commit(remove) {
  $("publish").disabled = $("remove").disabled = true;
  try {
    if (remove) await api("characters/" + current.id, "DELETE");
    else {
      const data = new FormData(member);
      if (current) data.set("id", current.id);
      await api("characters", "POST", data);
    }
    state = await api("settings");
    renderCast();
    $("editor").close();
    notify(
      remove
        ? "Character removed."
        : "Character published to the visitor page and phone line.",
    );
  } catch (e) {
    $("editorError").textContent = e.message;
  } finally {
    $("publish").disabled = $("remove").disabled = false;
  }
}
member.onsubmit = (e) => {
  e.preventDefault();
  commit(false);
};
$("remove").onclick = () => {
  if (
    confirm("Delete " + current.name + " from the visitor page and phone line?")
  )
    commit(true);
};
function field(label, tag, value, limit) {
  const root = el("label", label),
    input = el(tag);
  input.value = value || "";
  if (limit) input.maxLength = limit;
  root.append(input);
  return [root, input];
}
function addRow(r = {}) {
  const row = el("div", "", "ride");
  row.dataset.id = r.id || "";
  const [name, n] = field("Name", "input", r.name, 60),
    [desc, d] = field("Description", "textarea", r.description, 500),
    [level, l] = field("Intensity", "select"),
    [visit, v] = field("Visited", "input");
  n.required = true;
  n.placeholder = "Attraction name";
  d.placeholder = "What should characters know?";
  ["Gentle", "Medium", "High"].forEach((s, i) => l.add(new Option(s, i + 1)));
  l.value = r.intensity || 2;
  v.type = "checkbox";
  v.checked = !!r.visited;
  visit.className = "check";
  const remove = el("button", "Remove", "danger");
  remove.type = "button";
  remove.onclick = () => {
    row.remove();
    changed();
  };
  row.append(name, desc, level, visit, remove);
  $("rides").append(row);
  return n;
}
function readGuide() {
  const rides = Array.from($("rides").children, (row) => {
    const [n, d, l, v] = row.querySelectorAll("input,textarea,select");
    return {
      id: row.dataset.id,
      name: n.value,
      description: d.value,
      intensity: Number(l.value),
      visited: v.checked,
    };
  });
  const g = { name: $("guide").elements.park.value, rides };
  for (const k in sections) g[k] = $(k).value;
  return g;
}
function changed() {
  const g = readGuide();
  dirty = true;
  const len =
    g.rides.reduce((a, r) => a + r.name.length + r.description.length, 0) +
    Object.keys(sections).reduce((a, k) => a + g[k].length, 0);
  $("length").textContent = len.toLocaleString() + " / 10,000 characters";
  $("empty").hidden = g.rides.length > 0;
  $("addRide").disabled = g.rides.length >= 30;
}
function fillGuide() {
  const g = state.guide;
  $("parkTitle").textContent = g.name;
  $("guide").elements.park.value = g.name;
  $("rides").replaceChildren();
  g.rides.forEach(addRow);
  $("noteFields").replaceChildren();
  for (const [k, title] of Object.entries(sections)) {
    const card = el("div"),
      bar = el("div", "", "bar"),
      label = el("label", title),
      btn = el("button", "Import .txt"),
      file = el("input"),
      area = el("textarea");
    area.id = k;
    area.maxLength = 1500;
    area.value = g[k];
    area.placeholder = hints[k];
    label.htmlFor = k;
    btn.type = "button";
    file.type = "file";
    file.accept = ".txt,text/plain";
    file.hidden = true;
    btn.onclick = () => file.click();
    file.onchange = async () => {
      const f = file.files[0];
      file.value = "";
      if (!f) return;
      try {
        if (f.size > 6000 || !f.name.toLowerCase().endsWith(".txt"))
          throw Error("Choose a short .txt file.");
        const value = new TextDecoder("utf-8", { fatal: true }).decode(
          await f.arrayBuffer(),
        );
        if (value.length > 1500)
          throw Error("Use up to 1,500 characters per section.");
        if (!area.value || confirm("Replace the text in " + title + "?")) {
          area.value = value;
          changed();
          area.focus();
        }
      } catch (e) {
        notify(e.message);
      }
    };
    bar.append(label, btn, file);
    card.append(bar, area);
    $("noteFields").append(card);
  }
  changed();
  dirty = false;
}
$("guide").oninput = changed;
$("addRide").onclick = () => {
  addRow().focus();
  changed();
};
$("guide").onsubmit = async (e) => {
  e.preventDefault();
  try {
    state.guide = await api("guide", "PUT", readGuide());
    fillGuide();
    notify("Park information saved for new calls.");
  } catch (err) {
    notify(err.message);
  }
};
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});
load().catch((e) => {
  gate();
  if (e.message !== "Please sign in.") $("gateError").textContent = e.message;
});
