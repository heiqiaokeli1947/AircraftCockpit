# Cockpit 部署脚本：上传到 COM35 并校验文件大小。
# 用法：.\deploy.ps1
$ErrorActionPreference = "Stop"
$Port = "COM35"
$Root = "d:\develop\ESP32\Cockpit"

function Run-Mpremote {
    param([string[]]$Args)
    & mpremote connect $Port @Args
    if ($LASTEXITCODE -ne 0) { throw "mpremote failed: $Args" }
}

# 1. 打断可能正在运行的用户程序，进入 raw REPL
try { Run-Mpremote @("exec", "pass") } catch { Write-Host "no running app (ok)" }

# 2. 创建设备端目录
$dirs = @("drivers","sources","core","ui","ui/widgets","ui/pages")
foreach ($d in $dirs) {
    Run-Mpremote @("fs", "mkdir", $d) 2>$null | Out-Null
}

# 3. 上传文件（相对路径 -> 设备同名路径）
$files = @(
    "boot.py","config.py","main.py",
    "drivers/__init__.py","drivers/st7796.py","drivers/touch.py",
    "drivers/buttons.py","drivers/backlight.py","drivers/bno_rvc.py",
    "sources/__init__.py","sources/base.py","sources/sim_source.py","sources/bno_source.py",
    "core/__init__.py","core/state.py","core/filter.py","core/app.py",
    "ui/__init__.py","ui/theme.py",
    "ui/widgets/__init__.py","ui/widgets/adi.py","ui/widgets/tape.py","ui/widgets/statusbar.py",
    "ui/pages/__init__.py","ui/pages/pfd.py","ui/pages/nd.py","ui/pages/sys.py"
)

$ok = 0; $fail = 0
foreach ($f in $files) {
    $local = Join-Path $Root $f
    if (-not (Test-Path $local)) { Write-Host "MISSING $f"; $fail++; continue }
    Run-Mpremote @("fs","cp",$local,":$f") | Out-Null
    $lsize = (Get-Item $local).Length
    Start-Sleep -Milliseconds 50
    $remote = (& mpremote connect $Port exec "import os; print(os.stat('$f')[6])")
    if ($remote -match '^(\d+)') {
        $rsize = [int]$Matches[1]
        if ($rsize -eq $lsize) { Write-Host ("OK   {0,-32} {1}B" -f $f,$rsize); $ok++ }
        else { Write-Host ("SIZE {0,-32} local={1} remote={2}" -f $f,$lsize,$rsize); $fail++ }
    } else {
        Write-Host ("VERIFY FAIL {0}: {1}" -f $f,$remote); $fail++
    }
}
Write-Host ("upload done: ok={0} fail={1}" -f $ok,$fail)
if ($fail -gt 0) { exit 1 }
