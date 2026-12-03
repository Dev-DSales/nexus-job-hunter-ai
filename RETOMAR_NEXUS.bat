@echo off
setlocal
set "NEXUS_ROOT=%~dp0"

schtasks /Change /TN "NexusJobHunter_Rodada_Manha" /Enable
if errorlevel 1 (
  echo ERRO: tarefas do Nexus nao encontradas. Execute INSTALAR_CONTROLES_NEXUS.bat primeiro.
  exit /b 1
)
schtasks /Change /TN "NexusJobHunter_Rodada_Tarde" /Enable
if errorlevel 1 (
  echo ERRO: tarefa da tarde nao encontrada. Execute INSTALAR_CONTROLES_NEXUS.bat primeiro.
  exit /b 1
)
if exist "%NEXUS_ROOT%\AGENT_DISABLED.flag" del /f /q "%NEXUS_ROOT%\AGENT_DISABLED.flag"
if exist "%NEXUS_ROOT%\AGENT_DISABLED.flag" (
  echo ERRO: nao foi possivel remover o sinal de pausa.
  exit /b 1
)

py -3 "%NEXUS_ROOT%\backend\executar_nexus_diario.py" --periodo automatico
if errorlevel 1 (
  echo ERRO: nao foi possivel executar a rodada pendente. Confira a pasta logs do projeto.
  exit /b 1
)

echo.
echo NEXUS RETOMADO. As duas tarefas foram reativadas; a rodada pendente inicia agora se houver alguma.

