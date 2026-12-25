param(
    [Parameter(Mandatory)][string]$Root,
    [Parameter(Mandatory)][string]$HostName,
    [Parameter(Mandatory)][int]$Port,
    [string]$IconPath
)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$backend = Join-Path $Root "backend"
$python = Join-Path $Root ".venv\Scripts\python.exe"
$url = "http://${HostName}:${Port}"
$env:PYTHONPATH = $backend

$server = Start-Process -FilePath $python -WorkingDirectory $backend -WindowStyle Hidden -PassThru -ArgumentList @(
    "-m", "uvicorn", "app.main:create_app", "--factory",
    "--host", $HostName, "--port", $Port,
    "--no-access-log", "--timeout-graceful-shutdown", "30"
)

$tray = New-Object System.Windows.Forms.NotifyIcon
if ($IconPath -and (Test-Path $IconPath)) {
    $tray.Icon = New-Object System.Drawing.Icon $IconPath
} else {
    $tray.Icon = [System.Drawing.Icon]::ExtractAssociatedIcon($python)
}
$tray.Text = "Expense Tracker"
$tray.Visible = $true

function Stop-App {
    if (-not $server.HasExited) { & taskkill /PID $server.Id /T /F | Out-Null }
    $tray.Visible = $false
    $tray.Dispose()
    [System.Windows.Forms.Application]::Exit()
}

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$open = $menu.Items.Add("Open Expense Tracker")
$open.add_Click({ Start-Process $url })
$stop = $menu.Items.Add("Stop")
$stop.add_Click({ Stop-App })
$tray.ContextMenuStrip = $menu
$tray.add_DoubleClick({ Start-Process $url })

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 2000
$timer.add_Tick({ if ($server.HasExited) { Stop-App } })
$timer.Start()

Start-Sleep -Seconds 3
Start-Process $url
[System.Windows.Forms.Application]::Run()
