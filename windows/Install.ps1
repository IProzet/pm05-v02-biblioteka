$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$projectDir = (Get-Location).Path
if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv .venv } else { & python -m venv .venv }
if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.11 or newer, then repeat setup.' }
$pythonExe = Join-Path $projectDir '.venv\Scripts\python.exe'
& $pythonExe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $pythonExe app.py setup
if ($LASTEXITCODE -ne 0) { throw 'Database setup failed. Check MySQL and repeat setup.' }
$action = New-ScheduledTaskAction -Execute $pythonExe -Argument ('"' + $projectDir + '\app.py" backup') -WorkingDirectory $projectDir
$trigger = New-ScheduledTaskTrigger -Daily -At '20:00'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'PM05-Library-Backup' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
$linkPath = Join-Path ([Environment]::GetFolderPath('Programs')) 'PM05 Library.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($linkPath)
$link.TargetPath = $pythonExe
$link.Arguments = ('"' + $projectDir + '\app.py" run --browser')
$link.WorkingDirectory = $projectDir
$link.Save()
Write-Host 'Installed. Start Menu > PM05 Library. Backup: 20:00.'
