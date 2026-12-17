# Runs Claude Code on this computer for SaeimaRead's "Ask Claude", with your Claude login: runs count toward
# your Claude plan's usage limits and use no API tokens.
# The app runs in Docker and cannot start programs here, so it leaves requests in data\claude-queue\ (a folder
# both see; see saeimaread\claude_code.py). This script runs `claude -p` for each one with only the web tools
# (no shell, no files, no MCP servers, none of your settings) and writes the output next to it.
# launch.cmd runs this once; it starts a hidden copy of itself that serves requests until the launcher exits.
param([int]$Watch = 0, [string]$Dir = "")

if ($Watch -eq 0) {
    $launcher = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID").ParentProcessId
    $root = Split-Path -Parent $PSScriptRoot
    $argv = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`" -Watch $launcher -Dir `"$root`""
    Start-Process powershell -WindowStyle Hidden -ArgumentList $argv
    exit 0
}

$queue = Join-Path $Dir "data\claude-queue"
$work = Join-Path $queue "work"
New-Item -ItemType Directory -Force -Path $work | Out-Null

# the Claude Code program itself (Start-Process needs an .exe to feed it a file): npm install, native install, PATH
$claude = $null
foreach ($c in @((Join-Path $env:APPDATA "npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe"),
                 (Join-Path $env:USERPROFILE ".local\bin\claude.exe"))) {
    if (Test-Path -LiteralPath $c) { $claude = $c; break }
}
if (-not $claude) {
    $cmd = Get-Command claude.exe -ErrorAction SilentlyContinue
    if ($cmd) { $claude = $cmd.Source }
}
$version = ""
if ($claude) { $version = ((& $claude --version 2>$null) | Select-Object -First 1) -replace '\s*\(Claude Code\)', '' }

# your Claude login, never an API key that may be set for other tools
Remove-Item Env:ANTHROPIC_API_KEY, Env:ANTHROPIC_AUTH_TOKEN -ErrorAction SilentlyContinue

$running = @{}
$utf8 = New-Object System.Text.UTF8Encoding($false)
while (Get-Process -Id $Watch -ErrorAction SilentlyContinue) {
    $beat = @{ time = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); claude = [bool]$claude; version = "$version"; running = $running.Count }
    [IO.File]::WriteAllText((Join-Path $queue "bridge.json"), ($beat | ConvertTo-Json -Compress), $utf8)

    foreach ($req in @(Get-ChildItem -LiteralPath $queue -Filter "*.request.json" -ErrorAction SilentlyContinue)) {
        $id = $req.Name -replace '\.request\.json$', ''
        if ($id -notmatch '^[a-f0-9]{8,32}$') { continue }
        $started = Join-Path $queue "$id.started.json"
        try { Move-Item -LiteralPath $req.FullName -Destination $started -ErrorAction Stop } catch { continue }
        $out = Join-Path $queue "$id.out.jsonl"
        $err = Join-Path $queue "$id.err.txt"
        try {
            if (-not $claude) { throw "the claude command was not found on this computer" }
            $r = Get-Content -LiteralPath $started -Raw | ConvertFrom-Json
            foreach ($v in @($r.model, $r.fallback)) { if ("$v" -notmatch '^claude-[a-z0-9.\-]+$') { throw "bad model name" } }
            if ("$($r.effort)" -notmatch '^(low|medium|high|xhigh|max)$') { throw "bad effort" }
            $sys = Join-Path $queue "$id.system.txt"
            $argv = @('-p', '--output-format', 'stream-json', '--verbose', '--model', $r.model, '--fallback-model', $r.fallback,
                      '--effort', $r.effort, '--restricted', '--tools', 'WebSearch,WebFetch', '--allowedTools', 'WebSearch,WebFetch',
                      '--strict-mcp-config', '--disable-slash-commands', '--no-session-persistence', '--system-prompt-file', "`"$sys`"") -join ' '
            $p = Start-Process -FilePath $claude -ArgumentList $argv -WorkingDirectory $work -NoNewWindow -PassThru `
                 -RedirectStandardInput (Join-Path $queue "$id.prompt.md") -RedirectStandardOutput $out -RedirectStandardError $err
            $null = $p.Handle  # keeps the exit code readable after the process ends
            $running[$id] = $p
        } catch {
            [IO.File]::WriteAllText($err, "$_", $utf8)
            [IO.File]::WriteAllText((Join-Path $queue "$id.done.json"), '{"exit": -1}', $utf8)
        }
    }

    foreach ($id in @($running.Keys)) {
        $p = $running[$id]
        if (Test-Path -LiteralPath (Join-Path $queue "$id.cancel")) { & taskkill /T /F /PID $p.Id *> $null }
        if ($p.HasExited) {
            [IO.File]::WriteAllText((Join-Path $queue "$id.done.json"), (@{ exit = $p.ExitCode } | ConvertTo-Json -Compress), $utf8)
            $running.Remove($id)
        }
    }
    Start-Sleep -Milliseconds 700
}

# the launcher window closed: stop what still runs
foreach ($p in $running.Values) { & taskkill /T /F /PID $p.Id *> $null }
Remove-Item -LiteralPath (Join-Path $queue "bridge.json") -ErrorAction SilentlyContinue
