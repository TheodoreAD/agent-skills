# A second Windows PC, with Windows as the controller, over Tailscale

Used instead of phases 1 and 2 when the controller is itself a Windows PC. Done once, on 2026-12-26:
a Windows 10 PC joined and became a Herdr machine of a Windows 11 PC. Below, `<pc>` is the far PC's
Tailscale name, `<user>` its Windows account and `<controller IP>` the controller's Tailscale
address (`tailscale ip -4`).

The rule of this skill holds unchanged: the controller keeps the only key, and the far PC can't log
in to it. Over Tailscale the firewall rule, `AllowUsers` and the key's `from=` all name the
controller's Tailscale address, which stays the same when either machine changes networks, so no
DHCP reservation is needed.

## 1. Both on the tailnet

Tailscale on each, signed in with the same account. With
[`power-user-linux-setup`](https://github.com/TheodoreAD/power-user-linux-setup) that is
`inv tailscale.setup`. On the controller, wait until `tailscale status` shows `<pc>`.

## 2. A key on the controller, and the far side's script

```powershell
ssh-keygen -t ed25519 -f "$HOME\.ssh\id_ed25519_<pc>" -C "herdr controller-><pc>"
python -I <skill>\scripts\herdr-remote.py join-script "$HOME\.ssh\id_ed25519_<pc>.pub" --from <controller IP> --install-herdr > join-herdr.ps1
tailscale file cp join-herdr.ps1 <pc>:
```

The user types the passphrase. Herdr connects in the background and can't type it, so load the key
into Windows' `ssh-agent` (its service is off by default:
`Set-Service ssh-agent -StartupType Automatic; Start-Service ssh-agent` in an admin window, then
`ssh-add`). Not tried with a passphrase in the 2026-12-26 run.

`--install-herdr` lets the script download and run Herdr's own installer when the far PC has no
Herdr; leave it out to install it by hand. The script holds a public key and an address, no secret.

## 3. Run it on the far PC

It lands in Downloads (or Tailscale asks there to accept it). In an **ordinary** PowerShell window,
not an elevated one:

```powershell
powershell -ExecutionPolicy Bypass -File "$HOME\Downloads\join-herdr.ps1"
```

It refuses an elevated window, because Herdr must start in the desktop session. It then asks for
admin once. The elevated part installs OpenSSH Server, limits port 22 to the controller, puts its
settings **at the top** of `sshd_config` (sshd keeps the first value it reads, so nothing has to be
edited above the `Match` block; the old file is kept as `sshd_config.before-join-herdr`), installs
the restricted key line, and locks the key file by SID (`*S-1-5-32-544`, `*S-1-5-18`), which works
on a Windows in any language. It ends by printing the computer name, the user name and the host key.
Running it again with a new controller address replaces its own settings.

The far PC may have Claude Code of its own: give it one prompt to find the script and run it, and
have the controller wait for the device and then for port 22.

## 4. From the controller

`~/.ssh/config`:

```
Host <pc>
    HostName <pc>
    User <user>
    IdentityFile ~/.ssh/id_ed25519_<pc>
    IdentitiesOnly yes
    ForwardAgent no
```

Compare the fingerprint `ssh-keyscan -t ed25519 <pc> | ssh-keygen -lf -` shows with the one the
script printed, and only then:

```powershell
ssh <pc> hc --version
hc machine add <pc>
```

`inv tailscale.connect <pc> --user <user> --key <private key>` does the entry, the login test and
the `hc machine add` in one step.

## Which way to run something there

- **`hc run --on <pc> <command>`** runs in the far PC's desktop session, without admin rights.
- **`ssh <pc> <command>`** is elevated for an admin account and has no desktop; its shell is
  `cmd.exe`.

So: SSH for system settings, Herdr for anything that opens a window. Don't start the Herdr core over
SSH (`windows-host.md` step 7).

## What `doctor` says here

Run it on the far PC (`ssh` or its own window). Its "For the Linux side" and LAN IP lines leave
Tailscale out on purpose; ignore them, the controller uses the tailnet name. `handoff` writes a
prompt for a Linux controller, so don't use it.

## Not tested

Whether the far PC comes back in Herdr after a restart without somebody signing in. Expect that
somebody has to sign in and open Herdr there. Sleep also drops it: set it to never sleep if it
should be reachable any time.
