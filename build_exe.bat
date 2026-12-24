@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==================================================
echo   BookPDF Studio - Сборка Windows .exe (PyInstaller)
echo ==================================================

if not exist ".venv\Scripts\python.exe" (
    echo Сначала создаём окружение...
    call run.bat --setup-only 2>nul
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

".venv\Scripts\python.exe" -m pip install pyinstaller
".venv\Scripts\pyinstaller.exe" --noconfirm --clean BookPDFStudio.spec

if %errorlevel% neq 0 (
    echo ОШИБКА сборки .exe!
    pause
    exit /b 1
)

echo.
echo Готово! Приложение собрано в папку: dist\BookPDFStudio\BookPDFStudio.exe
pause
endlocal
