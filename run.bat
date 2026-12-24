@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==================================================
echo   BookPDF Studio - Запуск приложения
echo ==================================================

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Создаю виртуальное окружение Python...
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
    if %errorlevel% neq 0 (
        echo.
        echo ОШИБКА: Python 3.12+ не найден в системе!
        echo Скачайте Python с https://www.python.org/downloads/
        echo При установке обязательно поставьте галочку "Add python.exe to PATH".
        pause
        exit /b 1
    )
    echo [2/3] Устанавливаю зависимости (только при первом запуске)...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo.
        echo ОШИБКА при установке зависимостей. Проверьте интернет-соединение.
        pause
        exit /b 1
    )
)

echo [3/3] Запускаю BookPDF Studio...
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py %*
) else (
    ".venv\Scripts\python.exe" main.py %*
)
endlocal
