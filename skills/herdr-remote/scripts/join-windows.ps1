# Lets one controller PC open this PC in Herdr over SSH. Run it in an ORDINARY PowerShell window:
# Windows asks for admin once, for the SSH server part. Safe to run again.
# Printed by `herdr-remote.py join-script`, which fills in the three values below.
param([switch]$Admin, [string]$User, [string]$UserHome, [switch]$UserIsAdmin, [string]$Log)

$ErrorActionPreference = 'Stop'
$controller = '__CONTROLLER_IP__'
$key = '__PUBLIC_KEY__'
$installHerdr = __INSTALL_HERDR__
$utf8 = New-Object Text.UTF8Encoding $false

if (-not $Admin) {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if ($me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Run this in an ordinary PowerShell window, not one opened as administrator.'
    }

    # 1. Herdr, with its usage reports off, started from the desktop and not over SSH.
    [Environment]::SetEnvironmentVariable('HERDR_TELEMETRY', '0', 'User')
    $env:HERDR_TELEMETRY = '0'
    $app = "$env:LOCALAPPDATA\Programs\herdr-app\herdr-app.exe"
    if (-not (Test-Path $app)) {
        if (-not $installHerdr) { throw 'Herdr is not installed. Install it from https://herdr.dev, then run this again.' }
        Invoke-RestMethod 'https://releases.herdr.dev/app/install.ps1' | Invoke-Expression
    }
    Start-Process $app

    # 2. The SSH server, in an elevated copy of this script.
    $report = Join-Path $env:TEMP 'join-herdr.log'
    Remove-Item $report -ErrorAction SilentlyContinue
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Admin -User `"$env:USERNAME`" -UserHome `"$env:USERPROFILE`" -Log `"$report`""
    if ((whoami.exe /groups) -match 'S-1-5-32-544') { $arguments += ' -UserIsAdmin' }
    Write-Host 'Setting up the SSH server. Say yes to the admin prompt; this can take a few minutes.'
    $done = Start-Process powershell.exe -Verb RunAs -Wait -PassThru -ArgumentList $arguments
    if (Test-Path $report) { Get-Content $report }
    if ($done.ExitCode -ne 0) { throw 'The SSH server part failed; the reason is above.' }
    Write-Host "`nDone. Tell the controller PC:"
    Write-Host "  computer: $env:COMPUTERNAME"
    Write-Host "  user:     $env:USERNAME"
    return
}

try {
    if ((Get-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0').State -ne 'Installed') {
        Add-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0' | Out-Null
    }

    # Only the controller's address, set before the server first listens.
    $rule = 'OpenSSH-Server-In-TCP'
    if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule -Name $rule -RemoteAddress $controller -Profile Any -Enabled True
    } else {
        New-NetFirewallRule -Name $rule -DisplayName 'OpenSSH Server (Herdr controller only)' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow -RemoteAddress $controller -Profile Any | Out-Null
    }

    # The first start writes sshd_config and the host keys.
    Set-Service sshd -StartupType Automatic
    Start-Service sshd
    $config = "$env:ProgramData\ssh\sshd_config"
    $before = [IO.File]::ReadAllText($config)
    if (-not (Test-Path "$config.before-join-herdr")) { Copy-Item $config "$config.before-join-herdr" }
    $allowed = "$($User.ToLower())@$controller"
    if ($allowed -match ' ') { $allowed = "`"$allowed`"" }
    # At the top, because sshd keeps the first value it reads for a setting. An earlier run's block
    # is replaced, so a new controller address takes effect.
    $rest = $before -replace '(?s)\A# join-herdr:.*?# join-herdr end\r?\n\r?\n', ''
    $ours = "# join-herdr: keys only, from one controller`nPasswordAuthentication no`nAllowUsers $allowed`nDisableForwarding yes`n# join-herdr end`n`n"
    [IO.File]::WriteAllText($config, $ours + $rest, $utf8)

    # An administrator's keys are read from one shared file; anybody else's from their own folder.
    $keys = if ($UserIsAdmin) { "$env:ProgramData\ssh\administrators_authorized_keys" } else { "$UserHome\.ssh\authorized_keys" }
    New-Item -ItemType Directory -Force (Split-Path $keys) | Out-Null
    $blob = ($key -split ' ')[1]
    $known = if (Test-Path $keys) { @([IO.File]::ReadAllLines($keys)) } else { @() }
    $kept = @($known | Where-Object { $_ -and -not $_.Contains($blob) })
    $line = "from=`"$controller`",no-port-forwarding,no-agent-forwarding,no-x11-forwarding,no-pty $key"
    [IO.File]::WriteAllText($keys, ((@($kept) + $line) -join "`n") + "`n", $utf8)
    if ($UserIsAdmin) {
        # By SID, so it works on a Windows in any language. sshd ignores the file if others can read it.
        icacls.exe $keys /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' | Out-Null
        if ($LASTEXITCODE) { throw 'could not lock down the key file' }
    }

    & "$env:SystemRoot\System32\OpenSSH\sshd.exe" -t
    if ($LASTEXITCODE) { throw 'sshd does not accept its settings file' }
    Restart-Service sshd
    $print = & "$env:SystemRoot\System32\OpenSSH\ssh-keygen.exe" -lf "$env:ProgramData\ssh\ssh_host_ed25519_key.pub"
    [IO.File]::WriteAllText($Log, "SSH server ready. Host key: $print", $utf8)
} catch {
    [IO.File]::WriteAllText($Log, "Failed: $_", $utf8)
    exit 1
}
