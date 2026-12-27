// What the page works out, and nothing that touches it: no document, no network, no clock. Whatever draws
// Crowley's questions can load this file as it is; desk.js is the browser's.
"use strict";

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

// How far the answers are, in one line. `plain` gives a label as text.
function headline(all, plain) {
  const count = (state) => all.filter((entry) => entry.state === state).length;
  const under = ["question", "sent", "read", "doing", "done"]
    .filter(count)
    .map((state) => `${plain(`state-${state}`)} ${count(state)}`)
    .join(" \u00b7 ");
  return { under, questions: count("question") };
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

// Whether a question needs nothing of the person now. `answers` were given here and may not be sent yet;
// `status` is what the listener said last, or null before that.
function isAnswered(id, answers, status) {
  if (answers[id]) return true;
  return Boolean(status) && Boolean(status.given[id] || !(id in status.questions) || status.later.includes(id));
}

// The next open question of the same subject, round to its start. `questions` is [{id, set}].
function nextIn(questions, from, isDone) {
  const { set } = questions.find(({ id }) => id === from);
  const same = questions.filter((one) => one.set === set).map(({ id }) => id);
  const at = same.indexOf(from) + 1;
  return [...same.slice(at), ...same.slice(0, at)].find((id) => id !== from && !isDone(id));
}

if (typeof module !== "undefined") {
  module.exports = { groundOf, headline, onward, messageLine, lineOf, isAnswered, nextIn };
}
