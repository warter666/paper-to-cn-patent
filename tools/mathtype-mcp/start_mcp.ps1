param(
    [int]$Port = 39410,
    [switch]$Restart,
    [switch]$Foreground
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Resolve-Python {
    if ($env:MATHTYPE_PYTHON -and (Test-Path $env:MATHTYPE_PYTHON)) {
        return $env:MATHTYPE_PYTHON
    }
    $venv = Join-Path $dir ".venv\Scripts\python.exe"
    if (Test-Path $venv) { return $venv }
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $p = & py -3 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $p -and (Test-Path $p.Trim())) { return $p.Trim() }
        } catch {}
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "未找到 Python 3。可设置环境变量 MATHTYPE_PYTHON 指向 python.exe。"
}

$python = Resolve-Python
$listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listeners) {
    if ($Restart) {
        $listeners | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
            try { Stop-Process -Id $_ -Force -ErrorAction Stop } catch {}
        }
        Start-Sleep -Milliseconds 800
    } else {
        Write-Host "MathType MCP 已在运行：http://127.0.0.1:$Port/mcp"
        exit 0
    }
}

if ($Foreground) {
    & $python (Join-Path $dir "server.py") --port $Port
    exit $LASTEXITCODE
}

$outLog = Join-Path $dir "server.out.log"
$errLog = Join-Path $dir "server.err.log"
$p = Start-Process -FilePath $python -ArgumentList @((Join-Path $dir "server.py"), "--port", "$Port") `
    -WorkingDirectory $dir -RedirectStandardOutput $outLog -RedirectStandardError $errLog `
    -PassThru -WindowStyle Hidden
$p.Id | Set-Content (Join-Path $dir "server.pid") -Encoding ascii

$ok = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 500
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { $ok = $true; break }
    if ($p.HasExited) { break }
}
if (-not $ok) {
    Write-Host "启动失败，错误日志："
    if (Test-Path $errLog) { Get-Content $errLog -Tail 30 }
    exit 1
}
Write-Host "MathType MCP 已启动 (PID $($p.Id))：http://127.0.0.1:$Port/mcp"