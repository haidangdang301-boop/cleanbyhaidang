@echo off
powershell -NoProfile -Command "Start-Process -FilePath '%~dp0CleanScan.bat' -Verb RunAs"
