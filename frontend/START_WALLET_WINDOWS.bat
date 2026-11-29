@echo off
title People's Bridge PKOIN22 - Local Wallet
cd /d "%~dp0"
start "" "http://localhost:8095"
where python >nul 2>nul
if %errorlevel%==0 (
    python -m http.server 8095
    exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$l = New-Object System.Net.HttpListener; $l.Prefixes.Add('http://localhost:8095/'); $l.Start(); Write-Host 'PKOIN22 Wallet running at http://localhost:8095 (Close window to stop)'; while ($l.IsListening) { $c = $l.GetContext(); $p = $c.Request.Url.LocalPath.TrimStart('/'); if (!$p) { $p = 'index.html' }; $f = Join-Path $PWD $p; if (Test-Path $f) { $b = [IO.File]::ReadAllBytes($f); $c.Response.OutputStream.Write($b, 0, $b.Length) } else { $c.Response.StatusCode = 404 }; $c.Response.Close() }"
