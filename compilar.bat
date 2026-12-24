@echo off
cd /d "%~dp0"
python -m venv .venv || goto error
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt pyinstaller || goto error
python -c "import acceso_directo as a; a.save_ico('luces.ico')" || goto error
pyinstaller --noconfirm --clean luces.spec || goto error
echo.
echo Programa creado en dist\SleeveSync\SleeveSync.exe
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
  echo Inno Setup 6 no encontrado: no se creo el instalador.
  goto end
)
"%ISCC%" instalador.iss || goto error
echo Instalador creado en la carpeta salida
goto end
:error
echo.
echo Hubo un error. Copia el texto de arriba.
:end
pause
