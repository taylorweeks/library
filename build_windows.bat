@echo off
rem Builds "T-Studio.exe" on this PC. Everything it downloads stays in the .build folder next to it.
setlocal
cd /d "%~dp0"
if not exist shell.py (
  echo Unzip the whole folder first, then run this file from inside it.
  goto failed
)

echo 1/4  Getting the build tools
set "UV=uv"
where uv >nul 2>nul
if not errorlevel 1 goto have_uv
set "UV=%CD%\.build\uv\uv.exe"
if exist "%UV%" goto have_uv
set "UV_UNMANAGED_INSTALL=%CD%\.build\uv"
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if not exist "%UV%" goto failed
:have_uv
set "UV_PYTHON_INSTALL_DIR=%CD%\.build\python"
set "PYTHONUTF8=1"
"%UV%" venv --quiet --clear --managed-python --python 3.13 .build\venv || goto failed
"%UV%" pip install --quiet --upgrade --python .build\venv\Scripts\python.exe -r requirements.txt || goto failed

echo 2/4  Testing the parts
.build\venv\Scripts\python.exe tests\test_app.py > .build\tests.txt 2>&1
if not errorlevel 1 .build\venv\Scripts\python.exe tests\test_updater.py >> .build\tests.txt 2>&1
if errorlevel 1 (
  type .build\tests.txt
  goto failed
)

echo 3/4  Building the app (a few minutes)
.build\venv\Scripts\pyinstaller.exe --noconfirm --log-level WARN --distpath dist --workpath .build\work App.spec > .build\build.txt 2>&1
if errorlevel 1 (
  type .build\build.txt
  goto failed
)

echo 4/4  Testing the finished app
if exist .build\self-test.txt del .build\self-test.txt
start "" /wait "dist\T-Studio.exe" --self-test "%CD%\.build\self-test.txt"
set "RESULT=%ERRORLEVEL%"
if exist .build\self-test.txt type .build\self-test.txt
if not "%RESULT%"=="0" goto failed

echo.
echo Done. Your app is dist\T-Studio.exe - you can move it anywhere.
if not defined CI (
  explorer /select,"%CD%\dist\T-Studio.exe"
  pause
)
exit /b 0

:failed
echo.
echo The build stopped before it finished. The lines above say why.
if not defined CI pause
exit /b 1
