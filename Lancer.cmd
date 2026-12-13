@echo off
setlocal
set "JHR_PLIAGE_VENV=%LOCALAPPDATA%\JHR\PliageDemo\venv"
if not exist "%JHR_PLIAGE_VENV%\Scripts\python.exe" (
    py -3.13 -m venv "%JHR_PLIAGE_VENV%"
    if errorlevel 1 goto failed
)
"%JHR_PLIAGE_VENV%\Scripts\python.exe" -B -c "import PySide6, vtkmodules.vtkRenderingCore, OCP.STEPControl, ezdxf, manifold3d, reportlab, pypdfium2" >nul 2>&1
if errorlevel 1 (
    "%JHR_PLIAGE_VENV%\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 goto failed
)
"%JHR_PLIAGE_VENV%\Scripts\python.exe" -B "%~dp0jhr_bend.py" %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo Le simulateur n'a pas pu demarrer. Voir le message ci-dessus.
pause
exit /b 1
