# One job across repos

From one job over four repos, finished and reviewed on 2026-12-22.

1. **Write the contract first**, as one file in the driver's repo with a version number. Only the
   driver changes it. It holds:
   - who provides what, who uses it, and the order
   - exact names, flags, formats and exit codes, marked as existing or new
   - how one side finds the other, and what it does when the other is missing or fails
   - what must work without anybody editing the result by hand
   - which version or commit the users build on, and who may release
   - the check that proves the sides fit, the ways it should fail included
2. **File one brief per repo**: that repo's part, plus the contract's path and version. Point to the
   contract, don't copy it, so a change is made once. With `plan-conveyor` a brief is
   `new <topic> --for <repo>`; the session there may absorb it into its own repo, after which the
   driver can no longer edit it.
3. **One session per repo**, working by that repo's rules. Reuse one that is in that repo, idle and
   on this subject, or start one in a worktree: see "Sessions you start" in SKILL.md. Never send
   work to a session the user is typing in.
   - Tell it that the user asked for the work, where its brief is, and to keep progress in its own
     plan file. Ask for the plan's first entry before its first commit: a plan nobody asked about
     stayed empty.
   - **Its questions come to you, not to the user.** Answer from the contract, the plans and what
     the user has said. Put what only the user can decide to them yourself and pass on their words.
     Your answer is never their approval.
   - A question about files that another session left goes to that session. If it has closed, read
     its plan and `git log`; if they don't say, leave the files alone and report them.
   - It edits in its own worktree. Name the base where it is not the default branch
     (`--base origin/develop`).
4. **Both sides can build at once** when the contract fixes the names and exit codes: the user of an
   interface builds against a fake. The provider still merges first, starting with the piece the
   joint check needs first.
5. **Before a name, branch, tag or default changes, search the other repos for who reads it**, and
   set the order from that. **When the contract changes**, raise its version and tell every session
   it affects what changed. **A correction by the user goes at once to every session it touches**,
   in their words, and what is live is mended first. A session that needs a change asks for it and
   does not work around it.
6. **The driver runs the joint check** and reads the changes themselves. It finds what no session's
   own tests can.
   - Run the second round too, such as the next release after the first one.
   - Make each failure happen once, and follow the printed way out of it word for word. Reading it
     does not show that it is wrong.
   - Read a document that moved to another repo as that repo's reader. Its gate does not see a
     sentence that is no longer true there.
   - Each problem goes back to the session that owns it, as the exact output and the behaviour you
     want, not as a fix.
