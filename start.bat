@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "main.py" %*
    exit /b 0
)

echo ========================================================
echo   LyricSync Studio - Ilk Kurulum Baslatiliyor
echo ========================================================
echo.

set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 --version >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=py -3"
)

if "%PY_CMD%"=="" (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python --version >nul 2>&1
        if %errorlevel%==0 set "PY_CMD=python"
    )
)

if "%PY_CMD%"=="" (
    echo [HATA] Bilgisayarinizda Python 3 bulunamadi!
    echo.
    echo Lutfen su adresten Python 3.11 veya ustunu indirip kurun:
    echo   https://www.python.org/downloads/
    echo.
    echo ONEMLI: Kurulum ekraninin en altindaki
    echo   "Add python.exe to PATH" kutucugunu mutlaka isaretleyin!
    echo Kurulum bittikten sonra start.bat dosyasina tekrar cift tiklayin.
    echo.
    pause
    exit /b 1
)

echo [1/3] Sanal ortam (.venv) olusturuluyor...
%PY_CMD% -m venv .venv
if errorlevel 1 (
    echo [HATA] Sanal ortam olusturulamadi. Python kurulumunuzu kontrol edin.
    pause
    exit /b 1
)

echo [2/3] Gerekli paketler kuruluyor (bu islem 30-60 saniye surebilir)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [HATA] Paketler kurulamadi. Internet baglantinizi kontrol edip tekrar deneyin.
    pause
    exit /b 1
)

echo.
echo [3/3] Kurulum tamamlandi! LyricSync Studio aciliyor...
start "" ".venv\Scripts\pythonw.exe" "main.py" %*
exit /b 0
