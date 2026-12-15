@echo off
cd /d "%~dp0"
python scripts\screen_live_detect.py --weights models\signboard_yolov8n_v2.pt --conf 0.20 --imgsz 800
pause
