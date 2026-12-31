# Reading files and asking about processes from a mod, with the fewest launches

A mod's runtime is not Node and not Python: it has no way to ask a file's size or read part of it,
and no process list. This page is what Herdr offers instead, what each costs, and the rules that
follow. Everything marked **measured** was run in the app on Windows 11, 2026-12-21 (Herdr 0.1.x);
everything marked **inferred** is a reading of the evidence, not something Herdr states.

## What the runtime has

Probed with a throwaway mod that imported each name (`probing-the-live-app.md`):

- `fs/promises` exports exactly `exists`, `mkdir`, `readFile`, `readdir`, `rmdir`, `unlink`,
  `writeFile`. **No `stat`, no `open`, no seek.** `readFile` reads the whole file. `readdir` gives
  names, not sizes or times.
- `fs`, `node:fs`, `node:fs/promises`, `child_process` and `stream` do not resolve. `os` has
  `platform`, `arch`, `EOL`; `process` has `run`, `exit`, `nextTick`, `platform`, `arch`; `path` and
  `net` (`connect`) exist.
- `fetch` and `URL` exist but speak HTTP only: `fetch("file:///…")` fails ("builder error for url").
  It is not a way to read a local file.
- A terminal record (`terminals()[i]`) has `pid` (the terminal's own process), `foreground`
  (`{ pid, name, cwd, argv }` of the foreground program, which on Windows is the shell, not the
  program running under it), `cwd`, `status` (`{ app, msg }`), `status_ms`, `turn`, `title`,
  `program` (`key: "claude"` for Claude Code). There is no process tree and no parent of the
  foreground.

**Why Herdr does not provide stat or ranged reads: not documented.** The manual says only that mods
are trusted code (commands and network unrestricted) and that `fs/promises` reads under the home
folder and writes under `~/.config/herdr-app`. Inferred: file work is meant to go through
herdr-core, which is machine-aware (`readTextFile(path, { on })`, `exec(…, { on })`,
`hc file read --on`), so the local `fs` is a small convenience subset rather than a Node clone. Do
not design around Herdr adding them.

## What Herdr gives you instead

- **`hc(["file", "read", path, "--offset", N, "--limit", M, "--json"])`** is herdr-core's own file
  reader. It returns `{ first, last, lines, text }`: the total **line count of the file** and the
  lines from line N (1-based), up to 8 MB per call, with `--on <machine>` for a remote one. **It
  refuses any file over 64 MB** (`is over 64 MB`, an error that returns in about 28 ms, so a timing
  of "fast" can be a refusal: read the JSON before believing a number). **It also refuses a line
  over 8 MB** (`line N is over 8 MB`), which reads much the same and wants a different answer: see
  rule 13. Claude Code transcripts reach 516 MB and a subagent's 164 MB here, so it cannot be the
  only reader (rule 9). So one call is both the "has it grown" check (`lines` changed) and the read
  of what was appended, with a line number as the cursor instead of a byte offset. An offset past
  the end is an error that names the count ("offset 99999999: the file has 11436 lines"). `text`
  ended with a newline when the last line was complete; hold back a last line that does not.
  **Measured in the app:** about 60 ms for a tail read of a 32 MB, 11 k line file; no mtime and no
  byte size. Reading from the first line to the end of a 32 MB file takes about 0.3 s, so read from
  the cursor, never from the start.
- **`readTextFile(path, { on })`** for a file under 1 MiB, with no launch (the Claude session
  registry, the `.meta.json` beside each subagent, small snapshots).
- **`readdir`** for names (a folder listing needs no launch; there are no sizes).
- **`unlink`** and **`mkdir`** natively, **inside `~/.config/herdr-app` only**: both are refused
  outside it (2026-12-23). A mod that needs a folder elsewhere must not assume it is there. One
  followed this page and saved nothing on a new computer, while on the old one the folder already
  existed. There, launch a program with an argument list; on Windows, where `mkdir` is a shell
  builtin, that is the shell exception of rule 1, run once and not in a poll. Never `rm`/`mkdir`
  through a shell inside the app's folder.
- **The agent's own state, from Herdr**: `terminals()[i].status`, `status_ms` and `turn` change when
  the agent works. A poll gated on them costs nothing while the agent is idle.

Three things about reading, measured 2026-12-23 on Windows:

- **Read many small files together.** 228 `.meta.json` files took 11 ms with `Promise.all`, and 38
  to 299 ms one after the other. No program starts either way.
- **The last lines of a file cost two calls, whatever its size**: `hc file read` past the end
  answers with the file's number of lines. Over 64 MB it refuses, and the last bytes are read
  instead.
- **Spread what is read "now and then".** 248 files each due at every 20th poll were all due at the
  same one, which took 10 to 28 s. Give each its own turn.

## What a launch costs

Measured inside the engine, per call, averaged:

| Call                                     | Time       |
| ---------------------------------------- | ---------- |
| `hc(["ls", "--json"])`                   | 28 ms      |
| `exec("curl.exe", ["-sI", "file:///…"])` | 33 ms      |
| `hc(["file", "read", …])` tail of 32 MB  | 61 ms      |
| `exec("powershell.exe", …"1")`           | 121 ms     |
| `Get-CimInstance Win32_Process` table    | 430–740 ms |
| a PowerShell that opens a file and reads | 130–200 ms |

**Windows has no fork**, so each launch is a full process creation, and Windows PowerShell adds the
.NET start-up on top. A native program (`hc`, `curl.exe`, `git`) costs a third to a tenth of it.
`curl.exe` does, on a `file://` URL, stat (`-I` prints `Content-Length` and `Last-Modified`), a byte
range (`-r start-`) and several files in one launch (`--next`), at 17 to 33 ms. **It is not a reader
a mod can rely on, though.** A Windows machine can have several: System32's (Schannel) and one a
package manager or Git adds, which `exec` finds in `PATH` order, and bare `curl` is an alias of
`Invoke-WebRequest` in Windows PowerShell 5.1, so any line that goes through a shell means something
else. It was probed on one build only (2026-12-21, two builds on one `PATH`), which says nothing of
the rest. The user's own answer: "are you sure that curl is the same in all windows variants?". Use
Herdr's `hc file read`, and the system shell for what it refuses.

## Rules

1. **No shell code, with one named exception.** Not PowerShell, not `sh -c`. A shell's start-up is
   the cost, and its quoting is the bug (`'` doubling, 8.3 short-name wildcards: `-Filter *.jsonl`
   also returned `.meta.json`). Launch a program with an argument list, or use `hc`, or use the
   native `fs` (`readdir`, `mkdir`, `unlink`, `exists`). The exception is a transcript over 64 MB,
   which `hc` refuses: its byte range is read by `powershell.exe` or `sh`, because they are always
   there (the user, 2026-12-21: "shell only above 64 MB"), and a Host function that is never started
   for a smaller file. Record the exception where it lives (`append-reader.js` here) so a reader of
   the code finds one shell path, not a habit.
2. **Count the launches per poll before shipping, and time each one** (`probing-the-live-app.md`).
   One per file is the failure; one per poll is the target; none while idle is the goal.
3. **Reuse before adding.** Herdr's `hc`, its terminal records and its native `fs` come first; then
   a program that ships with every supported OS; no dependency that a user must install.
4. **Gate on Herdr's own signal, once reading is cheap enough that it matters.** Read a session only
   when the agent's `status`/`status_ms`/`turn` changed, or once after it stops (to catch the last
   lines), and slow down by the usual back-off. With a line cursor an unchanged file is one `hc`
   call (about 30 ms) and the poll delay already doubles, so gating buys one call per poll for a
   coupling to Herdr's agent state; build it when a count in the app says the calls matter.
5. **Cache what does not change, and take no end mark for good.** A finished subagent's transcript
   is read seldom and in its turn; its small `.meta.json` is read at every look. Sent another
   message, it loses the mark and runs again, and a stopped one never gets a mark
   (`claude-code-transcripts.md`). This rule once said "never read again", and a panel then showed
   two of a session's three subagents (the user saw it, 2026-12-23).
6. **Use a line cursor for an append-only log.** Keep `lines` from the last read; ask for from
   `lines + 1`; keep the cursor at the last complete line.
7. **Match a terminal to its session through the process table, and cache the answer.** Claude Code
   writes `~/.claude/sessions/<pid>.json` (`pid`, `sessionId`, `cwd`, `startedAt`, `procStart`,
   `kind`), which a mod reads with no launch. **A folder match alone is wrong**, though it looks
   like the cheap answer: a record outlives its process after a crash or a reboot, so the one record
   with the terminal's `cwd` can be a dead session, and only "the pid runs and started since boot"
   says which is live. So the table is read (one launch), the answer is kept (60 s here), and the
   saved record is re-read for its status. Falling back to "the newest transcript in the folder" is
   the wrong answer whenever two sessions run in one repo.
8. **Check a tool's limits on your largest input before choosing it, and read the answer, not the
   clock.** `hc file read` looked ideal on a 32 MB file (60 ms) and refuses a 64 MB one, which an
   error's quick return made look like 28 ms. Find the biggest real file on the machine first.
   Rust's speed is real (about 28 ms of the cost is the fixed price of any `hc` call, and the work
   inside is cheap), but a fast tool with a size cap is not a reader for an unbounded log. Keep `hc`
   for what it accepts and read what it refuses by byte range through the system shell (rule 1),
   with the one cursor that counts both lines and bytes so a file can change over part way
   (`append-reader.js`).
9. **Where a launch cannot be avoided, batch it.** One call that returns the answers for every file
   beats a call per file, whatever the program.
10. **`hc` is a program, and a failing one speaks on stderr.** Run as a process, `hc file read`
    prints a success as JSON on stdout and an error as JSON on stderr with a non-zero exit (3 for
    not found, 6 for the rest) and nothing on stdout. A parser that reads only stdout turns every
    "past the end", "over 64 MB" and "no such file" into "did not answer with JSON". Read stdout
    when it has text and stderr otherwise: the app's own `hc()` may hand either back. Found by a
    test that ran the real program; the unit tests had been fed the shape that was assumed.
11. **Know which PowerShell, and say so.** The shell a developer types in is often PowerShell 7
    (`pwsh`, a Core edition, installed by hand); the one a mod can count on is Windows PowerShell
    5.1 (`powershell.exe`), which every Windows 11 ships. They differ where it counts here (5.1
    matches `-Filter` against 8.3 short names; the two have different defaults for encoding and for
    strict output). Commands a mod starts are written for and tested in 5.1, the test pins both the
    command and `$PSVersionTable.PSVersion.Major` (`integration.test.js`), and a probe typed into a
    pwsh session proves nothing about them: run it through `powershell.exe`.
12. **Write down where a thing is when you first see it, so opening it is not a search.** The
    session panel took seconds to open a command or a diff because it read the whole transcript from
    line 1 for every click (about 2.8 s for 36 MB, minutes for 500 MB). The parse now records each
    call's `[line, byte offset]`; a row opens by reading from there (an `hc file read
    --offset`
    line, or a byte range for a file `hc` refuses) and stops the moment the result is in: 150 to 215
    ms and two `hc` calls on a 36 MB transcript, early, middle or late. Anything a user can open
    later is worth a position in the first pass. A position is only as good as the file: a file with
    fewer lines than the position is a rewrite, and the answer is to start over.
13. **Tell `hc file read`'s two size refusals apart.** `<path> is over 64 MB` is about the file: go
    over to byte ranges (rule 8). `line N is over 8 MB` is about one line of a file it does read:
    asked from an earlier line it answers up to that line, so step over it, count it so that later
    positions stay right, and read on. Taken for the first, or thrown as an error, it stops every
    later poll at the same place. Transcripts do hold such lines: seven in 874 files, up to 14 MB,
    all requests kept with their images, which nothing draws. Reading one whole to parse it risks
    the time limit. (Measured 2026-12-22.)
