// The script of a project's page: screens by address, answers gathered and checked, then given one by one
// to the listener (desk_listen.py). What may be asked and answered is settled in desk.py, not here.
"use strict";

// Every button, label and state: its sign, its word and the full sentence. From desk_words.py, with the page.
const fromPage = (name) => (typeof document === "undefined" ? {} : JSON.parse(document.getElementById(name).textContent));
const WORDS = fromPage("words");
const VOICE = fromPage("voice"); // Crowley's lines by occasion, from desk_voice.py; empty where he is turned off

// The rule of desk_ground.py, for every picture that it could not look into: from which brightness a point
// is light, and from which share of such points the whole picture is. A clear point shows the dark page.
const LIGHT = 200;
const MOST_LIGHT = 0.25;
const PAGE = 16;

function groundOf(points) {
  let light = 0;
  for (let i = 0; i < points.length; i += 4) {
    const solid = points[i + 3] / 255;
    const bright = 0.299 * points[i] + 0.587 * points[i + 1] + 0.114 * points[i + 2];
    if (bright * solid + PAGE * (1 - solid) >= LIGHT) light += 1;
  }
  return light / (points.length / 4) < MOST_LIGHT ? "dark" : "light";
}

function measure(img) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const brush = canvas.getContext("2d", { willReadFrequently: true });
  try {
    brush.drawImage(img, 0, 0, 128, 128);
    img.dataset.ground = groundOf(brush.getImageData(0, 0, 128, 128).data);
  } catch {
    img.dataset.ground = "light"; // it cannot be told, so it is not shown as it is
  }
}

// How far the answers are, in one line.
function headline(all) {
  const count = (state) => all.filter((entry) => entry.state === state).length;
  const under = ["question", "sent", "read", "doing", "done"]
    .filter(count)
    .map((state) => `${plain(`state-${state}`)} ${count(state)}`)
    .join(" \u00b7 ");
  return { under, questions: count("question") };
}

// A label as text, for a line that is written whole.
function plain(name) {
  const [sign, word] = WORDS[name] ?? ["", name];
  return `${sign} ${word}`.trim();
}

// One of his lines, never the one before. `chance` is between 0 and 1.
function lineOf(lines, before, chance) {
  const fresh = (lines ?? []).filter((line) => line !== before);
  return fresh[Math.floor(chance * fresh.length)] ?? "";
}

// The subjects that still have something to decide, in the order shown. `questions` is [{id, set, title}].
function onward(questions, isDone) {
  const out = [];
  for (const { id, set, title } of questions) {
    if (isDone(id)) continue;
    let found = out.find((one) => one.set === set);
    if (!found) out.push((found = { set, title, ids: [] }));
    found.ids.push(id);
  }
  return out;
}

// One line of the message to copy, as `decisions.py reply` reads it back.
function messageLine(id, answer) {
  const quoted = JSON.stringify(answer.words ?? "").replace(/\u2028/g, "\\u2028").replace(/\u2029/g, "\\u2029");
  return `${id}: ${answer.said}${answer.words ? `: ${quoted}` : ""}`;
}

if (typeof module !== "undefined") module.exports = { groundOf, headline, onward, messageLine, lineOf };
if (typeof document !== "undefined") start();

function element(tag, className, text) {
  const made = document.createElement(tag);
  if (className) made.className = className;
  if (text) made.textContent = text;
  return made;
}

function button(className, text) {
  const made = element("button", className, text);
  made.type = "button";
  return made;
}

// The sign, the word and what comes after it, with the sentence as tooltip.
function worded(node, name, after = "") {
  const [sign, word, full] = WORDS[name];
  const text = after ? `${word} ${after}` : word;
  if (node.dataset.worded === name + text) return node;
  node.dataset.worded = name + text;
  const mark = element("span", "sign", sign);
  mark.setAttribute("aria-hidden", "true");
  node.replaceChildren(mark, document.createTextNode(` ${text}`));
  node.title = full;
  return node;
}

const wordedButton = (className, name, after) => worded(button(className), name, after);
const wordedLabel = (name, after) => worded(element("span", "label"), name, after);

// Only what differs is written, so a reader's selection and the screen reader are left alone.
function write(node, text) {
  if (node.textContent !== text) node.textContent = text;
  node.hidden = !text;
}

async function start() {
  // Before anything is drawn: a picture stays hidden until its ground is known.
  document.addEventListener("load", (event) => event.target instanceof HTMLImageElement && measure(event.target), true);
  for (const img of document.images) if (img.complete && img.naturalWidth) measure(img);
  const read = async (what) => {
    try {
      const got = await fetch(what);
      return got.ok ? await got.json() : {};
    } catch {
      return {};
    }
  };
  const [kept, drafts] = await Promise.all([read("kept"), read("drafts")]);
  run(kept, drafts);
}

function run(heard, drafts) {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const KEY = `desk:${location.pathname}`;
  const AWAY_LONG = 60_000; // without the listener, after which copying is offered
  const LONG = 12 * 3600_000; // since the last press here, after which one has been away
  const AWAY = 300; // seconds: between two rounds a session is gone for a moment, which says nothing
  const screens = $$("section.question");
  const ids = screens.map((s) => s.dataset.id);
  const screenOf = (id) => screens.find((s) => s.dataset.id === id);
  const fieldOf = (id) => $(".own textarea", screenOf(id));
  const shortOf = (id) => $("h1", screenOf(id)).textContent.trim().replace(/^\S+\s+/, "");
  const questions = screens.map((s) => ({
    id: s.dataset.id,
    set: s.dataset.set,
    title: $(".where .place", s).textContent.replace(/, \d+ of \d+$/, ""),
  }));

  // The browser may refuse to keep anything (private window): the listener keeps it too.
  function local() {
    try {
      return JSON.parse(localStorage.getItem(KEY)) || {};
    } catch {
      return {};
    }
  }
  // What was clicked while the listener was gone is only here, so the newer of the two counts.
  const mine = local();
  const kept = (mine.at ?? 0) > (heard.at ?? 0) ? mine : heard;
  const state = { answers: kept.answers ?? {}, at: kept.at ?? 0 };
  const history = [];
  let status = null;
  let online = true;
  let lostAt = 0;
  let sending = false; // Done was pressed, and not everything has arrived yet
  let unkept = false;

  async function post(what, body) {
    const got = await fetch(what, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      keepalive: true,
    });
    return { status: got.status, said: got.status === 204 ? {} : await got.json().catch(() => ({})) };
  }

  function save() {
    state.at = Date.now();
    try {
      localStorage.setItem(KEY, JSON.stringify(state));
    } catch {
      // the listener has it
    }
    keep();
  }
  async function keep() {
    try {
      await post("kept", state);
      unkept = false;
    } catch {
      unkept = true;
      offline();
    }
  }
  function offline() {
    if (online) lostAt = Date.now();
    online = false;
    drawAfter();
  }

  // An answer to a question that has since been reworded is asked again; its words stay in the field.
  const changed = [];
  for (const [id, answer] of Object.entries(state.answers)) {
    if (screenOf(id)?.dataset.to === answer.to) continue;
    delete state.answers[id];
    if (!screenOf(id)) continue;
    changed.push(id);
    if (answer.words) fieldOf(id).value = answer.words;
  }
  for (const [id, draft] of Object.entries(drafts)) {
    const box = document.getElementById(`w${id}`);
    if (box && !box.value) box.value = draft.words ?? "";
  }

  // `given` waits to be read by a session; once it has, the question leaves `status.questions`.
  const given = (id) => status?.given[id];
  const gone = (id) => Boolean(status) && !(id in status.questions);
  const later = (id) => Boolean(status?.later.includes(id)) || state.answers[id]?.kind === "later";
  const isDone = (id) => Boolean(state.answers[id] || given(id) || gone(id) || later(id));
  const pending = () => ids.filter((id) => state.answers[id]);
  const current = () => $$("main > section").find((s) => !s.hidden);
  // As the button says it; "said" itself is for the agents.
  const saidOf = (a) => (a.kind === "later" ? WORDS.later[1] : a.said);
  const sayOf = (a) => (a.words ? `${saidOf(a)}: "${a.words}"` : saidOf(a));
  const say = (text) => ($("#bar .said").textContent = text);

  // ---- Crowley himself ---------------------------------------------------------------------------

  // Quiet where something is hard: work that stands still, a session that asks back, no listener.
  const quiet = () =>
    !online || Boolean(headline(status?.after ?? []).questions) || $$("#home .heap li").some((li) => !li.hidden && $(".holds", li));

  function speak(occasion) {
    const line = quiet() ? "" : lineOf(VOICE[occasion], localStorage.getItem("crowley") ?? "", Math.random());
    if (line) localStorage.setItem("crowley", line);
    return line;
  }
  // Without a place to remember his last line he says nothing.
  function voice(node, occasion) {
    try {
      write(node, occasion ? speak(occasion) : "");
    } catch {
      write(node, "");
    }
  }
  let greeted = "";
  function greet(waiting) {
    if (!status) return; // not before it is known what waits
    const occasion = waiting ? (greeted ? "greeting" : Date.now() - (kept.at ?? Date.now()) > LONG ? "back" : "greeting") : "empty";
    const now = quiet() ? "quiet" : waiting ? "waits" : "empty";
    if (greeted === now) return;
    greeted = now;
    voice($("#greets"), now === "quiet" ? "" : occasion);
  }

  function set(changes) {
    voice($("#aside"), "");
    history.push(changes.map(([id]) => [id, state.answers[id] ?? null]));
    for (const [id, answer] of changes) {
      if (answer) state.answers[id] = { ...answer, to: screenOf(id).dataset.to };
      else delete state.answers[id];
    }
    save();
    draw();
  }

  function undo() {
    const last = history.pop();
    if (!last) return;
    for (const [id, previous] of last) {
      if (previous) state.answers[id] = previous;
      else delete state.answers[id];
    }
    save();
    draw();
    say(`Undone: ${last.map(([id]) => id).join(", ")}`);
    if (last.length === 1) location.hash = `q${last[0][0]}`;
  }

  // ---- giving them -----------------------------------------------------------------------------

  async function done() {
    if (!pending().length) return;
    sending = true;
    location.hash = "now";
    await flush();
  }

  // One after the other. What arrived is gone from here and from its field: it is not sent twice.
  const resting = new Map(); // the drafts about to be kept, by question
  let running = false;
  async function flush() {
    if (running) return;
    running = true;
    const refused = [];
    // Whoever says that the question is no good is not in the mood for a remark.
    const content = pending().every((id) => ["option", "later"].includes(state.answers[id].kind));
    try {
      for (const id of pending()) {
        const answer = state.answers[id];
        const got = await post("give", { id, ...answer });
        if (got.status === 200) {
          delete state.answers[id];
          clearTimeout(resting.get(id)); // else what was just sent would be kept as a draft again
          fieldOf(id).value = "";
        } else refused.push(got.status === 409 ? `${id} reads differently now` : (got.said.error ?? `${id} was not taken`));
      }
      sending = false;
      history.length = 0;
      say(refused.length ? `Not sent: ${refused.join("; ")}.` : "Sent.");
      voice($("#aside"), refused.length || !content ? "" : "sent");
      save();
    } catch {
      say("Kept. It is sent when Crowley is back.");
      offline();
    } finally {
      running = false;
    }
    await poll();
  }

  // An answer that was sent and that no session has read. Only this press takes one back: that a
  // question was reworded, or has left the page, never does.
  async function withdraw(id) {
    const before = given(id);
    try {
      const got = await post("withdraw", { id });
      say(got.status === 204 ? `${id}: taken back.` : (got.said.error ?? `${id} was not taken back.`));
      if (got.status === 204 && before?.words && !fieldOf(id).value) fieldOf(id).value = before.words;
    } catch {
      offline();
      say("Not taken back: Crowley is not there.");
    }
    await poll();
  }

  // Words after the answer. The field is emptied only when they have arrived.
  async function add(said) {
    try {
      const got = await post("give", said);
      if (got.status !== 200) {
        say(got.said.error ?? "That was not taken.");
        return false;
      }
    } catch {
      offline();
      say("Not sent: Crowley is not there. It stays in the field.");
      return false;
    }
    say("Sent.");
    await poll();
    return true;
  }

  // ---- drawing what is known -------------------------------------------------------------------

  function item(id, text, withRemove) {
    const li = element("li");
    const link = element("a", "", `${id}. ${shortOf(id)}`);
    link.href = `#q${id}`;
    li.append(link, element("strong", "", text));
    if (withRemove) {
      const remove = wordedButton("", "remove");
      remove.addEventListener("click", () => set([[id, null]]));
      li.append(remove);
    }
    return li;
  }

  function draw() {
    const waiting = ids.filter((id) => !isDone(id));
    worded($("#waiting"), "waiting", String(waiting.length));
    $(".start").hidden = !waiting.length;
    greet(waiting.length);
    const coming = waiting.length ? "" : (status?.next ?? "");
    write($("#coming"), coming && `${plain("soon")}: ${coming}`);
    for (const li of $$("#home .heap li")) li.hidden = isDone(li.dataset.id);
    for (const heap of $$("#home .heap")) {
      const open = $$("li", heap).filter((li) => !li.hidden);
      $(".count", heap).textContent = `${open.length} open`;
      heap.hidden = !open.length;
      const all = $(".yesall", heap);
      if (all) all.hidden = open.filter((li) => li.classList.contains("yes")).length < 2;
    }
    const answered = [
      ...pending().map((id) => item(id, `${sayOf(state.answers[id])} (not sent yet)`, false)),
      ...ids.filter((id) => given(id) && !state.answers[id]).map((id) => item(id, sayOf(given(id)), false)),
    ];
    $("#answered").hidden = !answered.length;
    worded($("#answered summary"), "given", `(${answered.length})`);
    $("#answered ul").replaceChildren(...answered);
    for (const screen of screens) {
      const id = screen.dataset.id;
      const answer = state.answers[id];
      $(".now", screen).textContent = answer
        ? `${plain("given")}: ${sayOf(answer)}`
        : given(id)
          ? `${plain("state-sent")}: ${sayOf(given(id))}. A new answer takes its place until it is read.`
          : gone(id)
            ? "This is decided, or it was withdrawn."
            : "";
      $(".back", screen).hidden = !given(id) || Boolean(answer);
      for (const one of $$(".choose", screen)) {
        const chosen =
          Boolean(answer) &&
          one.dataset.kind === answer.kind &&
          (answer.kind === "option" ? one.dataset.option === answer.option : one.dataset.said === answer.said);
        one.setAttribute("aria-pressed", String(chosen));
        one.classList.toggle("chosen", chosen);
        one.disabled = gone(id);
      }
    }
    $("#answers").replaceChildren(...pending().map((id) => item(id, sayOf(state.answers[id]), true)));
    $("#message").value = ["My decisions", ...pending().map((id) => messageLine(id, state.answers[id]))].join("\n");
    $("#count").textContent = pending().length ? `${pending().length} unsent` : "";
    $("#bar .tocheck").hidden = !pending().length;
    $("#bar .undo").disabled = !history.length;
    drawAfter();
  }

  const entries = new Map();
  function drawAfter() {
    const count = pending().length;
    const long = !online && Date.now() - lostAt > AWAY_LONG;
    for (const part of $$(".bycopy")) part.hidden = !long || !count;
    for (const part of $$(".bysending")) part.hidden = !count;
    $(".allsent").hidden = count > 0 || !status?.after.length;
    let line = "";
    if (!online) line = "Crowley is not running. What you answer is kept in this browser and sent when it is back.";
    else if (status && status.away > AWAY) line = "No session is waiting right now. Everything is kept, and read when one is back.";
    for (const part of $$(".away")) {
      write(part, line);
      part.classList.toggle("quiet", online);
    }

    const all = status?.after ?? [];
    for (const now of all) {
      if (!entries.has(now.id)) {
        entries.set(now.id, entry(now, add));
        $("#after").append(entries.get(now.id));
      }
      entries.get(now.id).draw(now);
    }
    for (const [id, li] of entries) li.hidden = !all.some((now) => now.id === id);
    const head = headline(all);
    write($("#now .counts"), sending ? "Kept, not sent yet" : head.under || "Nothing sent yet");
    // Entries never move, so the way to the agent's question is a button and not a new order.
    $(".toask").hidden = !head.questions;
    const link = $("#bar .tonow");
    link.hidden = !all.length || current()?.id === "now";
    worded(link, head.questions ? "toask" : "answers", head.questions ? `(${head.questions})` : "");
    link.classList.toggle("asks", head.questions > 0);
    const since = $("#home .since");
    since.hidden = !all.length;
    write($("a", since), `${plain("answers")}: ${head.under}`);
    document.title = document.title.replace(/^(\(\d+\) )?/, head.questions ? `(${head.questions}) ` : "");
    for (const li of $$(".sight")) li.hidden = Boolean(status) && !status.sights.includes(li.dataset.id);
    $(".sights").hidden = $$(".sight").every((li) => li.hidden);
    const added = newOnes();
    const fresh = $("#bar .fresh");
    fresh.hidden = !added.length;
    worded(fresh, "new", `(${added.length})`);
    drawOnward(added);
  }

  // Written or reworded since this page was drawn. They wait behind a button: nothing moves by itself.
  const newOnes = () => Object.entries(status?.questions ?? {}).filter(([id, to]) => screenOf(id)?.dataset.to !== to).map(([id]) => id);

  function drawOnward(added) {
    const box = $("#onward");
    const sets = onward(questions, isDone);
    const coming = status?.next ?? "";
    const key = JSON.stringify([sets, added, coming]);
    if (box.dataset.drawn === key) return;
    box.dataset.drawn = key;
    const focused = box.contains(document.activeElement);
    // The next one and a few more: all of them stand on the first screen.
    const parts = sets.slice(0, 4).map((one, index) => {
      const count = one.ids.length;
      const go = index ? button("go", `${one.title} (${count})`) : wordedButton("go first", "next", `\u00b7 ${one.title} (${count})`);
      go.dataset.go = one.ids[0];
      return go;
    });
    if (added.length) {
      parts.push(wordedButton(parts.length ? "fresh" : "fresh first", "new", `(${added.length})`));
    }
    // Never a dead end: the first screen is one press away, and with nothing left it is the way on.
    const left = sets.reduce((sum, one) => sum + one.ids.length, 0);
    const nothing = !parts.length;
    parts.push(wordedButton(nothing ? "home first" : "home", "home", left ? `(${left})` : ""));
    if (nothing) parts.push(element("p", "nomore", coming ? `${plain("soon")}: ${coming}` : "No more questions for now. New ones appear here."));
    box.replaceChildren(...parts);
    if (focused) $("button", box).focus({ preventScroll: true });
  }

  let timer = 0;
  async function poll() {
    clearTimeout(timer);
    try {
      const got = await fetch("status");
      if (!got.ok) throw new Error(String(got.status));
      status = await got.json();
      const back = !online;
      online = true;
      if (unkept) keep();
      if (back && sending) flush();
      draw();
    } catch {
      offline();
    }
    clearTimeout(timer);
    timer = setTimeout(poll, document.hidden ? 15000 : 2000);
  }

  // ---- screens ---------------------------------------------------------------------------------

  function nextOpen(from) {
    // Within its subject: the end of one is where the answers are checked and sent.
    const same = ids.filter((id) => screenOf(id).dataset.set === screenOf(from).dataset.set);
    const at = same.indexOf(from) + 1;
    return [...same.slice(at), ...same.slice(0, at)].find((id) => !isDone(id) && id !== from);
  }

  function loadPictures(screen) {
    for (const img of $$("img[data-src], audio[data-src]", screen)) {
      if (img.closest("[data-view][hidden]")) continue;
      img.src = img.dataset.src;
      img.removeAttribute("data-src");
    }
  }

  function show() {
    const hash = location.hash.slice(1);
    const screen = ["check", "now"].includes(hash) ? $(`#${hash}`) : (screens.find((s) => s.id === hash) ?? $("#home"));
    for (const other of screens) unask(other);
    for (const other of $$("main > section")) other.hidden = other !== screen;
    for (const sound of $$("audio")) if (!screen.contains(sound)) sound.pause();
    if (screen.classList.contains("question")) {
      loadPictures(screen);
      const next = nextOpen(screen.dataset.id);
      if (next) loadPictures(screenOf(next));
      const box = fieldOf(screen.dataset.id);
      if (!box.value) box.value = state.answers[screen.dataset.id]?.words ?? "";
    }
    window.scrollTo(0, 0);
    if (hash) $("h1", screen).focus({ preventScroll: true });
    draw();
    if (screen.id === "now") $("#onward button")?.focus({ preventScroll: true });
    fit(screen);
    $$("textarea").forEach(grow);
  }

  // A picture that stands alone takes the width, at a whole number of screen pixels to one of its own;
  // one wider than the window is scaled down to it.
  function fit(screen) {
    for (const img of $$(".today .zoom > img[width]", screen)) {
      const own = Number(img.getAttribute("width"));
      const room = img.closest(".today").clientWidth;
      const times = Math.floor(room / own);
      img.style.width = `${times ? times * own : room}px`;
    }
  }

  function step(by) {
    const at = ids.indexOf(current()?.dataset.id);
    if (at < 0) return;
    const to = at + by;
    location.hash = to < 0 ? "" : to >= ids.length ? "check" : `q${ids[to]}`;
  }

  // ---- answering -------------------------------------------------------------------------------

  function answer(screen, one) {
    const id = screen.dataset.id;
    if (gone(id)) return;
    const words = fieldOf(id).value.trim();
    if (one?.dataset.say && !words) {
      askForWords(screen, one);
      return;
    }
    // Words alone, on a question already answered here, are added to that answer.
    const before = state.answers[id];
    const fresh = { kind: "words", option: "", said: "in my words", why: "", ...(one ? { ...one.dataset } : {}) };
    const made = !one && before ? { ...before, words } : { kind: fresh.kind, option: fresh.option, said: fresh.said, why: fresh.why, words };
    unask(screen);
    set([[id, made]]);
    say(`${id}: ${saidOf(made)}.`);
    if (made.kind === "later") voice($("#aside"), "later");
    const next = nextOpen(id);
    location.hash = next ? `q${next}` : "check";
  }

  // An option that needs words: say what to write, put the cursor there and show what to read.
  function askForWords(screen, one) {
    unask(screen);
    screen.dataset.pending = one.dataset.option;
    one.classList.add("pending");
    const prompt = $(".prompt", screen);
    write(prompt, `${one.dataset.said}: ${one.dataset.say}`);
    fieldOf(screen.dataset.id).focus({ preventScroll: true });
    prompt.scrollIntoView({ block: "opens" in one.dataset ? "start" : "center" });
  }

  function unask(screen) {
    delete screen.dataset.pending;
    for (const one of $$(".pending", screen)) one.classList.remove("pending");
    $(".prompt", screen).hidden = true;
  }

  const toDetails = (screen) => $(".full", screen)?.scrollIntoView({ block: "start" });

  function yes(numbers) {
    const changes = numbers.map((id) => {
      const one = $(`#home li[data-id="${CSS.escape(id)}"] .yesone`);
      return [id, { kind: "option", option: one.dataset.option, said: one.dataset.said, why: "", words: "" }];
    });
    if (!changes.length) return;
    set(changes);
    say(`Yes to ${numbers.join(", ")}.`);
  }

  // One, or a whole subject with one press; undone like any other answer.
  function putOff(numbers) {
    set(numbers.map((id) => [id, { kind: "later", option: "", said: "not now", why: "", words: "" }]));
    say(`Later: ${numbers.join(", ")}. Not sent yet.`);
    voice($("#aside"), "later");
  }

  async function copy() {
    const box = $("#message");
    try {
      await navigator.clipboard.writeText(box.value);
      say("Copied. Paste it into the chat.");
    } catch {
      box.select();
      say("Press Ctrl+C to copy.");
    }
  }

  function enlarge(one) {
    const img = $("img", one);
    const big = $("#big img");
    delete big.dataset.ground;
    big.src = img.getAttribute("src") ?? img.dataset.src;
    big.alt = img.alt;
    const own = Number(img.getAttribute("width")) || img.naturalWidth;
    big.style.width = `${own * (own < 700 ? 2 : 1)}px`;
    $("#big").showModal();
  }

  async function sendSight(li, kind) {
    const box = $("textarea", li);
    const words = box.value.trim();
    if (kind === "wrong" && !words) return;
    if (await add({ id: li.dataset.id, kind, words })) box.value = "";
  }

  const presses = {
    go: (one) => (location.hash = `q${one.dataset.go}`),
    home: () => (location.hash = ""),
    choose: (one, screen) => answer(screen, one),
    prev: () => step(-1),
    next: () => step(1),
    start: () => (location.hash = `q${ids.find((id) => !isDone(id))}`),
    yesone: (_one, _screen, li) => yes([li.dataset.id]),
    yesall: (one) =>
      yes($$("li.yes", one.closest("section")).filter((l) => !l.hidden).map((l) => l.dataset.id)),
    laterone: (_one, _screen, li) => putOff([li.dataset.id]),
    putoff: (one) => {
      const { topic } = one.closest("section").dataset;
      putOff(questions.filter((q) => q.set === topic && !isDone(q.id)).map((q) => q.id));
    },
    copy: () => copy(),
    done: () => done(),
    undo: () => undo(),
    withdraw: (_one, screen) => withdraw(screen.dataset.id),
    fresh: () => {
      // Straight to the first of them; what is typed is kept as a draft.
      const [first] = newOnes();
      window.history.replaceState(null, "", first ? `#q${first}` : "#");
      location.reload();
    },
    view: (one, screen) => {
      for (const other of $$(".view", screen)) other.setAttribute("aria-pressed", String(other === one));
      for (const view of $$("[data-view]", screen)) view.hidden = view.dataset.view !== one.dataset.show;
      for (const sound of $$("[data-view][hidden]", screen)) sound.pause?.();
      loadPictures(screen);
      fit(screen);
    },
    zoom: (one) => enlarge(one),
    play: (one) => {
      const img = $("img", one.parentElement);
      const moves = one.dataset.moves === "yes";
      if (!img.dataset.still) img.dataset.still = img.getAttribute("src");
      img.src = moves ? img.dataset.still : img.dataset.moving;
      one.dataset.moves = moves ? "" : "yes";
      worded(one, moves ? "play" : "stop");
    },
    close: () => $("#big").close(),
    fine: (_one, _screen, li) => sendSight(li, "fine"),
    bad: (one, _screen, li) => {
      const form = $("form", li);
      form.hidden = !form.hidden;
      one.setAttribute("aria-expanded", String(!form.hidden));
      if (!form.hidden) $("textarea", form).focus();
    },
    toask: () => {
      const asking = $('#after li[data-state="question"]');
      asking.scrollIntoView({ block: "start" });
      $(".asking button, .asking textarea", asking).focus({ preventScroll: true });
    },
  };
  document.addEventListener("click", (event) => {
    const one = event.target.closest("button");
    const name = [...(one?.classList ?? [])].find((known) => Object.hasOwn(presses, known));
    if (name) presses[name](one, one.closest("section.question"), one.closest("li"));
  });
  $("#big img").addEventListener("click", () => $("#big").close());

  document.addEventListener("submit", (event) => {
    event.preventDefault();
    const sight = event.target.closest(".sight");
    if (sight) sendSight(sight, "wrong");
    const screen = event.target.closest("section.question");
    if (!screen || !fieldOf(screen.dataset.id).value.trim()) return;
    const waits = screen.dataset.pending;
    answer(screen, waits ? $(`.choose[data-option="${CSS.escape(waits)}"]`, screen) : null);
  });

  // A field is as tall as what is in it, so nothing scrolls inside; where the browser cannot do it itself.
  function grow(box) {
    if (CSS.supports("field-sizing", "content") || !box.offsetParent) return;
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight + 4}px`;
  }

  // What is typed goes to the listener after a short rest, so that it outlives this page and other
  // fronts see it.
  document.addEventListener("input", (event) => {
    const box = event.target;
    if (!box.matches("textarea")) return;
    grow(box);
    const screen = box.closest("section.question");
    if (!screen) return;
    const id = screen.dataset.id;
    clearTimeout(resting.get(id));
    resting.set(id, setTimeout(() => post("draft", { id, words: box.value }).catch(offline), 700));
  });

  document.addEventListener("keydown", (event) => {
    // Enter is a new paragraph in a field; with Ctrl it sends.
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && event.target.matches("textarea")) {
      event.preventDefault();
      event.target.form?.requestSubmit();
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey || $("#big").open) return;
    const screen = current();
    const asked = screen?.classList.contains("question");
    if (event.target.matches("textarea")) {
      if (event.key !== "Escape") return;
      event.target.blur();
      if (asked) unask(screen);
      return;
    }
    const key = event.key.toLowerCase();
    if (key === "u") undo();
    if (!asked) return;
    if (key === "arrowleft") step(-1);
    else if (key === "arrowright") step(1);
    else if (key === "m") toDetails(screen);
    else {
      const kinds = { n: "later", 0: "none" };
      const one = key in kinds ? $(`.choose[data-kind="${kinds[key]}"]`, screen) : $$("article .choose", screen)[Number(key) - 1];
      if (one && !event.repeat) {
        event.preventDefault();
        answer(screen, one);
      }
    }
  });

  document.addEventListener("visibilitychange", () => !document.hidden && poll());
  window.addEventListener("hashchange", show);
  window.addEventListener("resize", () => current() && fit(current()));
  if (changed.length) {
    write($("#changed"), `Reworded since you answered, so asked again: ${changed.join(", ")}.`);
    save();
  }
  show();
  poll();
}

// One answer under "Answers". Made once and then changed in place, so nothing flickers, scrolls
// or loses the cursor when an agent says something new.
function entry(first, add) {
  const id = first.id;
  const li = element("li", "after");
  const link = element("a", "q");
  link.href = `#q${id}`;
  link.append(element("small", "", id), document.createTextNode(first.short));
  const line = element("p", "state");
  const understood = element("p", "understood");
  const doing = element("p", "doing");
  const shown = element("div", "result");
  const explain = element("p", "explain");
  const ask = element("p", "ask");
  const choices = element("div", "choices");
  const asking = element("div", "asking");
  const reply = field(`r${id}`);
  asking.append(explain, ask, choices, reply);
  const chose = element("p", "chose");
  const words = element("p", "words");
  const said = element("div", "said");
  said.append(chose, words);
  const wrong = wordedButton("wrong", "misread");
  const fix = field(`f${id}`);
  const toggle = (open) => {
    fix.hidden = !open;
    wrong.setAttribute("aria-expanded", String(open));
    if (open) fix.querySelector("textarea").focus();
  };
  fix.hidden = true;
  wrong.setAttribute("aria-expanded", "false");
  wrong.addEventListener("click", () => toggle(fix.hidden));
  li.append(link, line, understood, doing, shown, asking, said, wrong, fix);

  const sends = (form, kind, then) =>
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const box = form.querySelector("textarea");
      const text = box.value.trim();
      if (!text || !(await add({ id, kind, words: text, about: kind === "reply" ? ask.textContent : "" }))) return;
      box.value = "";
      then?.();
    });
  sends(fix, "correction", () => toggle(false));
  sends(reply, "reply");

  li.draw = (now) => {
    const says = now.reply;
    li.dataset.state = now.state;
    worded(line, `state-${now.state}`);
    understood.classList.toggle("stale", Boolean(says) && !now.heard);
    write(understood, says?.understood ? `${plain("understood")}${now.heard ? "" : " (before your last words)"}: ${says.understood}` : "");
    write(doing, now.heard ? (says?.doing ?? "") : "");
    // The time makes a new result a new picture.
    const show = now.heard && says?.show ? `result?id=${encodeURIComponent(id)}&at=${encodeURIComponent(says.at)}` : "";
    if (shown.dataset.show !== show) {
      shown.dataset.show = show;
      shown.replaceChildren();
      if (show) {
        const open = worded(element("a"), "result");
        open.href = show;
        open.target = "_blank";
        open.rel = "noopener";
        const picture = element("img");
        picture.alt = `The result for ${id}`;
        picture.addEventListener("load", () => open.replaceChildren(picture));
        picture.src = show;
        shown.append(open);
      }
    }
    asking.hidden = now.state !== "question";
    if (!asking.hidden) {
      write(explain, says.explain);
      write(ask, says.ask);
      if (choices.dataset.for !== says.ask) {
        choices.dataset.for = says.ask;
        choices.replaceChildren(
          ...says.choices.map((choice) => {
            const one = button("", choice);
            one.addEventListener("click", () => add({ id, kind: "reply", words: choice, about: says.ask }));
            return one;
          }),
        );
      }
    }
    write(chose, now.chose ? `${plain("given")}: ${now.chose}` : "");
    write(words, now.words);
    wrong.hidden = now.state === "sent" && !says;
  };
  return li;
}

function field(id) {
  const form = element("form", "tell");
  const label = element("label");
  label.append(wordedLabel("words"));
  label.htmlFor = id;
  const box = element("textarea", "draft");
  box.id = id;
  box.rows = 6;
  const send = wordedButton("", "sendwords");
  send.type = "submit";
  form.append(label, box, send);
  return form;
}
