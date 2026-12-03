$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCommand) { $pythonCommand = Get-Command py -ErrorAction Stop }
$python = $pythonCommand.Source
$runner = Join-Path $backend 'executar_nexus_diario.py'
if (-not (Test-Path -LiteralPath $runner)) { throw "Nexus runner not found: $runner" }
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15) -ExecutionTimeLimit (New-TimeSpan -Hours 3)
foreach ($job in @(
    @{ Name = 'NexusJobHunter_Rodada_Manha'; At = (Get-Date -Hour 9 -Minute 0 -Second 0); Period = 'inicio' },
    @{ Name = 'NexusJobHunter_Rodada_Tarde'; At = (Get-Date -Hour 15 -Minute 0 -Second 0); Period = 'tarde' }
)) {
    $action = New-ScheduledTaskAction -Execute $python -Argument ('"{0}" --periodo {1}' -f $runner, $job.Period) -WorkingDirectory $backend
    $trigger = New-ScheduledTaskTrigger -Daily -At $job.At
    Register-ScheduledTask -TaskName $job.Name -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Nexus Job Hunter scheduled run.' -Force | Out-Null
    Write-Output ("Task configured: {0} at {1}" -f $job.Name, $job.At.ToString('HH:mm'))
}
Write-Output 'Scheduled runs default to preview; automatic employer email requires NEXUS_ENABLE_AUTOMATIC_EMAIL=true.'
Write-Output 'Windows must remain signed in for interactive tasks.'
