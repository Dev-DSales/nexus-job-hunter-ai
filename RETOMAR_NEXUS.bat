@echo off
cd /d "%~dp0"
if exist AGENT_DISABLED.flag del /q AGENT_DISABLED.flag
schtasks /Change /TN NexusJobHunter_Rodada_Manha /Enable >nul 2>&1
schtasks /Change /TN NexusJobHunter_Rodada_Tarde /Enable >nul 2>&1
echo Nexus retomado.
