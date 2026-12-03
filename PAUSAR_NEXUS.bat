@echo off
cd /d "%~dp0"
type nul > AGENT_DISABLED.flag
echo Nexus pausado. Execute RETOMAR_NEXUS.bat para continuar.
