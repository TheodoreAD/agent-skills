# What a Herdr mod needs to know about Claude Code's files

Two mods of the setup this skill grew in read Claude Code's own files: a panel that draws a session
as a timeline, and a namer that titles tabs from what the session is doing. Neither needs a hook or
anything installed in Claude Code; they read what it already writes. Facts below were measured on
real sessions, 2026-12-20 and 2026-12-21; check them against a current file before relying on one.

## Where things are

- **A session's transcript** is `~/.claude/projects/<folder>/<session id>.jsonl`, where `<folder>`
  is the working directory with every character that is not a letter or digit replaced by `-`. One
  JSON record per line. Transcripts run to hundreds of megabytes (the largest seen was 516 MB), so
  none is ever read whole: read from a byte offset, in pieces, cut at a line break, and keep the
  parse.
- **A running session's registry entry** is `~/.claude/sessions/<pid>.json` (a small record naming
  its session id and working directory). A terminal is mapped to its session through the **process
  tree**: the terminal's shell pid, then the registry entry of a descendant that is a Claude Code
  process. Falling back to "the newest transcript in the folder" shows the wrong session whenever
  two run in one repo.
- **A terminal that runs `claude attach <id>` has no session process under it**, only the attach.
  Its session runs in the background, so find the registry entry whose `jobId` is that id, taken
  from the attach process's command line.
- **Subagents** keep their own transcripts in `<session id>/subagents/`, each with a `.meta.json`
  beside it saying what it is and whether it still runs.
- The status line writes snapshots (model, context, limits) a mod may read; resolve the folder from
  the user's own cache directory, and treat a missing one as "unavailable", not as zeros.

## A subagent's two files

`<session id>/subagents/agent-<id>.meta.json` and `.jsonl`, each measured 2026-12-23 on Windows:

- **`"finished": true` is written when a subagent ends by itself, and taken out again when it is
  sent another message.** It then runs again.
- **A stopped one gets no mark.** The last record of its transcript says
  `[Request interrupted by user`. Of two weeks' subagents, 777 had the mark and all 17 others ended
  on that record, so read the last record of one without a mark before calling it running.
- **The transcript can open with messages that were queued in the session, with their own older
  times**: in 26 of 60 the first record was more than a minute older than the first prompt. It began
  at the time of the first `user` or `assistant` record.
- **`toolUseId`** in the `.meta.json` is the id of the call in the session's transcript that started
  it.

## What the records mean

- **A user prompt is not every `user` record.** Tool results, attachments, queued prompts,
  compaction summaries and "away" summaries are records too; the set that are not the person's
  prompts is part of the parser, with goldens.
- **One model call writes a record per block of its answer, each repeating its token usage.**
  Counted per record, a session reads about three times too high. Count usage once per call.
- **A background subagent's tool result arrives at its launch** and says only that it was launched.
  Its report is in its own transcript, and whether it still runs is in the `.meta.json`.
- **A subagent's transcript also opens with attachments copied from the session**, keeping their
  times: another reason its clock starts at its first `user` or `assistant` record.
- **A command is best labelled by its `description`**, which Claude Code's shell tools send; it
  reads better than the first line of a script.
- A line can be megabytes (a tool result, a request with its images), so a line over a limit is
  stepped over and counted, never an error (`files-and-processes.md`, rule 13), and a parse is
  bounded per load (64 MiB here), the rest taken on the next poll.
- **Timestamps without an offset are refused** (null), where the Python this was ported from used
  the machine's local time: a transcript can be read from another machine or zone.

## Herdr-side traps found with it

- **`hc send --if idle` refuses a finished agent.** `hc` keeps calling it `done` after it has been
  looked at, while the app shows `idle`. Check the app's status first and send without `--if`.
- **A pane restored by a command keeps that command in its saved argv.** Add the next
  `claude --resume <id>` to it and they pile up: after a few reboots, closing one session opens the
  one before it. Take the commands an earlier restore left at the end off first, and leave one that
  stands anywhere else, which is the pane's own.
- **The app's `terminals()` records have no `agent` field**, though `hc ls --json` records do. Take
  a target from `agents()`.
- **A theme's green and amber can be too pale to tell apart.** Make shape say what colour says (a
  hollow ring for "waiting").
- **The low bits of an FNV hash depend only on the low bits of its input.** `hash % 8` picked each
  spirit, so a salt could deal only eight casts. Mix the salted hash before taking it.
- **To test starting an agent without a click or a real one**: `hc run --bg` a script that prints
  `ESC ]7501;state=done:app=probe-agent ESC \` and writes the line it reads to a file, then call the
  mod's start from a temporary block in its tick with the target pointed at that terminal.
