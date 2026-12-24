@echo off
rem Se ejecuta desde la carpeta principal del proyecto
cd /d "%~dp0.."
python -m venv .venv || goto error
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller || goto error
python -c "import sys; sys.path.insert(0, 'src'); import shortcuts as s; s.save_ico('packaging/sleevesync.ico')" || goto error
pyinstaller --noconfirm --clean packaging\sleevesync.spec || goto error
echo.
echo Programa creado en dist\SleeveSync\SleeveSync.exe
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo Inno Setup 6 no encontrado: no se creo el instalador.
  goto end
)
"%ISCC%" packaging\installer.iss || goto error
echo Instalador creado en la carpeta release
goto end
:error
echo.
echo Hubo un error. Copia el texto de arriba.
:end
pause
