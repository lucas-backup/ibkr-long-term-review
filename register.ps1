$ErrorActionPreference = 'Stop'
$name = 'IBKR-Daily-AfterClose'
$script = Join-Path $PSScriptRoot 'app\windows_sync.py'
$python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\pythonw.exe'
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $script)) {
    throw 'Missing the local Python 3.12 runtime or IBKR sync script'
}
$who = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -ne "-B `"$script`"")) {
    throw 'Task name belongs to a different installation'
}
if ($existing -and $existing.Actions[0].Execute -eq $python -and $existing.State -ne 'Disabled') {
    return
}
$action = New-ScheduledTaskAction -Execute $python -Argument "-B `"$script`"" -WorkingDirectory $PSScriptRoot
$start = (Get-Date).Date.AddMinutes(15 * ([Math]::Floor((Get-Date).TimeOfDay.TotalMinutes/15) + 1))
$timer = New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Minutes 15)
$login = New-ScheduledTaskTrigger -AtLogOn -User $who
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId $who -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($timer,$login) -Settings $settings -Principal $principal -Description 'Read-only IBKR Flex reports after US market close. Waits for local configuration.' -Force | Select-Object TaskName,State
