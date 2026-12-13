@echo off
cd /d %~dp0
echo Starting your machine on this computer only...
python -m personal_machine serve --port 8765 --open
pause
