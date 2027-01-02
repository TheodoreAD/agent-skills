// What the page works out, and nothing that touches it: no document, no network, no clock. Whatever draws
// Crowley's questions can load this file as it is; desk.js is the browser's.
"use strict";

// The rule of desk_ground.py, for every picture that it could not look into: from which brightness a point
// is light, and from which share of such points the whole picture is. A clear point shows the dark page.
const LIGHT = 200;
const MOST_LIGHT = 0.25;
const PAGE = 19;

function groundOf(points) {
  let light = 0;
  for (let i = 0; i < points.length; i += 4) {
    const solid = points[i + 3] / 255;
    const bright = 0.299 * points[i] + 0.587 * points[i + 1] + 0.114 * points[i + 2];
    if (bright * solid + PAGE * (1 - solid) >= LIGHT) light += 1;
  }
  return light / (points.length / 4) < MOST_LIGHT ? "dark" : "light";
}

// Whether somebody only looks: a browser that a program drives or that has no window, or `?look` in the
// address. The person reads in neither.
function looking(search, browser) {
  return /[?&]look(?![^=&])/.test(search) || Boolean(browser.webdriver) || /Headless/.test(browser.userAgent);
}

// The two statecharts of a form: a row is a state, and each press in it leads to another. What leads to
// "sent" sends. `one`: a press is the answer (a question, a shown thing of one piece, words on a piece of
// reading). `pick`: presses only pick, and one button sends (several pieces, a round, similar questions).
const CHARTS = {
  one: {
    open: { option: "sent", hard: "again", wordy: "needs", type: "typed" },
    typed: { option: "sent", send: "sent", hard: "again", clear: "open" },
    again: { same: "sent", escape: "open" },
    needs: { send: "sent", escape: "open" },
    sent: { undo: "open", taken: "read" },
    read: {},
  },
  pick: {
    empty: { pick: "picked", type: "picked", all: "sent" },
    picked: { pick: "picked", unpick: "empty", send: "sent", bare: "needs" },
    needs: { type: "picked", escape: "picked" },
    sent: { undo: "picked", taken: "read" },
    read: {},
  },
};

// Whether a state has a press: which button shows is read from the chart.
const can = (chart, state, press) => Object.hasOwn(CHARTS[chart][state], press);

// One of his lines, never the one before. `chance` is between 0 and 1.
function lineOf(lines, before, chance) {
  const fresh = (lines ?? []).filter((line) => line !== before);
  return fresh[Math.floor(chance * fresh.length)] ?? "";
}

// Where everything stands: the ids of the five places, each in the order of `items`. An answer that is
// known by its receipt stands there as an entry, "a" before its id, because its question may be gone.
// A piece of reading stands in Reading whatever was said on it: it stays. So does a shown thing that is only
// to read, so that the Inbox holds what has to be decided.
// `unsent` was pressed here and has not arrived yet; `status` is what the listener said last, or null.
function places(items, unsent, status) {
  const inbox = [];
  const outbox = [];
  const later = [];
  const archive = [];
  const reading = [];
  if (status?.news) (status.news.seen ? archive : inbox).push("news");
  if (status?.finished) (status.finished.new ? inbox : archive).push("finished");
  for (const entry of status?.after ?? []) {
    const place = entry.state === "question" ? inbox : entry.state === "done" ? archive : outbox;
    place.push(`a${entry.id}`);
  }
  for (const { id, sight, piece, kind } of items) {
    if (piece || kind === "read") reading.push(`q${id}`);
    else if (unsent[id]) (unsent[id].kind === "later" ? later : outbox).push(`q${id}`);
    else if (!status) inbox.push(`q${id}`);
    else if (sight) {
      if (status.sights.includes(id)) inbox.push(`q${id}`);
    } else if (status.given[id]) {
      if (status.given[id].kind === "later") later.push(`q${id}`);
    } else if (status.later.includes(id)) later.push(`q${id}`);
    else if (id in status.questions) inbox.push(`q${id}`);
  }
  return { inbox, outbox, later, archive, reading };
}

// Which questions of a screen for like ones can still be answered there: those that wait, and about which
// the person has written nothing of their own.
function members(inbox, ids, written) {
  return ids.filter((id) => inbox.includes(`q${id}`) && !written(id));
}

// The inbox with each screen for several questions before the first of its own, while two or more are left.
// `screens` is [{key, ids, round}]. A round keeps a question that has words: its field is on that screen.
function gathered(inbox, screens, written) {
  const out = [...inbox];
  for (const { key, ids, round } of screens) {
    const left = members(inbox, ids, round ? () => false : written);
    // Before whichever of them the list has first, which need not be the lowest number.
    if (left.length > 1) out.splice(Math.min(...left.map((id) => out.indexOf(`q${id}`))), 0, key);
  }
  return out;
}

// The rows of one place under their headings: what needs the person first, then by one label. A row without
// that label stands last. In the Inbox a row has a kind, which goes before any label: what holds work up,
// what begins once they answer, what is kept unless they say otherwise; within a kind, the rows of one label
// stay together. `rows` is [{key, first, fresh, blocks, kind, labels}].
function grouped(rows, axis) {
  const heads = [
    { title: "", rows: rows.filter((row) => row.first) },
    { title: "unread", rows: rows.filter((row) => !row.first && row.fresh) },
    ...["stopped", "start", "keep"].map((kind) => {
      const of = (row) => (row.blocks ? "stopped" : row.kind);
      const own = rows.filter((row) => !row.first && !row.fresh && of(row) === kind);
      const seen = [...new Set(own.map((row) => row.labels[axis] || ""))];
      const at = (row) => seen.indexOf(row.labels[axis] || "");
      return { title: `head-${kind}`, rows: own.sort((a, b) => at(a) - at(b)) };
    }),
  ];
  const named = new Map();
  for (const row of rows) {
    if (row.first || row.fresh || row.blocks || row.kind || row.loose || row.done) continue;
    const title = row.labels[axis] || "";
    if (!named.has(title)) named.set(title, []);
    named.get(title).push(row);
  }
  const bare = named.get("");
  named.delete("");
  const groups = [...named].map(([title, own]) => ({ title, rows: own, label: true }));
  if (bare) groups.push({ title: "none", rows: bare });
  groups.push({ title: "state-loose", rows: rows.filter((row) => row.loose) });
  groups.push({ title: "head-done", rows: rows.filter((row) => row.done) });
  return [...heads, ...groups].filter((group) => group.rows.length);
}

// What opens after `from`: the next one in the list as it stands, round to its start; "" when it was the last.
function following(order, from) {
  const at = order.indexOf(from);
  const rest = at < 0 ? order : [...order.slice(at + 1), ...order.slice(0, at)];
  return rest[0] ?? "";
}

// How many times its own size a small picture is drawn: whole numbers alone keep its points sharp. 1 for one
// that fills the room by itself.
function timesOf(own, room) {
  return Math.max(1, Math.floor(Math.min(room.width / own.width, room.height / own.height)));
}

// The part of a day, for a timeline: what came of the night is read as one piece.
const partOf = (hour) => ["night", "morning", "afternoon", "evening"][Math.floor(hour / 6)];

if (typeof module !== "undefined") {
  module.exports = { CHARTS, can, groundOf, looking, lineOf, places, members, gathered, grouped, following, timesOf, partOf };
}
