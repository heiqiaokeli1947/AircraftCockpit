# Cockpit deploy: upload project files to COM35 and verify sizes.
# Usage: .\deploy.ps1
$ErrorActionPreference = "Stop"
$Port = "COM35"
$Root = "d:\develop\ESP32\Cockpit"
$Mp = "C:\Users\Administrator\AppData\Local\Programs\Python\Python314\Scripts\mpremote.exe"
if (-not (Test-Path $Mp)) { $Mp = "mpremote" }

function Run-Mpremote {
    param([string[]]$MpArgs)
    for ($i = 1; $i -le 3; $i++) {
        & $Mp connect $Port @MpArgs
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep -Milliseconds 1100
    }
    throw "mpremote failed: $MpArgs"
}

# 1. Break into raw REPL (ignore failure if nothing is running)
try { Run-Mpremote @("exec", "pass") } catch { Write-Host "no running app (ok)" }

# 2. Create device directories (ignore "exists" errors)
$dirs = @("drivers", "sources", "core", "ui", "ui/widgets", "ui/pages")
foreach ($d in $dirs) {
    try { Run-Mpremote @("fs", "mkdir", $d) | Out-Null } catch { }
}

# 3. Upload files (local relative path -> same path on device)
$files = @(
    "boot.py", "config.py", "main.py", "_bno_check.py",
    "drivers/__init__.py", "drivers/st7796.py", "drivers/touch.py",
    "drivers/buttons.py", "drivers/backlight.py", "drivers/bno_rvc.py",
    "drivers/bno_i2c.py", "drivers/nmea_gps.py", "drivers/sensor_bus.py", "drivers/hdc1080.py", "drivers/ds3231.py",
    "sources/__init__.py", "sources/base.py", "sources/sim_source.py", "sources/bno_source.py",
    "sources/bno_i2c_source.py",
    "core/__init__.py", "core/state.py", "core/filter.py", "core/app.py", "core/environment.py",
    "ui/__init__.py", "ui/theme.py",
    "ui/widgets/__init__.py", "ui/widgets/adi.py", "ui/widgets/tape.py", "ui/widgets/statusbar.py",
    "ui/pages/__init__.py", "ui/pages/pfd.py", "ui/pages/nd.py", "ui/pages/sys.py"
)

$ok = 0
$fail = 0
foreach ($f in $files) {
    $local = Join-Path $Root $f
    if (-not (Test-Path $local)) { Write-Host "MISSING $f"; $fail++; continue }
    try {
        Run-Mpremote @("fs", "cp", $local, ":$f") | Out-Null
    } catch {
        Write-Host "UPLOAD FAIL $f"
        $fail++
        continue
    }
    $lsize = (Get-Item $local).Length
    Start-Sleep -Milliseconds 50
    try {
        $remote = (& $Mp connect $Port exec "import os; print(os.stat('$f')[6])") -join ""
    } catch {
        $remote = ""
    }
    if ($remote -match '(\d+)') {
        $rsize = [int]$Matches[1]
        if ($rsize -eq $lsize) {
            Write-Host ("OK   {0,-32} {1}B" -f $f, $rsize)
            $ok++
        } else {
            Write-Host ("SIZE {0,-32} local={1} remote={2}" -f $f, $lsize, $rsize)
            $fail++
        }
    } else {
        Write-Host ("VERIFY FAIL {0}: {1}" -f $f, $remote)
        $fail++
    }
}
Write-Host ("upload done: ok={0} fail={1}" -f $ok, $fail)
if ($fail -gt 0) { exit 1 }
