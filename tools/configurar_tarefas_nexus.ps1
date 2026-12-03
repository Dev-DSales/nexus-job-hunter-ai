$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$python = (Get-Command python -ErrorAction Stop).Source
$runner = Join-Path $backend 'executar_nexus_diario.py'

if (-not (Test-Path -LiteralPath $python)) { throw "Python nao encontrado: $python" }
if (-not (Test-Path -LiteralPath $runner)) { throw "Executor do Nexus nao encontrado: $runner" }

$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited

$settings = New-ScheduledTaskSettingsSet `
    -WakeToRun `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 15) `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3)

$jobs = @(
    @{ Name = 'NexusJobHunter_Rodada_Manha'; At = (Get-Date -Hour 9 -Minute 0 -Second 0); Period = 'inicio' },
    @{ Name = 'NexusJobHunter_Rodada_Tarde'; At = (Get-Date -Hour 15 -Minute 0 -Second 0); Period = 'tarde' }
)

foreach ($job in $jobs) {
    $action = New-ScheduledTaskAction `
        -Execute $python `
        -Argument ('"{0}" --periodo {1}' -f $runner, $job.Period) `
        -WorkingDirectory $backend
    $trigger = New-ScheduledTaskTrigger -Daily -At $job.At
    Register-ScheduledTask `
        -TaskName $job.Name `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $taskPrincipal `
        -Description 'Nexus Job Hunter: rodada diaria com despertar do computador.' `
        -Force | Out-Null

    if (Test-Path -LiteralPath (Join-Path $root 'AGENT_DISABLED.flag')) {
        Disable-ScheduledTask -TaskName $job.Name | Out-Null
    }
    Write-Output ("Tarefa configurada: {0} as {1}" -f $job.Name, $job.At.ToString('HH:mm'))
}

Write-Output 'As duas tarefas podem despertar o PC da suspensao/hibernacao.'
Write-Output 'Modo interativo: nao foi solicitada nem armazenada senha.'
Write-Output 'O Windows precisa manter sua sessao conectada; use Hibernar, nao Desligar.'

