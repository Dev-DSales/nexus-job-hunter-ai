@echo off
setlocal
set "NEXUS_ROOT=%~dp0"

>"%NEXUS_ROOT%\AGENT_DISABLED.flag" echo Nexus pausado
if errorlevel 1 (
  echo ERRO: nao foi possivel criar o sinal de pausa.
  exit /b 1
)

schtasks /Change /TN "NexusJobHunter_Rodada_Manha" /Disable
if errorlevel 1 (
  echo ERRO: tarefa da manha nao encontrada. Execute INSTALAR_CONTROLES_NEXUS.bat.
  exit /b 1
)
schtasks /Change /TN "NexusJobHunter_Rodada_Tarde" /Disable
if errorlevel 1 (
  echo ERRO: tarefa da tarde nao encontrada. Execute INSTALAR_CONTROLES_NEXUS.bat.
  exit /b 1
)

echo.
echo NEXUS PAUSADO. As duas rodadas ficam desligadas mesmo depois de reiniciar o PC.
echo E-mails ja enviados permanecem na sua caixa.

