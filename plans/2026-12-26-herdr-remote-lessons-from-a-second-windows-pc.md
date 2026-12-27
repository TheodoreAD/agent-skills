---
status: landed
updated: 2026-12-27
source_repo: personal/power-user-linux-setup
source_session: 257443f0-6892-440c-ac02-1eaa8e116731.jsonl
source_moment: 2026-12-26T19:11:00Z
source_plan: # the filing repo's plan that owns this decision, or blank if it reports a fact
---

# herdr-remote: lessons from adding a second Windows PC

## Context

On 2026-12-26 a Windows 10 PC joined a tailnet and became a Herdr machine of another **Windows** PC.
The skill covers a Linux controller only. The user: "make sure everything you discover or hit as a
problem or failure goes into the skill/system somehow, even as a reference".

## What worked, and is not in the skill

- **Windows as the controller**, over Tailscale instead of the local network: firewall, `AllowUsers`
  and `from=` all name the controller's Tailscale address, which survives moving house.
- **One script for the far side**, sent with `tailscale file cp <file> <machine>:` once the PC had
  joined. Run from an ordinary window, it installed Herdr there, then asked for admin once and set
  up the SSH server. It checks for an elevated window and refuses.
- **Settings at the top of `sshd_config`**, since sshd keeps the first value it reads. No editing
  above the `Match` block.
- **File permissions by SID** (`*S-1-5-32-544`, `*S-1-5-18`), so it works on a Windows in any
  language.
- **The far PC's own Claude** did its part from a prompt; the controller waited for the device, then
  for port 22.
- `hc run --on <machine> <command>` runs in the desktop session without admin rights. An SSH login
  has admin and no desktop. So: SSH for system settings, Herdr for anything with a window.

## Gaps

[PITFALL: `power-user-linux-setup`'s `stable` release did not have the Tailscale tasks yet, so a new
PC needs `--ref master`.]

- `inv tailscale.connect` points to this skill for a Windows machine's key, and the skill had only
  the Linux way.
- Not tested: whether Herdr comes back on the far PC after a restart without a sign-in.

## Recommended direction

Add a reference for a Windows controller over Tailscale, and the script, with the address, key and
user filled in by the tool.

## Migrated to

- `skills/herdr-remote/references/windows-controller.md`, `scripts/join-windows.ps1` and the
  `join-script` command of `scripts/herdr-remote.py`: the Windows controller over Tailscale, the far
  side's script, and that a restart was not tested.
- Not migrated: that a new PC needs `--ref master` for the Tailscale tasks. The `stable` tag of
  power-user-linux-setup pointed at `master` on 2026-12-27.
