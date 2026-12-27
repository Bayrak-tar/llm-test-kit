@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\llmtest.exe (
  echo Ilk kurulum yapiliyor...
  python -m venv .venv || goto hata
  .venv\Scripts\python -m pip install -q -e . || goto hata
)
.venv\Scripts\llmtest app
if errorlevel 1 goto hata
exit /b 0
:hata
echo.
echo Program baslatilamadi. Nedeni yukarida yaziyor.
pause
exit /b 1
