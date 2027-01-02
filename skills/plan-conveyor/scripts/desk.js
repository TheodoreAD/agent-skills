// The script of Crowley's page: a list of everything, one item open beside it, and each answer sent to the
// listener (desk_listen.py) by the press that gives it. An item is called <desk>/<number> here. What may be asked and answered is settled in desk_questions.py, not here.
"use strict";

// Every button, label and state: its sign, its word and the full sentence. From desk_words.py, with the page.
const fromPage = (name) => JSON.parse(document.getElementById(name).textContent);
const WORDS = fromPage("words");
const VOICE = fromPage("voice"); // Crowley's lines by occasion, from desk_voice.py; empty where he is turned off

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

// A label as text, for a line that is written whole.
function plain(name) {
  const [sign, word] = WORDS[name] ?? ["", name];
  return `${sign} ${word}`.trim();
}

start();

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
  let drafts = {};
  try {
    const got = await fetch("/drafts");
    if (got.ok) drafts = await got.json();
  } catch {
    // no listener: the page says so by itself
  }
  run(drafts);
}

function run(drafts) {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const KEY = "crowley:unsent";
  const LONG = 12 * 3600_000; // since the last press here, after which one has been away
  const AWAY = 300; // seconds: between two rounds a session is gone for a moment, which says nothing
  const NARROW = window.matchMedia("(max-width: 60rem)"); // the list and an item are two screens then
  const LOOKING = looking(location.search, navigator); // then a piece that is opened does not count as started
  const ITEMS = fromPage("items");
  const HERE = fromPage("here");
  const REPOS = fromPage("repos"); // what each desk is called
  const deskOf = (id) => id.slice(0, id.lastIndexOf("/"));
  const itemOf = new Map(ITEMS.map((item) => [item.id, item]));
  const screens = $$("main > section[data-id]");
  const byId = new Map(screens.map((s) => [s.dataset.id, s]));
  const screenOf = (id) => byId.get(id);
  const fieldOf = (id) => $("textarea", screenOf(id));
  const numberOf = (id) => id.slice(id.lastIndexOf("/") + 1);
  // The screens for several questions, of like ones and of rounds, by their keys: g<desk>/<name>.
  const ALIKE = new Map(fromPage("together").map((one) => [one.key, one]));
  const written = (id) => Boolean(fieldOf(id).value.trim());
  // What is marked on the parts of a shown thing: "1+,3-", a part's number and whether it is liked.
  const markButtons = (id) => $$(".mark", screenOf(id));
  const markOf = (one) => `${one.closest("[data-part]").dataset.part}${one.dataset.mark}`;
  const marksOf = (id) =>
    markButtons(id)
      .filter((one) => one.getAttribute("aria-pressed") === "true")
      .map(markOf)
      .join(",");
  const setMarks = (id, marks = "") => {
    const set = marks.split(",");
    for (const one of markButtons(id)) one.setAttribute("aria-pressed", String(set.includes(markOf(one))));
  };
  const likeScreen = (key) => $$("main > section.together").find((one) => one.dataset.group === key);
  const ROUNDS = [...ALIKE.values()].filter((one) => one.round);
  const inRound = (id) => ROUNDS.some((one) => one.ids.includes(id));
  const leftOn = (key) => {
    const { ids, round } = ALIKE.get(key);
    return members(places(ITEMS, unsent, status).inbox, ids, round ? () => false : written);
  };

  const remembered = (key, other) => {
    try {
      return JSON.parse(localStorage.getItem(key)) ?? other;
    } catch {
      return other; // the browser may refuse to keep anything (private window)
    }
  };
  const remember = (key, value) => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // then it holds as long as this page is open
    }
  };

  // Pressed, and not arrived yet: for a moment, or for as long as the listener is away.
  const unsent = remembered(KEY, {});
  // What was sent on pieces and has not arrived: one after the other, so that none takes another's place.
  const queue = remembered("crowley:queue", []);
  // Where they were reading: the last piece, and how far down each piece and each long page.
  const spot = { last: "", at: {}, long: {}, ...remembered("crowley:spot", {}) };
  const keepSpot = () => remember("crowley:spot", spot);
  const before = remembered("crowley:pressed", 0);
  let status = fromPage("status"); // how it stood when the page was made; asked for anew all the time
  let online = true;
  let place = "inbox";
  let axis = remembered("crowley:axis", "repo");
  let open = ""; // the key of the row that is open: q<id> a question or a thing to see, a<id> an answer, or "news"
  let last = []; // the ids whose answers the line above speaks of: one, or all of one press
  let went = ""; // what that press sent, as the line says it
  const acceptedAll = new Set(); // shown things whose pieces were all accepted at once: Undo leaves them unmarked
  let from = ""; // what was open when they were sent
  let trouble = "";
  const picks = remembered("crowley:picks", {}); // what was changed on a screen for like questions, by id
  // What is pressed on a round and not sent: {to, kind, option}, by id. `to`: of the question as it read then.
  const chosen = remembered("crowley:round", {});

  // The page before this one gathered answers until Finish was pressed. What it still holds goes out now.
  function fromTheOldPage() {
    try {
      for (const key of Object.keys(localStorage)) {
        const desk = /^desk:\/(.+)\/$/.exec(key)?.[1];
        if (!desk) continue;
        for (const [number, answer] of Object.entries(JSON.parse(localStorage.getItem(key))?.answers ?? {})) {
          unsent[`${decodeURIComponent(desk)}/${number}`] ??= answer;
        }
        remember(KEY, unsent);
        localStorage.removeItem(key);
      }
    } catch {
      // nothing is kept in this browser
    }
  }

  async function post(id, what, body) {
    const cut = id.lastIndexOf("/");
    const got = await fetch(`/${cut < 0 ? "" : `${encodeURIComponent(id.slice(0, cut))}/`}${what}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, id: numberOf(id) }),
      keepalive: true,
    });
    return { status: got.status, said: got.status === 204 ? {} : await got.json().catch(() => ({})) };
  }

  const given = (id) => status?.given[id];
  const gone = (id) => Boolean(status) && !(id in status.questions) && !itemOf.get(id)?.sight && !itemOf.get(id)?.piece;
  const stateOf = (id) => status?.pieces?.[id];
  const stopped = (id) => status?.stopped?.includes(id) ?? Boolean(itemOf.get(id)?.blocks);
  const finding = () => $("#find").value.toLowerCase().split(/\s+/).filter(Boolean);
  const shortOf = (id) => itemOf.get(id)?.short ?? status?.after.find((entry) => entry.id === id)?.short ?? numberOf(id);

  // ---- the list ----------------------------------------------------------------------------------

  // An answered item that is not on this page any more has only what its receipt says.
  function rowOf(key) {
    if (key === "news") return { key, short: "Since you left", sign: "news", first: true, labels: {} };
    if (key === "finished") {
      const { new: count, lines } = status.finished;
      const many = count || lines.length;
      return { key, short: `${many} finished plan${many === 1 ? "" : "s"}`, sign: "finished", done: true, labels: {} };
    }
    if (key[0] === "g") {
      const rows = leftOn(key).map((id) => rowOf(`q${id}`));
      // A label that all of its questions share is its own.
      const shared = (name) => (rows.every((row) => row.labels[name] === rows[0].labels[name]) ? rows[0].labels[name] : "");
      const labels = Object.fromEntries(["repo", "feature", "request", "session"].map((name) => [name, shared(name)]));
      const stop = leftOn(key).some(stopped);
      const kind = place === "inbox" ? (stop ? "stopped" : "start") : "";
      const { round, title } = ALIKE.get(key);
      return { key, short: round ? `${title} (${rows.length})` : `${rows.length} similar questions`, sign: stop ? "row-stopped" : "row-start", kind, blocks: stop && place === "inbox", labels };
    }
    const id = key.slice(1);
    const item = itemOf.get(id);
    const labels = item?.labels ?? { repo: REPOS[deskOf(id)] };
    if (item?.piece) {
      const now = stateOf(id);
      const read = now ? now.read : !item.unread;
      const sign = read ? "readit" : now?.opened ? "started" : "unread";
      return { key, id, short: item.short, sign, fresh: !read, labels };
    }
    if (item?.kind === "read" && key[0] === "q") {
      const fresh = !unsent[id] && (status?.sights.includes(id) ?? true);
      return { key, id, short: item.short, sign: fresh ? "unread" : "readit", fresh, labels };
    }
    if (key[0] === "q") {
      // A question goes by whether work is held now, a shown thing by what it says of itself.
      const kind = item.sight ? item.kind : stopped(id) ? "stopped" : "start";
      return { key, id, short: item.short, sign: `row-${kind}`, kind: place === "inbox" ? kind : "", blocks: kind === "stopped" && place === "inbox", labels };
    }
    const entry = status.after.find((one) => one.id === id);
    // What was asked then: the question may read differently by now.
    return { key, id, short: entry.short || shortOf(id), sign: `state-${entry.state}`, kind: entry.state === "question" ? "stopped" : "", blocks: entry.state === "question", loose: entry.state === "loose", labels };
  }

  function listed() {
    const all = places(ITEMS, unsent, status);
    // The newest first among what is done; elsewhere the order in which it is best decided.
    const words = finding();
    const keys =
      place === "inbox"
        ? gathered(all.inbox, [...ALIKE.values()], written)
        : place === "reading"
          ? all.reading.filter((key) => words.every((word) => itemOf.get(key.slice(1)).find.includes(word)))
          : all[place];
    const newest = place === "archive" || place === "reading";
    return { all, groups: grouped((newest ? keys.toReversed() : keys).map(rowOf), axis) };
  }
  const orderOf = (groups) => groups.flatMap((group) => group.rows.map((row) => row.key));

  function drawList() {
    const { all, groups } = listed();
    for (const tab of $$("#top .place")) {
      // What nobody is working on is listed, and not counted as if somebody were. Of the reading only what is new.
      const count = all[tab.dataset.place].filter((key) =>
        tab.dataset.place === "reading" ? rowOf(key).fresh : key[0] !== "a" || !rowOf(key).loose,
      ).length;
      $("b", tab).textContent = tab.dataset.place === "archive" || !count ? "" : String(count);
      tab.setAttribute("aria-pressed", String(tab.dataset.place === place));
    }
    $("#find").hidden = place !== "reading";
    const drawn = JSON.stringify([place, open, groups]);
    const box = $("#rows");
    if (box.dataset.drawn !== drawn) {
      box.dataset.drawn = drawn;
      const focused = box.contains(document.activeElement);
      box.replaceChildren(
        ...groups.flatMap(({ title, rows, label }) => {
          const list = element("ul");
          // A subject of several rows is said once, over them.
          rows.forEach((row, i) => {
            const same = (other) => other && under(other) && under(other) === under(row);
            if (same(rows[i + 1]) && !same(rows[i - 1])) list.append(element("li", "subject", under(row)));
            list.append(rowNode(row, same(rows[i - 1]) || same(rows[i + 1])));
          });
          if (!title) return [list];
          const text = label ? title : title === "none" ? "Without this label" : plain(title);
          const head = element("h2", label ? "" : (HEADS[title] ?? ""), text);
          head.append(element("small", "", String(rows.length)));
          return [head, list];
        }),
      );
      if (!groups.length) box.append(element("p", "other", "Nothing here."));
      if (focused) $("[aria-current]", box)?.focus({ preventScroll: true });
      $("[aria-current]", box)?.scrollIntoView({ block: "nearest" });
    }
    const waiting = all.inbox.length;
    document.title = waiting ? `(${waiting}) Crowley` : "Crowley";
    greet(waiting);
    return groups;
  }

  // Under the headings of the Inbox, which go by kind, a row says both where it is from and its label.
  const under = (row) => {
    const other = axis === "repo" ? row.labels.feature : row.labels.repo;
    if (!row.kind) return other;
    return [...new Set([row.labels.repo, row.labels[axis === "repo" ? "feature" : axis]])].filter(Boolean).join(" \u00b7 ");
  };
  const HEADS = { "head-stopped": "holds", "head-start": "decide", "head-keep": "decide" };

  function rowNode(row, said = false) {
    const li = element("li");
    const link = element("a", row.blocks ? "row holds" : "row");
    link.href = `#${row.key}`;
    if (row.key === open) link.setAttribute("aria-current", "true");
    const [sign, word, full] = WORDS[row.sign];
    const mark = element("span", "sign", sign);
    mark.title = full;
    link.title = full;
    mark.append(element("span", "sr", word));
    const text = element("span", "what", row.short);
    // By its number the person and the agents speak of it. A thing to look at has none.
    const number = numberOf(row.id ?? "").replace(/^r-/, "");
    if (/^\d+[a-z]?$/.test(number)) text.prepend(element("b", "number", number), " ");
    const other = under(row);
    if (other && !said) text.append(element("small", "", other));
    link.append(mark, text);
    li.append(link);
    return li;
  }

  // ---- Crowley himself ---------------------------------------------------------------------------

  // Quiet where something is hard: work that stands still, a session that asks back, no listener.
  const quiet = () => !online || trouble || places(ITEMS, unsent, status).inbox.some((key) => key !== "news" && rowOf(key).blocks);

  function voice(node, occasion) {
    const line = !occasion || quiet() ? "" : lineOf(VOICE[occasion], remembered("crowley:said", ""), Math.random());
    if (line) remember("crowley:said", line);
    write(node, line);
  }
  let greeted = "";
  function greet(waiting) {
    if (!status) return; // not before it is known what waits
    const now = quiet() ? "quiet" : waiting ? "waits" : "empty";
    if (greeted === now) return;
    const back = !greeted && before && Date.now() - before > LONG;
    greeted = now;
    voice($("#greets"), now === "quiet" ? "" : now === "empty" ? "empty" : back ? "back" : "greeting");
  }

  // ---- giving an answer --------------------------------------------------------------------------

  // It counts at once: the next item opens while the answer is on its way.
  function give(id, answer) {
    // A piece stays open: it is there to be read, whatever was said.
    if (itemOf.get(id)?.piece) return tell(id, answer);
    const order = orderOf(listed().groups);
    hold(id, answer);
    // What is only read stays open, as a piece does.
    let next = place === "reading" ? `q${id}` : "";
    if (place === "inbox") {
      const rows = orderOf(listed().groups);
      next = following(order.filter((key) => key[0] !== "g" || rows.includes(key)), `q${id}`);
      // A question that has a line beside others is answered there.
      next = rows.find((key) => key[0] === "g" && leftOn(key).includes(next.slice(1))) ?? next;
    }
    send([id], next, answer.kind);
  }

  // On a piece: kept in line, and the field is free at once for the next thing.
  function tell(id, { kind, option, said, words }) {
    queue.push({ id, kind, option, said, words });
    remember("crowley:queue", queue);
    clearTimeout(resting.get(id));
    if (words) fieldOf(id).value = "";
    remember("crowley:pressed", Date.now());
    trouble = "";
    last = [id];
    went = sentAs([[id, { kind, said }]]);
    from = open;
    draw();
    flush();
  }

  // ---- saying what will be sent, and what was -----------------------------------------------------

  const briefly = ({ kind, said }) => ({ later: "later", more: "more", words: "in your words" })[kind] ?? said;

  function sentAs(sent) {
    if (sent.length > 1) return sent.map(([id, one]) => `${numberOf(id)} ${briefly(one)}`).join(", ");
    const [[id, one]] = sent;
    if (itemOf.get(id)?.sight) return `${shortOf(id)}: ${briefly(one)}`;
    return `${numberOf(id).replace(/^r-/, "reading ")} ${briefly(one)} (${shortOf(id)})`;
  }

  // The lines above a Send: what it will say of each item, and of those that stay.
  function drawWill(box, head, lines) {
    write($(".head", box), head);
    const list = $("ul", box);
    const drawn = JSON.stringify(lines);
    if (list.dataset.drawn === drawn) return;
    list.dataset.drawn = drawn;
    list.hidden = !lines.length;
    list.replaceChildren(
      ...lines.map(({ name, text, grave, stays }) => {
        const li = element("li", stays ? "stays" : "");
        li.append(element("b", "", /[?!.:]$/.test(name) ? name : `${name}:`), ` ${text}`);
        if (grave) li.append(" ", element("span", "grave", grave));
        return li;
      }),
    );
  }

  // The pieces of a shown thing that are decided one by one, each with its mark.
  const piecesOn = (screen) =>
    $$("p.part", screen).map((part) => ({
      number: part.dataset.part,
      name: part.dataset.name,
      mark: $$(".mark", part).find((one) => one.getAttribute("aria-pressed") === "true")?.dataset.mark ?? "",
    }));

  function drawPieces(screen) {
    const box = $(".will", screen);
    const words = fieldOf(screen.dataset.id).value.trim();
    const pieces = piecesOn(screen);
    const state = words || pieces.some((piece) => piece.mark) ? "picked" : "empty";
    const all = pieces.length === 2 ? "both" : `all ${pieces.length}`;
    const stays = box.dataset.stays === "stays";
    // The words are about the card; where one piece alone is to be reworked they are said with that one.
    const reworked = pieces.filter((piece) => piece.mark === "-");
    const about = reworked.length === 1 ? reworked[0] : null;
    const quoted = words && `\u201c${words}\u201d`;
    const says = (piece) => {
      if (piece.mark === "+") return "accept it.";
      if (piece.mark === "-") return piece === about && quoted ? `rework it. ${quoted}` : "rework it.";
      return stays ? "not marked, so it stays." : "not marked.";
    };
    const lines = pieces.map((piece) => ({ name: `${piece.number} ${piece.name}`, text: says(piece), stays: !piece.mark }));
    if (quoted && !about) lines.push({ name: "Your words", text: quoted });
    const nothing = `Nothing is marked, so ${stays ? `${all} stay.` : `Accept takes ${all}.`}`;
    drawWill(box, state === "empty" ? nothing : "Send will say:", state === "empty" ? [] : lines);
    const accepts = can("pick", state, "all");
    worded($(".sendpieces", box), accepts ? "acceptall" : "sendpieces", accepts ? all : "");
  }

  // What was done to each piece, in the words that the listener keeps too.
  function summed(screen, marked) {
    const marks = new Map(marked.split(",").map((one) => [one.slice(0, -1), one.slice(-1)]));
    const left = $(".will", screen).dataset.stays;
    return piecesOn(screen)
      .map((piece) => `${piece.name} ${{ "+": "accept", "-": "rework" }[marks.get(piece.number)] ?? left}`)
      .join(", ");
  }

  // With nothing marked or typed it accepts every piece, and that takes the button itself, not Ctrl+Enter.
  function sendPieces(screen, pressed) {
    const id = screen.dataset.id;
    const words = fieldOf(id).value.trim();
    let option = marksOf(id);
    acceptedAll.delete(id);
    if (!option && !words) {
      if (!pressed) return;
      option = piecesOn(screen)
        .map((piece) => `${piece.number}+`)
        .join(",");
      acceptedAll.add(id);
    }
    const kind = option.includes("-") ? "wrong" : option ? "fine" : "words";
    give(id, { kind, option, said: option ? summed(screen, option) : "in your own words", why: "", words });
  }

  // Words have a Send of their own only in the states that the chart gives one: typed, or asked for.
  function drawForm(screen) {
    if ($(".will", screen)) return drawPieces(screen);
    const send = $("form.own [type=submit], form.tell [type=submit]", screen);
    if (!send) return;
    const typed = fieldOf(screen.dataset.id).value.trim();
    send.hidden = !can("one", typed ? "typed" : screen.dataset.pending ? "needs" : "open", "send");
  }

  const giveBack = (id, words) => {
    if (words && screenOf(id) && !fieldOf(id).value.includes(words)) fieldOf(id).value = [words, fieldOf(id).value].filter(Boolean).join("\n\n");
  };

  async function flushQueue() {
    while (queue.length) {
      const { id, kind, option, said, words } = queue[0];
      const got = await post(id, "give", { kind, option, words });
      queue.shift();
      remember("crowley:queue", queue);
      if (got.status === 200) arrived(id, { kind, said, words });
      else {
        trouble = `Not sent: ${got.said.error ?? shortOf(id)}`;
        giveBack(id, words);
      }
    }
  }

  function hold(id, answer) {
    // On a shown thing what has not arrived yet goes along with the next press, so that nothing is replaced.
    const waits = screenOf(id).classList.contains("sight") ? unsent[id]?.words : "";
    const words = waits && !answer.words.includes(waits) ? `${waits}\n\n${answer.words}`.trim() : answer.words;
    unsent[id] = { ...answer, words, to: screenOf(id).dataset.to ?? "" };
    clearTimeout(resting.get(id)); // else what was just sent would be kept as a draft again
  }

  // One press, one answer or many: each goes out by itself, and Undo takes back all of the press.
  function send(ids, next, kind) {
    remember(KEY, unsent);
    remember("crowley:pressed", Date.now());
    trouble = "";
    last = ids;
    went = sentAs(ids.map((id) => [id, unsent[id]]));
    from = open;
    const content = ["option", "later", "fine"].includes(kind);
    voice($("#aside"), !content ? "" : kind === "later" ? "later" : "sent");
    go(next);
    flush();
  }

  // ---- like questions on one screen ---------------------------------------------------------------

  const picked = (line) => picks[line.dataset.line] ?? line.dataset.advised;

  function drawAlike(screen) {
    if (screen.classList.contains("round")) return drawRound(screen);
    const ids = leftOn(screen.dataset.group);
    let differs = 0;
    for (const line of $$("li[data-line]", screen)) {
      line.hidden = !ids.includes(line.dataset.line);
      const changed = picked(line) !== line.dataset.advised;
      if (changed && !line.hidden) differs += 1;
      for (const one of $$(".pick", line)) {
        one.setAttribute("aria-pressed", String(one.dataset.option === picked(line)));
        one.classList.toggle("changed", changed);
      }
    }
    write($(".count", screen), ids.length ? `${ids.length} similar ${ids.length === 1 ? "question" : "questions"}.` : "Nothing is left here.");
    const lines = $$("li[data-line]", screen)
      .filter((line) => !line.hidden)
      .map((line) => {
        const one = $$(".pick", line).find((pick) => pick.dataset.option === picked(line));
        const whose = line.dataset.line in picks ? "Your pick." : "The advice.";
        return { name: `${numberOf(line.dataset.line)} ${line.dataset.short}`, text: `${one.dataset.said}. ${whose}` };
      });
    drawWill($(".will", screen), "Send will say:", lines);
    $(".will", screen).hidden = !ids.length;
    write($(".differs", screen), differs ? `${differs} ${differs === 1 ? "differs" : "differ"} from the advice` : "");
    worded($(".sendall", screen), "sendall", String(ids.length));
  }

  function pick(one, screen) {
    picks[one.closest("li").dataset.line] = one.dataset.option;
    remember("crowley:picks", picks);
    drawAlike(screen);
  }

  function sendAll(screen) {
    const key = screen.dataset.group;
    const ids = leftOn(key);
    if (!ids.length) return;
    const order = orderOf(listed().groups).filter((row) => row === key || !ids.includes(row.slice(1)));
    for (const line of $$("li[data-line]", screen)) {
      const id = line.dataset.line;
      if (!ids.includes(id)) continue;
      const one = $$(".pick", line).find((pick) => pick.dataset.option === picked(line));
      hold(id, { kind: "option", option: one.dataset.option, said: one.dataset.said, why: "", words: "" });
    }
    send(ids, place === "inbox" ? following(order, key) : "", "option");
  }

  // ---- a round: a few questions on one screen -----------------------------------------------------

  const linesOf = (screen) => $$("li[data-line]", screen);
  const chosenOf = (line) => {
    const one = chosen[line.dataset.line];
    return one && one.to === line.dataset.to ? one : null;
  };
  const wayOf = (line, one) =>
    one && $$(".give", line).find((b) => b.dataset.kind === one.kind && (b.dataset.option ?? "") === one.option);

  // What Send will say of one question of a round; the answers come first, then what is put off, then what stays.
  function willSay(line) {
    const name = `${numberOf(line.dataset.line)} ${line.dataset.short}`;
    if (!answered(line)) return { name, text: "no answer yet, so it stays here.", stays: true, rank: 2 };
    const one = chosenOf(line);
    const way = wayOf(line, one);
    const words = fieldOf(line.dataset.line).value.trim();
    const quoted = words ? ` \u201c${words}\u201d` : "";
    if (one?.kind === "later") return { name, text: `later, so it is put off.${quoted}`, rank: 1 };
    if (one?.kind === "more") return { name, text: `more, so an agent finds out first.${quoted}`, rank: 1 };
    if (!way) return { name, text: `in your words:${quoted}`, rank: 0 };
    const needs = way.dataset.say && !words;
    const text = needs ? `${way.dataset.said}, which needs your words.` : `${way.dataset.said}.${quoted}`;
    const why = line.dataset.hard;
    const grave = why === undefined ? "" : `Hard to undo${why ? `: ${why}` : "."}`;
    return { name, text, grave, rank: 0 };
  }

  const answered = (line) => Boolean(chosenOf(line)) || written(line.dataset.line);
  const choose = (id, to, kind, option) => {
    if (kind) chosen[id] = { to, kind, option };
    else delete chosen[id];
    remember("crowley:round", chosen);
  };

  function drawRound(screen) {
    const ids = leftOn(screen.dataset.group);
    let count = 0;
    for (const line of linesOf(screen)) {
      const id = line.dataset.line;
      line.hidden = !ids.includes(id);
      if (!line.hidden && answered(line)) count += 1;
      // The words live in the field of the question's own screen, so drafts and Undo hold here as there.
      const box = $("textarea", line);
      if (document.activeElement !== box && box.value !== fieldOf(id).value) box.value = fieldOf(id).value;
      const one = chosenOf(line);
      for (const way of $$(".give", line)) {
        way.setAttribute("aria-pressed", String(way.dataset.kind === one?.kind && (way.dataset.option ?? "") === one.option));
      }
    }
    write($(".count", screen), ids.length ? `${ids.length} ${ids.length === 1 ? "question" : "questions"}.` : "Nothing is left here.");
    const lines = linesOf(screen)
      .filter((line) => !line.hidden)
      .map(willSay)
      .sort((a, b) => a.rank - b.rank);
    drawWill($(".will", screen), count ? "Send will say:" : "Nothing is answered yet.", lines);
    $(".will", screen).hidden = !ids.length;
    const send = $(".sendround", screen);
    send.disabled = !can("pick", count ? "picked" : "empty", "send");
    worded(send, "sendround", count ? String(count) : "");
  }

  // A second press takes the choice back.
  function toggle(way, screen) {
    const line = way.closest("li");
    const set = way.getAttribute("aria-pressed") !== "true";
    choose(line.dataset.line, line.dataset.to, set ? way.dataset.kind : "", way.dataset.option ?? "");
    $(".prompt", line).hidden = true;
    drawRound(screen);
  }

  function sendRound(screen) {
    const key = screen.dataset.group;
    const lines = linesOf(screen).filter((line) => leftOn(key).includes(line.dataset.line) && answered(line));
    if (!lines.length) return;
    const answers = lines.map((line) => {
      const id = line.dataset.line;
      const one = chosenOf(line);
      const way = wayOf(line, one);
      const words = fieldOf(id).value.trim();
      const { kind = "words", option = "", said = "in my words" } = way?.dataset ?? {};
      return { line, id, way, answer: { kind, option, said, why: "", words } };
    });
    // In the order of the lines above Send: the answers, then what is put off.
    answers.sort((a, b) => willSay(a.line).rank - willSay(b.line).rank);
    // An option that needs words is not sent without them, and then nothing is.
    const bare = answers.find(({ way, answer }) => way?.dataset.say && !answer.words);
    if (bare) {
      write($(".prompt", bare.line), `${bare.way.dataset.said}: ${bare.way.dataset.say}`);
      $("textarea", bare.line).focus();
      return;
    }
    const ids = answers.map(({ id }) => id);
    const order = orderOf(listed().groups).filter((row) => row === key || !ids.includes(row.slice(1)));
    for (const { id, answer } of answers) {
      hold(id, answer);
      choose(id);
    }
    const later = answers.every(({ answer }) => answer.kind === "later");
    send(ids, place === "inbox" ? following(order, key) : "", later ? "later" : "option");
  }

  const resting = new Map(); // the drafts about to be kept, by question
  let running = null;
  function flush() {
    running ??= (async () => {
      try {
        for (let ids = Object.keys(unsent); ids.length || queue.length; ids = Object.keys(unsent)) {
          for (const id of ids) {
            const sent = unsent[id];
            const { to, kind, option, words, why, about, said } = sent;
            const got = await post(id, "give", { to, kind, option, words, why, about });
            // Whatever the listener says to it, it has been heard: it is not sent a second time.
            if (got.status !== 200) {
              const short = shortOf(id);
              trouble = got.status === 409 ? `Not sent, it reads differently now: ${short}` : `Not sent: ${got.said.error ?? short}`;
              if (words && screenOf(id) && !fieldOf(id).value) fieldOf(id).value = words;
              else if (words) trouble += `. You wrote: ${words}`;
            } else {
              if (screenOf(id)) clear(id, sent);
              arrived(id, { kind, option, said, words });
            }
            if (unsent[id] === sent) delete unsent[id]; // else another press came meanwhile, and goes next
            remember(KEY, unsent);
          }
          await flushQueue();
        }
      } catch {
        online = false;
      } finally {
        running = null;
      }
      await poll();
    })();
    return running;
  }

  // Empties what has arrived, and nothing that was typed or marked since.
  function clear(id, { words, option }) {
    const field = fieldOf(id);
    if ((words ?? "").endsWith(field.value.trim())) field.value = "";
    if (marksOf(id) === (option ?? "")) setMarks(id);
    if (field.value) field.dispatchEvent(new Event("input", { bubbles: true }));
  }

  // What the listener would say of it now. Until it does, the question must not look open again.
  let changes = 0; // so that a status that was asked for before the last change is not believed
  function arrived(id, { kind, option, said, words }) {
    changes += 1;
    if (!status) return;
    status.given[id] = { kind, option, said, words };
    status.sights = status.sights.filter((one) => one !== id);
    if (kind === "later") return;
    const short = itemOf.get(id)?.short ?? "";
    const old = status.after.filter((one) => one.id !== id);
    status.after = [...old, { id, short, chose: said, words, state: "sent", heard: false, reply: null }];
  }

  // False where a session has read it, which leaves it sent.
  async function takeBack(id) {
    const was = given(id);
    const pressed = unsent[id] ?? was;
    const again = () => {
      // The choice stands on its round again, as before Send.
      if (inRound(id) && pressed && pressed.kind !== "words") choose(id, screenOf(id).dataset.to, pressed.kind, pressed.option ?? "");
    };
    const at = queue.findLastIndex((one) => one.id === id);
    if (at >= 0) {
      giveBack(id, queue.splice(at, 1)[0].words);
      remember("crowley:queue", queue);
      return true;
    }
    if (unsent[id]) {
      delete unsent[id];
      remember(KEY, unsent);
      again();
      return true;
    }
    const got = await post(id, "withdraw", {});
    if (got.status !== 204) return false;
    if (itemOf.get(id)?.piece) giveBack(id, was?.words);
    else if (itemOf.get(id)?.sight) {
      giveBack(id, was?.words);
      if (!marksOf(id) && !acceptedAll.has(id)) setMarks(id, was?.option);
      fieldOf(id).dispatchEvent(new Event("input", { bubbles: true }));
    } else if (was?.words && screenOf(id) && !fieldOf(id).value) fieldOf(id).value = was.words;
    // Seen at once; the listener says the same a moment later.
    changes += 1;
    delete status.given[id];
    status.after = status.after.filter((one) => one.id !== id);
    again();
    return true;
  }

  const held_ = (id) => Boolean(unsent[id] || given(id) || queue.some((one) => one.id === id));

  async function undo() {
    if (running) await running; // it is taken back where it has arrived
    const ids = last.filter(held_);
    if (!ids.length) return;
    let read = 0;
    try {
      for (const id of ids) if (!(await takeBack(id))) read += 1;
    } catch {
      online = false;
      draw();
      return;
    }
    if (read === ids.length) {
      trouble = "Too late to undo: a session has read it. Open it in the Outbox and say what you meant.";
      await poll();
      return;
    }
    last = [];
    trouble = read ? `${read} of ${ids.length} stay sent: a session has read them. The others are back.` : "";
    place = itemOf.get(ids[0])?.piece ? "reading" : "inbox";
    go(ALIKE.has(from) ? from : `q${ids[0]}`);
    await poll();
  }

  // Words after the answer. The field is emptied only when they have arrived.
  async function add(said) {
    try {
      const got = await post(said.id, "give", said);
      trouble = got.status === 200 ? "" : (got.said.error ?? "That was not taken.");
      await poll();
      return got.status === 200;
    } catch {
      online = false;
      draw();
      return false;
    }
  }

  // ---- drawing what is known ---------------------------------------------------------------------

  const entries = new Map();
  function draw() {
    const groups = drawList();
    for (const now of status?.after ?? []) {
      if (!entries.has(now.id)) {
        entries.set(now.id, entry(now, add));
        $("#after").append(entries.get(now.id));
      }
      entries.get(now.id).draw(now);
    }
    for (const [id, li] of entries) li.hidden = `a${id}` !== open;
    for (const screen of screens) {
      if (screen.hidden) continue;
      const id = screen.dataset.id;
      const sent = unsent[id] ?? given(id);
      const line = $(".now", screen);
      drawForm(screen);
      if (itemOf.get(id)?.piece) drawPiece(screen, id);
      else if (screen.classList.contains("question")) drawHeld(screen, id);
      // On a shown thing the words go with a button, so both are said; a question's words stand for themselves.
      const both = itemOf.get(id)?.sight && sent?.kind !== "words";
      const what = both ? [sent?.said, sent?.words].filter(Boolean).join(": ") : sent?.words || sent?.said;
      if (line) line.textContent = sent ? `${plain("given")}: ${what}` : gone(id) ? "This is decided, or it was withdrawn." : "";
      for (const one of $$(".choose", screen)) one.disabled = gone(id);
      const hears = $(".hears", screen);
      if (hears && status) {
        const there = status.waiting[deskOf(id)]?.includes(hears.parentElement.dataset.who);
        write(hears, there ? "\u{1f7e2} listening" : "");
      }
    }
    if (ALIKE.has(open)) drawAlike(likeScreen(open));
    drawLine();
    drawNews();
    drawFinished();
    const shows = (id) => (screenOf(id)?.dataset.shows ?? "") === (status.shows?.[id] ?? "");
    const added = Object.entries(status?.questions ?? {}).filter(([id, to]) => screenOf(id)?.dataset.to !== to || !shows(id));
    const seen = (status?.sights ?? []).filter((id) => !screenOf(id));
    const unread = Object.entries(status?.reading ?? {})
      .filter(([id, mark]) => itemOf.get(id)?.mark !== mark)
      .map(([id]) => id);
    const fresh = $("#list .fresh");
    const count = added.length + seen.length + unread.length;
    fresh.hidden = !count;
    worded(fresh, "new", `(${count})`);
    fresh.dataset.go = added[0]?.[0] ?? seen[0] ?? unread[0] ?? "";
    // Nothing is open while there is something to open: the first of the list opens by itself.
    if (!open && status && !NARROW.matches && groups.length) go(groups[0].rows[0].key, true);
    if (!open) {
      const soon = (status?.next ?? []).join("; ");
      write($("#coming"), soon && `${plain("soon")}: ${soon}`);
      $("#empty h1").textContent = !status ? "" : place === "inbox" ? "No more questions for now. New ones appear here." : "Nothing here.";
    }
  }

  function drawHeld(screen, id) {
    const stop = stopped(id);
    screen.classList.toggle("start", !stop);
    const [sign, , full] = WORDS[stop ? "row-stopped" : "row-start"];
    write($(".kind", screen), `${sign} ${full}`);
  }

  // ---- a piece of reading -------------------------------------------------------------------------

  // A piece by its number on the same desk: a way to it where it is on this page.
  function pieceLink(id, one) {
    const other = `${id.slice(0, id.lastIndexOf("/") + 1)}r-${one.number}`;
    const link = element(itemOf.has(other) ? "a" : "span", "wiki", /^\d+$/.test(one.number) ? `${one.number}. ${one.title}` : one.title);
    if (itemOf.has(other)) link.href = `#q${other}`;
    const li = element("li");
    li.append(link);
    if (one.how === "answers") li.append(element("small", "", " (follow-up)"));
    if (one.pending) li.append(element("small", "", " (not in the file yet)"));
    return li;
  }

  function drawPiece(screen, id) {
    const now = stateOf(id);
    if (!now) return;
    for (const one of $$(".markread", screen)) worded(one, now.read ? "markunread" : "markread");
    const waiting = queue.filter((one) => one.id === id).map((one) => ({ ...one, state: "unsent" }));
    const prompts = [...now.prompts, ...waiting];
    const drawn = JSON.stringify([prompts, now.links, now.back]);
    if (screen.dataset.drawn === drawn) return;
    screen.dataset.drawn = drawn;
    const section = (name, items) => [element("h2", "", plain(name)), items];
    const listOf = (ones) => {
      const list = element("ul");
      list.append(...ones.map((one) => pieceLink(id, one)));
      return list;
    };
    $(".links", screen).replaceChildren(
      ...(now.links.length ? section("linked", listOf(now.links)) : []),
      ...(now.back.length ? section("backlinks", listOf(now.back)) : []),
    );
    const sent = element("ol", "sent");
    for (const one of prompts) {
      const li = element("li");
      const head = element("p", "head");
      if (one.state) head.append(worded(element("span", "tag"), `state-${one.state}`), " ");
      head.append(element("small", "", one.day ?? ""), " ", element("span", "chose", one.said ?? ""));
      li.append(head);
      if (one.words) li.append(element("p", "words", one.words));
      if (one.understood) li.append(element("p", "understood", one.understood));
      sent.append(li);
    }
    $(".prompts", screen).replaceChildren(...(prompts.length ? section("asked", sent) : []));
  }

  async function markRead(screen) {
    const id = screen.dataset.id;
    const now = stateOf(id);
    if (!now) return;
    const read = !now.read;
    try {
      const got = await post(id, "mark", { read });
      if (got.status !== 204) return;
      changes += 1;
      now.read = read;
    } catch {
      online = false;
    }
    draw();
  }

  // Back to where they were: the last piece they had open, else the one that was opened last.
  function whereReading() {
    if (itemOf.get(spot.last)?.piece) return spot.last;
    const opened = Object.entries(status?.pieces ?? {}).filter(([id, now]) => now.opened_at && itemOf.has(id));
    return opened.sort(([, a], [, b]) => b.opened_at.localeCompare(a.opened_at))[0]?.[0] ?? "";
  }

  const openPiece = () => (open[0] === "q" && itemOf.get(open.slice(1))?.piece ? open.slice(1) : "");

  // ---- since you left ----------------------------------------------------------------------------

  // Where one press leads from a line: to what a session of that request asks or shows, else to its answer.
  function wayFrom(line) {
    if (line.go) return line.go;
    const { inbox } = places(ITEMS, unsent, status);
    return inbox.find((key) => key !== "news" && line.jobs?.includes(itemOf.get(key.slice(1))?.labels.session)) ?? "";
  }

  const clock = (at, how) => new Date(at * 1000).toLocaleString("en-GB", how);
  const HOUR = { hour: "2-digit", minute: "2-digit" };
  const midnight = (at) => new Date(at * 1000).setHours(0, 0, 0, 0);

  function lineNode(line) {
    const way = wayFrom(line);
    // Work that has asked something waits for the person, whatever its record says.
    const kind = way[0] === "q" && line.sign === "state-doing" ? "waits" : line.sign;
    const li = element("li", `kind-${kind}${line.new ? " new" : ""}`);
    li.append(element("time", "", line.at ? clock(line.at, HOUR) : ""));
    li.append(worded(element("span", "tag"), kind));
    const text = element("div");
    text.append(element("b", "", line.title));
    if (line.said && line.said !== "Done.") text.append(element("p", "", line.said));
    if (line.words) {
      const own = element("details");
      own.append(element("summary", "", "Your words"), element("p", "", line.words));
      text.append(own);
    }
    li.append(text);
    if (way) {
      const look = wordedButton("look", "open");
      look.dataset.go = way;
      li.append(look);
    }
    return li;
  }

  function drawNews() {
    const news = status?.news;
    const box = $("#news");
    if (!news || box.dataset.drawn === JSON.stringify([news.lines, news.seen])) return;
    box.dataset.drawn = JSON.stringify([news.lines, news.seen]);
    const done = news.lines.filter((line) => line.new && ["state-done", "carried"].includes(line.sign)).length;
    $(".when", box).textContent = `You left ${clock(news.from, { weekday: "long", ...HOUR })}. ${done} done since.`;
    const parts = new Map();
    // One mark where they left says more than a mark on every line that came after.
    const left = news.lines.findIndex((line) => !line.new);
    for (const [i, line] of news.lines.entries()) {
      const days = Math.round((midnight(news.to) - midnight(line.at)) / 86400000);
      const day = ["Today", "Yesterday"][days] ?? clock(line.at, { weekday: "long", day: "numeric", month: "long" });
      const name = `${day}, ${partOf(new Date(line.at * 1000).getHours())}`;
      const here = i === left && i ? [element("li", "here", `You left here, ${clock(news.from, { weekday: "long", ...HOUR })}`)] : [];
      parts.set(name, [...(parts.get(name) ?? []), ...here, lineNode(line)]);
    }
    $(".times", box).replaceChildren(
      ...[...parts].flatMap(([name, lines]) => {
        const list = element("ul", "lines");
        list.append(...lines);
        return [element("h2", "", name), list];
      }),
    );
    $(".seen", box).hidden = news.seen;
  }

  async function seen() {
    const next = following(orderOf(listed().groups), "news");
    try {
      await post("", "seen", {});
      changes += 1;
      status.news = { ...status.news, seen: true };
      $("#news .seen").hidden = true;
    } catch {
      online = false;
    }
    go(next);
    poll();
  }

  // ---- finished plans ------------------------------------------------------------------------------

  function finishedNode(line) {
    const li = element("li", `kind-state-done${line.new ? " new" : ""}`);
    const day = new Date(`${line.day}T12:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    li.append(element("time", "", day));
    const ended = line.how.split(" ")[0];
    const state = line.asked === "sent" ? "asked-back" : line.asked === "done" ? "reopened" : ended;
    li.append(worded(element("span", "tag"), state));
    const text = element("div");
    text.append(element("b", "", line.title));
    li.append(text);
    if (line.asked !== "done") {
      const press = wordedButton(line.asked ? "unreopen" : "reopen", line.asked ? "undo" : "reopen");
      press.dataset.id = line.id;
      li.append(press);
    }
    return li;
  }

  function drawFinished() {
    const found = status?.finished;
    const box = $("#finished");
    if (!found || box.dataset.drawn === JSON.stringify(found)) return;
    box.dataset.drawn = JSON.stringify(found);
    write($(".when", box), "They stay finished unless you reopen one.");
    const repos = new Map();
    for (const line of found.lines) repos.set(line.repo, [...(repos.get(line.repo) ?? []), line]);
    $(".times", box).replaceChildren(
      ...[...repos].flatMap(([repo, lines]) => {
        const list = element("ul", "lines");
        list.append(...lines.map(finishedNode));
        return [element("h2", "", repo), list];
      }),
    );
    $(".accept", box).hidden = !found.new;
  }

  async function reopen(one, what) {
    try {
      await post(one.dataset.id, what, {});
      changes += 1;
    } catch {
      online = false;
    }
    poll();
  }

  async function accept() {
    const next = following(orderOf(listed().groups), "finished");
    try {
      await post("", "accept", { ids: status.finished.lines.map((line) => line.id) });
      changes += 1;
      status.finished = { lines: status.finished.lines.map((line) => ({ ...line, new: false })), new: 0 };
    } catch {
      online = false;
    }
    go(next);
    poll();
  }

  function drawLine() {
    const held = Object.keys(unsent).length + queue.length;
    const away = Object.values(status?.away ?? {});
    let line = "";
    if (!online) line = `Crowley is not running. ${held ? `${held} kept in this browser, and sent` : "What you answer is kept in this browser, and sent"} when he is back.`;
    else if (away.length && Math.min(...away) > AWAY) line = "No session is waiting right now. Everything is kept, and read when one is back.";
    write($("main > .away"), line);
    $("main > .away").classList.toggle("quiet", online);

    const said = trouble || (last.length ? `${plain("went")}: ${went}` : "");
    $("#went").hidden = !said;
    $("#went").classList.toggle("trouble", Boolean(trouble));
    $("#went .said").textContent = said;
    // Of many, the others can still be taken back where one of them met trouble.
    $("#went .undo").hidden = (Boolean(trouble) && last.length < 2) || !last.some(held_);
  }

  // Crowley starts anew after an update, and a page of the old one would not know the new one's ways. What is
  // typed comes back with the page, but nobody is interrupted in the middle of a sentence or of a source.
  let made = status?.who ?? "";
  function renewed() {
    made ||= status.who;
    const busy = $("dialog[open]") || (document.activeElement?.matches("textarea") && document.activeElement.value);
    if (made === status.who || busy) return false;
    location.reload();
    return true;
  }

  let timer = 0;
  async function poll() {
    clearTimeout(timer);
    try {
      const known = changes;
      const got = await fetch("/status");
      if (!got.ok) throw new Error(String(got.status));
      const said = await got.json();
      if (known === changes) status = said;
      online = true;
      if (renewed()) return;
      if (Object.keys(unsent).length || queue.length) flush();
    } catch {
      online = false;
    }
    draw();
    clearTimeout(timer);
    timer = setTimeout(poll, document.hidden ? 15000 : 2000);
  }

  // ---- what is open ------------------------------------------------------------------------------

  function film(img, control) {
    const moves = control.dataset.moves === "yes";
    if (!img.dataset.still) img.dataset.still = img.getAttribute("src");
    img.src = moves ? img.dataset.still : img.dataset.moving;
    control.dataset.moves = moves ? "" : "yes";
    worded(control, moves ? "play" : "stop");
  }
  function hear(sound) {
    if (!sound.paused) return sound.pause();
    if (sound.dataset.src) {
      sound.src = sound.dataset.src;
      sound.removeAttribute("data-src");
    }
    return sound.play().catch(() => {
      trouble = "This view cannot play it. The path of the file is under Details.";
      draw();
    });
  }
  // The button says what a press on it does, however the sound was started or ended.
  for (const change of ["play", "pause"]) {
    document.addEventListener(
      change,
      ({ target }) => {
        const one = target instanceof HTMLAudioElement && $(".hear", target.parentElement);
        if (one) worded(one, target.paused ? "hear" : "hush");
      },
      true,
    );
  }

  // A film behind a button was taken for a picture, so it plays by itself, unless the system asks for rest.
  const rest = window.matchMedia("(prefers-reduced-motion: reduce)");

  function loadPictures(screen) {
    for (const img of $$("img[data-src], audio[data-src]", screen)) {
      if (img.closest("[data-view][hidden]")) continue;
      img.src = img.dataset.src;
      img.removeAttribute("data-src");
      if (img.dataset.moving && !rest.matches) film(img, $(".play", img.closest("figure")));
    }
  }

  // At once and not by way of `hashchange`, which comes a moment later: whoever presses fast would answer the
  // question before a second time. `quietly`: the page opened it, so the way back does not lead through it.
  function go(key, quietly = false) {
    const hash = key ? `#${key}` : "#";
    if (quietly) window.history.replaceState(null, "", hash);
    else if (location.hash !== hash && (key || location.hash)) window.history.pushState(null, "", hash);
    show();
  }

  function show() {
    let key = decodeURIComponent(location.hash.slice(1));
    // An address from before there was one page names a question of its desk by the number alone.
    if (/^q[^/]+$/.test(key) && HERE) key = `q${HERE}/${key.slice(1)}`;
    const id = key.slice(1);
    const screen = key[0] === "q" ? screenOf(id) : null;
    const like = ALIKE.has(key) ? likeScreen(key) : null;
    const whole = key === "news" || key === "finished";
    open = screen || like || (key[0] === "a" && id) || whole ? key : "";
    if (like) place = "inbox";
    else if (open && status) {
      const found = Object.entries(places(ITEMS, unsent, status)).find(([, keys]) => keys.includes(open));
      if (found) [place] = found;
    }
    for (const other of screens) unask(other);
    const shown = screen ?? like ?? (key[0] === "a" && id ? $("#entry") : (whole && $(`#${key}`)) || $("#empty"));
    for (const other of $$("main > section")) other.hidden = other !== shown;
    for (const sound of $$("audio")) if (!shown.contains(sound)) sound.pause();
    document.body.classList.toggle("opened", Boolean(open));
    const piece = screen && itemOf.get(id)?.piece ? itemOf.get(id) : null;
    if (piece) {
      spot.last = id;
      keepSpot();
      const now = stateOf(id);
      // Opening says that it is started, and nothing more: "read" is theirs to say.
      if (!LOOKING && !now?.opened) {
        if (now) Object.assign(now, { opened: true, opened_at: new Date().toISOString() });
        post(id, "read", {}).catch(() => (online = false));
      }
    }
    if (screen || like) loadPictures(shown);
    if (screen) {
      const order = orderOf(listed().groups);
      const next = screenOf(following(order, open).slice(1));
      if (next) loadPictures(next);
    }
    window.scrollTo(0, 0);
    if (like) drawAlike(like);
    if (open) $("h1, a.q", shown)?.focus({ preventScroll: true });
    draw();
    fit(shown);
    $$("textarea", shown).forEach(grow);
    if (piece) window.scrollTo(0, spot.at[id] ?? 0);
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
    // What is compared is judged by a few points of it, so a small pair gets a line of its own.
    for (const pair of $$(".compare > div", screen)) enlargeAll(pair, pair.parentElement.clientWidth / 2 - 16);
    for (const row of $$(".full tr", screen)) {
      enlargeAll(row, (row.closest(".wide").clientWidth * 0.85) / Math.max(1, row.cells.length - 1) - 16);
    }
  }

  // All pictures of one line by the same number, or they could not be compared.
  function enlargeAll(line, width) {
    const imgs = $$(".zoom > img[width]", line).filter((img) => !img.closest("[data-view][hidden]"));
    if (!imgs.length) return;
    const own = {
      width: Math.max(...imgs.map((img) => Number(img.getAttribute("width")))),
      height: Math.max(...imgs.map((img) => Number(img.getAttribute("height")))),
    };
    const times = timesOf(own, { width, height: window.innerHeight * 0.7 });
    line.classList.toggle("large", times > 1);
    for (const img of imgs) img.style.width = times > 1 ? `${times * Number(img.getAttribute("width"))}px` : "";
  }

  function step(by) {
    const order = orderOf(listed().groups);
    const to = order[order.indexOf(open) + by];
    if (to) go(to);
  }

  // ---- answering ---------------------------------------------------------------------------------

  function answer(screen, one) {
    const id = screen.dataset.id;
    if (gone(id)) return;
    const words = fieldOf(id).value.trim();
    if (one?.dataset.say && !words) {
      askForWords(screen, one);
      return;
    }
    // What can hardly be undone is not sent by a slip of the hand.
    if ("hard" in screen.dataset && one?.dataset.kind === "option" && !one.classList.contains("sure")) {
      unask(screen);
      one.dataset.was = one.innerHTML;
      one.classList.add("sure");
      delete one.dataset.worded;
      worded(one, "sure");
      return;
    }
    const { kind = "words", option = "", said = "in my words", why = "" } = one?.dataset ?? {};
    unask(screen);
    give(id, { kind, option, said, why, words });
  }

  // An option that needs words: say what to write, put the cursor there and show what to read.
  function askForWords(screen, one) {
    unask(screen);
    screen.dataset.pending = one.dataset.option;
    one.classList.add("pending");
    const prompt = $(".prompt", screen);
    write(prompt, `${one.dataset.said}: ${one.dataset.say}`);
    drawForm(screen);
    fieldOf(screen.dataset.id).focus({ preventScroll: true });
    prompt.scrollIntoView({ block: "opens" in one.dataset ? "start" : "center" });
  }

  function unask(screen) {
    delete screen.dataset.pending;
    for (const one of $$(".pending", screen)) one.classList.remove("pending");
    for (const one of $$(".sure", screen)) {
      one.classList.remove("sure");
      one.innerHTML = one.dataset.was;
    }
    if ($(".prompt", screen)) $(".prompt", screen).hidden = true;
  }

  const toDetails = (screen) => $(".full", screen)?.scrollIntoView({ block: "start" });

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

  // Words alone, or Fine or Wrong with what is typed and marked. Wrong says what, and so does a bare Send.
  function sendSight(screen, kind) {
    const id = screen.dataset.id;
    const words = fieldOf(id).value.trim();
    const option = marksOf(id);
    if (kind !== "fine" && !words && !option) {
      fieldOf(id).focus();
      return;
    }
    unask(screen);
    const button = kind === "words" ? null : $(kind === "fine" ? "button.fine" : "button.bad", screen);
    const said = button?.dataset.said ?? (kind === "words" ? "in your own words" : kind);
    give(id, { kind, option, said, why: "", words });
  }

  // Wrong with nothing said yet: it waits for the words, and Send then sends them as Wrong.
  function wrong(one, screen) {
    const id = screen.dataset.id;
    if (fieldOf(id).value.trim() || marksOf(id)) return sendSight(screen, "wrong");
    screen.dataset.pending = "wrong";
    one.classList.add("pending");
    write($(".prompt", screen), `${one.textContent.trim()}: say what, then Send`);
    drawForm(screen);
    fieldOf(id).focus();
  }

  // A second press on a mark takes it back, and the other one of the same part with it.
  function mark(one, screen) {
    const set = one.getAttribute("aria-pressed") !== "true";
    for (const other of $$(".mark", one.parentElement)) other.setAttribute("aria-pressed", String(set && other === one));
    fieldOf(screen.dataset.id).dispatchEvent(new Event("input", { bubbles: true }));
  }

  const presses = {
    choose: (one, screen) => answer(screen, one),
    place: (one) => {
      ({ place } = one.dataset);
      open = "";
      const back = place === "reading" ? whereReading() : "";
      go(back && `q${back}`);
    },
    markread: (_one, screen) => markRead(screen),
    tolist: () => go(""),
    undo: () => undo(),
    seen: () => seen(),
    accept: () => accept(),
    reopen: (one) => reopen(one, "reopen"),
    unreopen: (one) => reopen(one, "withdraw"),
    look: (one) => go(one.dataset.go),
    fresh: (one) => {
      // Straight to the first of them; what is typed is kept as a draft.
      window.history.replaceState(null, "", one.dataset.go ? `#q${one.dataset.go}` : "#");
      location.reload();
    },
    view: (one, screen) => {
      for (const other of $$(".view", screen)) other.setAttribute("aria-pressed", String(other === one));
      for (const view of $$("[data-view]", screen)) view.hidden = view.dataset.view !== one.dataset.show;
      for (const sound of $$("[data-view][hidden] audio", screen)) sound.pause();
      loadPictures(screen);
      fit(screen);
    },
    zoom: (one) => enlarge(one),
    play: (one) => film($("img", one.parentElement), one),
    hear: (one) => hear($("audio", one.parentElement)),
    close: (one) => one.closest("dialog").close(),
    pick: (one, screen) => pick(one, screen),
    sendall: (_one, screen) => sendAll(screen),
    give: (one, screen) => toggle(one, screen),
    sendround: (_one, screen) => sendRound(screen),
    fine: (_one, screen) => sendSight(screen, "fine"),
    bad: (one, screen) => wrong(one, screen),
    mark: (one, screen) => mark(one, screen),
  };
  document.addEventListener("click", (event) => {
    const one = event.target.closest("button");
    const name = [...(one?.classList ?? [])].find((known) => Object.hasOwn(presses, known));
    if (name) presses[name](one, one.closest("main > section"));
  });
  // A page behind the question opens over it, so that what is typed stays; with Ctrl it gets a tab.
  document.addEventListener("click", async (event) => {
    const link = event.target.closest("a.source");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    const box = $("#behind");
    try {
      const got = await fetch(link.href);
      if (!got.ok) throw new Error(String(got.status));
      const page = new DOMParser().parseFromString(await got.text(), "text/html");
      $("article", box).replaceChildren(...$("article", page).childNodes);
    } catch {
      $("article", box).textContent = "This page is not there any more.";
    }
    const where = link.classList.contains("whole-page") ? link.getAttribute("href") : "";
    box.dataset.spot = "";
    box.showModal();
    box.scrollTop = 0;
    if (!where) return;
    // Only when the pictures have their size is the page as long as it was.
    await Promise.allSettled($$("img", box).map((img) => img.decode()));
    box.scrollTop = spot.long[where] ?? 0;
    box.dataset.spot = where;
  });
  $("#behind").addEventListener("scroll", ({ target }) => {
    if (!target.dataset.spot || !target.open) return;
    spot.long[target.dataset.spot] = target.scrollTop;
    keepSpot();
  });
  window.addEventListener("scroll", () => {
    const id = openPiece();
    if (!id) return;
    spot.at[id] = window.scrollY;
    keepSpot();
  });
  window.history.scrollRestoration = "manual"; // the browser's own would fight the kept places
  $("#big img").addEventListener("click", () => $("#big").close());
  $("#find").addEventListener("input", () => draw());
  $("#axis").value = axis;
  $("#axis").addEventListener("change", (event) => {
    axis = event.target.value;
    remember("crowley:axis", axis);
    draw();
  });

  document.addEventListener("submit", (event) => {
    event.preventDefault();
    const screen = event.target.closest("section[data-id]");
    if (screen && event.target.matches("form.link")) {
      const list = $("select", event.target);
      if (!list.value) return;
      tell(screen.dataset.id, { kind: "link", option: list.value, said: `link to reading ${list.value}`, words: "" });
      list.value = "";
      return;
    }
    if (screen?.classList.contains("sight")) {
      if ($(".will", screen)) sendPieces(screen, Boolean(event.submitter));
      else sendSight(screen, screen.dataset.pending ?? "words");
      return;
    }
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
    const line = box.closest("section.round li[data-line]");
    if (line) {
      const own = fieldOf(line.dataset.line);
      own.value = box.value;
      own.dispatchEvent(new Event("input", { bubbles: true }));
      $(".prompt", line).hidden = true;
      drawRound(box.closest("section"));
      return;
    }
    const screen = box.closest("section.question, section.piece, section.sight");
    const id = screen?.dataset.id;
    if (!id) return;
    drawForm(screen);
    clearTimeout(resting.get(id));
    const keep = () => post(id, "draft", { words: box.value, option: marksOf(id) }).catch(() => (online = false));
    resting.set(id, setTimeout(keep, 700));
  });

  document.addEventListener("keydown", (event) => {
    // Enter is a new paragraph in a field; with Ctrl it sends.
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && event.target.matches("textarea")) {
      event.preventDefault();
      const round = event.target.closest("section.round");
      if (round) sendRound(round);
      else event.target.form?.requestSubmit();
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey || $("dialog[open]")) return;
    const screen = open[0] === "q" ? screenOf(open.slice(1)) : null;
    const asked = screen?.classList.contains("question");
    // A press that waits for words, or for a second press, is taken back wherever the cursor is.
    if (event.key === "Escape") {
      if (screen) {
        unask(screen);
        drawForm(screen);
      }
      for (const prompt of $$("section.round:not([hidden]) .prompt")) prompt.hidden = true;
    }
    if (event.target.matches("textarea, select, input")) {
      if (event.key === "Escape") event.target.blur();
      return;
    }
    const key = event.key.toLowerCase();
    if (key === "u" && !$("#went .undo").hidden) undo();
    else if (key === "arrowleft") step(-1);
    else if (key === "arrowright") step(1);
    else if (key === "m" && asked) toDetails(screen);
    else if (asked && !event.repeat) {
      const kinds = { n: "later", 0: "none" };
      const one = key in kinds ? $(`.choose[data-kind="${kinds[key]}"]`, screen) : $$("article .choose", screen)[Number(key) - 1];
      if (!one) return;
      event.preventDefault();
      answer(screen, one);
    }
  });

  for (const [id, draft] of Object.entries(drafts)) {
    if (screenOf(id) && !fieldOf(id).value) fieldOf(id).value = draft.words ?? "";
    if (screenOf(id)) setMarks(id, draft.option);
  }
  document.addEventListener("visibilitychange", () => !document.hidden && poll());
  window.addEventListener("hashchange", show);
  window.addEventListener("resize", () => fit($("main > section:not([hidden])")));
  fromTheOldPage();
  show();
  poll();
}

// One answer and what became of it. Made once and then changed in place, so nothing flickers, scrolls
// or loses the cursor when an agent says something new.
function entry(first, add) {
  const id = first.id;
  const number = id.slice(id.lastIndexOf("/") + 1);
  const desk = id.slice(0, id.lastIndexOf("/") + 1);
  const li = element("li", "after");
  const link = element("a", "q");
  link.href = number.startsWith("p-") ? "#finished" : `#q${id}`;
  const called = number.startsWith("r-") ? `Reading ${number.slice(2)}` : number.startsWith("p-") ? "Plan" : number;
  link.append(element("b", "number", called), " ", document.createTextNode(first.short));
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
    const show = now.heard && says?.show ? `/${desk}result?id=${encodeURIComponent(number)}&at=${encodeURIComponent(says.at)}` : "";
    if (shown.dataset.show !== show) {
      shown.dataset.show = show;
      shown.replaceChildren();
      if (show) {
        const open = worded(element("a"), "result");
        open.href = show;
        open.target = "_blank";
        open.rel = "noopener";
        const picture = element("img");
        picture.alt = `The result for ${number}`;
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
