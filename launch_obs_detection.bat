@echo off
cd /d "%~dp0"
python scripts\screen_live_detect.py --weights models\best.pt --conf 0.30 --imgsz 640
pause
