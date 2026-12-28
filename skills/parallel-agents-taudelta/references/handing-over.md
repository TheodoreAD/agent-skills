# Handing a job over

`handover <name> --title "<plain words>" --folder <repo> --model … --effort … --worktree --file <handover>`

1. **Settle first what only this session or the user can settle**: every open choice, and what only
   the user knows, while they are here.
2. **Write the handover into a plan, and commit it**, because this conversation is not there to ask:
   - the user's request, word for word, and what they decided since
   - what exists, by path, and what was measured or tried, failures included
   - what is done, what is next, and what is not to be touched
   - the limits: who else works there, what must keep running

   Say what you looked up and what you only think. Name paths: don't copy into it what a file holds.
3. **Commit and push your own work**, or name in the handover what is left and where.
4. **`--take <name>`** for each session of yours that belongs to the job. The others are yours to
   close.
5. **Tell the user where it runs, and stop.** Don't wait for it, check on it or go on with its work.

**Another session to drive the job?** Never because yours has grown: write findings and promises
into your plan when a piece of work ends, and let the compaction come. Only when the job changes its
machine or its kind, or the user asks. Then add **`--succeed`**: the new session drives all your
open sessions. Stop first what it can restart, such as a page the user is answering on. The command
then prints what is left for you to do, and the new one ends you with `dismiss`.

A session that was handed a job **ends its last reply with the LEFT list only when the whole job is
done**: `tidy` then closes it once read, `close --user-asked` sooner.
