@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 goto :failed

powershell.exe -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$port = 8000; $baseUrl = 'http://127.0.0.1:' + $port;" ^
  "function Test-AirScope { try { (Invoke-RestMethod ($baseUrl + '/openapi.json') -TimeoutSec 2).info.title -eq 'AirScope AQI' } catch { $false } };" ^
  "if (-not (Test-AirScope)) {" ^
  "  $client = [System.Net.Sockets.TcpClient]::new();" ^
  "  try { $client.Connect('127.0.0.1', $port); $occupied = $true } catch { $occupied = $false } finally { $client.Dispose() };" ^
  "  if ($occupied) { throw 'Port 8000 is in use and AirScope is not ready. If AirScope is starting, try again shortly.' };" ^
  "  $python = Join-Path (Get-Location) '.venv\Scripts\python.exe';" ^
  "  if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'AirScope needs its project Python environment. See Windows 11 quick start in README.md.' };" ^
  "  $logs = New-Item -ItemType Directory -Path 'data' -Force;" ^
  "  $serverOptions = @{ FilePath = $python; ArgumentList = @('-B', '-m', 'uvicorn', 'aqi.api:app', '--host', '127.0.0.1', '--port', $port); WorkingDirectory = (Get-Location).Path; WindowStyle = 'Hidden'; PassThru = $true; RedirectStandardOutput = (Join-Path $logs.FullName 'launcher.stdout.log'); RedirectStandardError = (Join-Path $logs.FullName 'launcher.stderr.log') };" ^
  "  Write-Host 'Starting AirScope...';" ^
  "  $server = Start-Process @serverOptions;" ^
  "  $deadline = [DateTime]::UtcNow.AddSeconds(75);" ^
  "  while (-not (Test-AirScope)) {" ^
  "    if ($server.HasExited -or [DateTime]::UtcNow -ge $deadline) { throw 'AirScope did not start. Check data\launcher.stderr.log for details.' };" ^
  "    Start-Sleep -Milliseconds 400;" ^
  "  };" ^
  "};" ^
  "Start-Process -FilePath ($baseUrl + '/?source=cams');"

set "AIR_SCOPE_EXIT=%ERRORLEVEL%"
popd
if not "%AIR_SCOPE_EXIT%"=="0" goto :failed
exit /b 0

:failed
echo AirScope could not open. See the error above.
pause
exit /b 1
