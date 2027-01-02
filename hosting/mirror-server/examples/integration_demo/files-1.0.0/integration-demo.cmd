@echo off
setlocal
echo integration-demo 1.0.0
if not defined WCR_DEMO_HOME set "WCR_DEMO_HOME=(not set, open a new terminal)"
echo WCR_DEMO_HOME=%WCR_DEMO_HOME%
if "%~1"=="--pause" pause
