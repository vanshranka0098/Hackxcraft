@echo off
title MARGDARSHAK Live Camera - Zebra Crossing Detection
color 0A

:: Clear screen
cls

echo ==========================================
echo MARGDARSHAK Zebra Crossing - Live Camera
echo ==========================================
echo.
echo Using trained model: runs/train/zebra_crossing_exp2/weights/best.pt
echo Model classes: clear_zebra_crossing, faded_zebra_crossing
echo.
echo.
echo Initializing live camera inference...
echo.

:: Resolve the batch file's directory drive and path
:: %~dp0 gives the drive and path of this batch file, including trailing backslash
set BATCH_DIR=%~dp0

:: Define Python executable using absolute path constructed from %~dp0
:: %~dp0 already has trailing backslash, so %~dp0.venv-windows\Scripts\python.exe is correct
set PYTHON_EXE=%~dp0.venv-windows\Scripts\python.exe

:: Define inference script using absolute path from %~dp0
set INFERENCE_SCRIPT=%~dp0live_camera_inference.py

:: Check if Python executable exists using if exist with correct CMD syntax
:: Use double quotes around the path to handle spaces in directory names
if not exist "%PYTHON_EXE%" (
    echo.
    echo ERROR: Python executable not found: %PYTHON_EXE%
    echo.
    echo Ensure the .venv-windows virtual environment exists in the same folder as this batch file.
    echo It was created using Python 3.14.7 from C:\Users\vansh\AppData\Local\Programs\Python\Python314
    echo and contains ultralytics, torch, and opencv-python.
    echo
    exit /b 1
)

:: Check if inference script exists using if exist with correct CMD syntax
if not exist "%INFERENCE_SCRIPT%" (
    echo.
    echo ERROR: Inference script not found: %INFERENCE_SCRIPT%
    echo.
    exit /b 1
)

:: Change working directory to the annotation-studio folder so relative paths resolve
:: %~dp0 already points here, but we ensure we're in the right place
pushd "%~dp0"

:: Run Python using the absolute executable path, passing the absolute script path
:: Quote the paths to handle spaces in directory names
echo.
echo Starting MARGDARSHAK live inference...
echo Please ensure DroidCam is running on Windows with your Android phone connected.
echo.
echo.

"%PYTHON_EXE%" "%INFERENCE_SCRIPT%"

:: Restore previous working directory
popd

:: After the script ends
echo.
echo.
echo MARGDARSHAK live inference stopped.
echo.
pause