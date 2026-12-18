@echo off
REM Regera o WaspFiber.exe a partir do waspfiber.py (opcional - o .exe
REM ja vem pronto). Precisa de Python instalado com "Add Python to PATH".
setlocal
cd /d "%~dp0"
python -m pip install pyinstaller || goto :erro
python -m PyInstaller --noconfirm --onefile --windowed --noupx --name WaspFiber --icon waspfiber.ico --add-data "waspfiber.ico;." ^
  --hidden-import waspfiber_ui --hidden-import waspfiber_icones --hidden-import waspfiber_mapa --hidden-import waspfiber_nuvem --hidden-import waspfiber_atualizar --hidden-import waspfiber_kml ^
  --exclude-module matplotlib --exclude-module numpy --exclude-module PIL waspfiber.py || goto :erro
echo.
echo Pronto: dist\WaspFiber.exe
pause
exit /b 0
:erro
echo.
echo Falhou - leia a mensagem acima.
pause
exit /b 1
