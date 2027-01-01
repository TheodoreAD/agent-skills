---
description: "What VS Code and PyCharm did with agents in 2026, how they ask, approve and show what waits, and what their dark themes are; compared with Crowley."
created: 2027-01-01
---

# What VS Code and PyCharm did in 2026

## In short

Both now have the thing Crowley is: one list of what runs and what waits for you, and a card to
answer on.

- **VS Code has an inbox for agents** (experimental): needs attention on top, then working, ready to
  merge, on hold, done, with Snooze, Dismiss and Undo.
- **A question asked in plain text no longer gets lost**: a small model reads the last message of a
  finished session and flags it as waiting for you.
- **Their question cards look like Crowley's**, but are smaller: numbered options answered by a key,
  a recommended one, free text, one question at a time.
- **A command to approve carries its risk**: Safe, Caution or Review carefully, with one sentence
  saying what it does.
- **VS Code's dark theme is much quieter than Crowley**: near-black ground, grey text, borders you
  barely see. PyCharm's is close to it, with brighter text.

![VS Code's question card: four numbered options, free text, "1/4"](pictures/vscode-ask-questions.png)

![VS Code's risk line under a command that asks to be allowed](pictures/vscode-risk-badge.webp)

## What to take into Crowley

Nothing here is built. Each is a candidate, in the order I would ask about them.

- **A question in plain text counts as waiting.** Sessions end a turn with "shall I?" and no record.
  VS Code catches this with a model
  ([1.150](https://github.com/microsoft/vscode-docs/blob/main/release-notes/v1_150.md)); Crowley
  sees only records and shown things.
- **The person's own priorities as a plain file.** VS Code reads `~/.copilot/inbox.md`, a heading
  for each priority, and lists matching sessions first (1.150).
- **Snooze and "acknowledged".** Their Acknowledged section takes a thing out of the inbox without
  closing it, and new activity brings it back (1.147). Crowley has Later.
- **After an answer, open the next one** (1.148). It is a setting there, off for screen readers.
- **One line of consequence on each risky thing**, in three levels with a colour and a word (1.120).
  Crowley says "Reversible", which is a neighbour of this and not the same.
- **The person's words widen or narrow what is allowed**: their reviewer counts your earlier answers
  and refusals when it approves a later call (1.147).

## What VS Code added

All 44 releases of 2026 (1.108 to 1.151) are in the research library with their pictures; videos
were not fetched. I read every release's headings and, in full, the sections on asking, approving,
sessions, attention and themes. Releases are monthly up to 1.110 and weekly from 1.111 in March.
Where a release note calls a feature experimental or preview, so does this.

### Asking and deciding

- **Ask Questions**: the agent asks with single or multiple choice, free text and a recommended
  answer. Type the number; Escape skips (1.109). A steering message can be sent without answering
  first (1.110).
- **Plan first**: a Plan agent that asks before it plans (1.109). The plan is edited and commented
  on inline before it runs (1.120).
- **Steer, queue or stop** a message sent while the agent works (1.109). A side question with `/btw`
  does not interrupt it (1.132). **Send Later** and several saved drafts (1.147).

### Approving

- **Levels for each session**: Default Approvals, Bypass Approvals, Autopilot (1.111); Autopilot
  also answers the agent's own questions. It became the default in 1.124.
- **Assisted permissions**: a model rates each call, low risk runs, the rest asks. Generally
  available in 1.144; your own instructions for it in 1.147.
- **A carousel** for several pending approvals, "1/3" with Allow All (1.116).
- **Narrower "allow" offers**: by domain, command and folder, where it used to offer the whole tool
  (1.146). Sandboxing of commands and network through the year.

![Three pending approvals in one card](pictures/vscode-confirmation-carousel.webp)

### Seeing what runs and what waits

- **A second window for agents** across projects, the Agents window: preview in Stable in May
  (1.120). Sessions in groups (1.127), in a grid (1.141), in windows of their own (1.146).
- **Attention**: a counter in the title bar (1.109), system notifications that open the session
  (1.110, 1.136), a badge on the taskbar (1.138).
- **Inbox mode** (1.146 to 1.150): grouping by what needs you; Dismiss, Put on Hold, Snooze, Undo;
  Acknowledged; high priority; category tabs; priorities from a file.
- **Progress**: live pills for changes, previews, subagents and browsers above the input (1.132), a
  timeline of your prompts with the lines each changed (1.134), three levels of detail:
  Conversation, Compact, Verbose (1.145).
- **From the phone**: a QR code continues a session on the web or in GitHub Mobile (1.150).

VS Code's screenshots of the inbox are on a light ground, so none is shown here:
[1.146](https://github.com/microsoft/vscode-docs/blob/main/release-notes/v1_146.md),
[1.150](https://github.com/microsoft/vscode-docs/blob/main/release-notes/v1_150.md).

### Reviewing and accepting

- **Comment on a line** of the agent's changes and send the comments back; the agent can also write
  review comments for you to accept or delete (1.126, 1.127).
- **Keep or Undo** for each change or all of them (1.144).
- **Banners above the input** when a pull request's checks fail or comments arrive, each with one
  button (1.127). **Agent merge** repeats fixing until it can merge (1.136).
- **Compare models**: the same task run several times side by side, with an optional judge (1.143).

### The rest

Agent skills and hooks, Claude and Codex beside Copilot, MCP apps, automations on a schedule,
canvases (a shared board both edit, 1.142), use of the browser and of desktop apps, voice.

## What PyCharm added

PyCharm publishes no repository of release notes. Saved in the library: the JetBrains blog's posts
on 2026.1, 2026.1.2, 2026.2, 2026.2.1, 2026.3 and the "fixed and improved" posts, and JetBrains
Air's help pages. The full change lists in JetBrains' issue tracker were not read, and other point
releases are missing.

- **2026.1, March**: a registry of outside agents (Agent Client Protocol), Codex inside the chat,
  your own API keys
  ([post](https://blog.jetbrains.com/pycharm/2026/03/what-s-new-in-pycharm-2026-1/)).
- **2026.2, July**: a manager for agent skills, new projects from a prompt
  ([post](https://blog.jetbrains.com/pycharm/2026/07/what-s-new-in-pycharm-2026-2/)). 2026.2.1:
  agents work in a live Jupyter kernel and use the project's own interpreter.
- **2026.3, November**: **JetBrains Air** inside the IDE, one place to run any agent and review its
  work ([post](https://blog.jetbrains.com/pycharm/2026/11/what-s-new-in-pycharm-2026-3/), with dark
  screenshots).

How Air handles what Crowley handles:

- **Asking**: a form with numbered choices, one marked Recommended with a line under each, Other, an
  **optional note beside the answer**, Skip and Submit; the answer stays in the chat as one summary
  ([help](https://www.jetbrains.com/help/air/air-in-ides-interact-with-the-agent.html)).
- **Approving**: the card shows the change, and the options are the agent's own, such as "No, and
  tell Codex what to do differently". Modes are the agent's too: Plan, Ask Permission, Auto-Edit,
  Full Access ([help](https://www.jetbrains.com/help/air/permission-modes.html)).
- **What waits**: a session list by project with the statuses In Progress, Needs Input, Unread and
  Draft, counters in the toolbar, and on a Mac the Caps Lock light: slow blink working, fast blink
  needs you, solid unread
  ([help](https://www.jetbrains.com/help/air/air-in-ides-manage-sessions.html)).
- **Queue**: prompts typed while it works wait above the input, reorderable; Stop pauses the queue
  instead of clearing it ([help](https://www.jetbrains.com/help/air/prompt-queue.html)).
- **Phone**: four notifications, each switchable: approval needed, input required, finished, failed
  ([help](https://www.jetbrains.com/help/air/main/air-on-mobile-notifications.html)).

## The dark themes

Colours read from the source on 2027-01-01. Lc is APCA's contrast number against the ground, as in
[the screen plan](../plans/2027-01-01-a-screen-that-does-not-hurt.md): APCA asks at least Lc 75 for
body text.

| theme                        | ground  | text    | quiet   | border  | accent  | text Lc | quiet Lc |
| ---------------------------- | ------- | ------- | ------- | ------- | ------- | ------- | -------- |
| **Crowley now**              | #101116 | #eceae2 | #adb0bb | #3a3d49 | #7cc4ff | 94      | 59       |
| **GitHub Dimmed**            | #212830 | #d1d7e0 | #b7bdc8 | #3d444d | #6cb6ff | 79      | 63       |
| **VS Code 2026 Dark**        | #121314 | #bfbfbf | #8c8c8c | #2a2b2c | #48a0c7 | 67      | 40       |
| **VS Code Dark Modern**      | #1f1f1f | #cccccc | #9d9d9d | #2b2b2b | #4daafc | 74      | 47       |
| **PyCharm Islands Dark, UI** | #191a1c | #d1d3d9 | #9fa2a8 | #26282c | #3871e1 | 79      | 50       |

- **VS Code 2026 Dark** is the default since March (1.113); **Dark Modern** was before it. It is
  still being tuned: in December its panel borders were softened and the contrast of two kinds of
  grey text raised (commits in `microsoft/vscode`,
  `extensions/theme-defaults/themes/2026-dark.json`).
- **What makes it quiet**: four steps of one neutral grey for ground, panel, popup and border
  (#121314, #191a1b, #202122, #2a2b2c), colour only on the accent, borders 1px. A "modern" layout
  adds gaps and round corners between panels (1.129, 1.147).
- **Its price**: body text is under APCA's minimum and the quiet text far under it. Whether that
  helps or hurts your eyes is for the eyes; no source read here tests it against migraine.
- **PyCharm's Islands** draws panels as rounded blocks, told apart by ground and gap rather than by
  lines; its editor text (#bcbec4) is dimmer than its interface text.
- Sources: [microsoft/vscode](https://github.com/microsoft/vscode) (MIT),
  [intellij-community](https://github.com/JetBrains/intellij-community), in
  `platform/platform-resources/src/themes/islands/` (Apache 2.0).

## Where the material is

- `repos/github.com--microsoft--vscode-docs` (release notes in `release-notes/`, pictures beside
  them) and `repos/github.com--microsoft--vscode`, in the research library.
- `pages/blog.jetbrains.com--*` and `pages/www.jetbrains.com--*` with their pictures, and
  `assets/github.com--intellij-community` for the theme files.
- The three VS Code screenshots above are from
  [microsoft/vscode-docs](https://github.com/microsoft/vscode-docs), © Microsoft,
  [CC BY 3.0 US](https://creativecommons.org/licenses/by/3.0/us/), unchanged.
