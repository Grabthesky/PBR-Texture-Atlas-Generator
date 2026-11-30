@echo off
setlocal
cd /d "%~dp0"
rem Builds the packaged application and, when Inno Setup is installed, the installer.
rem   build_windows.bat                full build (runs the tests first)
rem   build_windows.bat --skip-tests   faster

if not exist .venv (
    py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip --quiet
python -m pip install -r requirements-build.txt --quiet || goto :fail

for /f %%v in ('python -c "import pbr_atlas;print(pbr_atlas.__version__)"') do set VERSION=%%v
echo === Building PBR Texture Atlas Generator %VERSION% ===

if /i not "%~1"=="--skip-tests" (
    echo --- Running the automated tests
    python -m pytest -q || goto :fail
)

echo --- Packaging with PyInstaller
python packaging\make_version_info.py || goto :fail
python -m PyInstaller --noconfirm --clean pbr_atlas.spec || goto :fail

echo --- Self-test of the packaged application
start /wait "" "dist\PBRAtlasGenerator\PBRAtlasGenerator.exe" --selftest
if errorlevel 1 (
    echo The packaged application failed its self-test. See %APPDATA%\PBRAtlasGenerator\selftest.log
    goto :fail
)

echo --- Portable zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\PBRAtlasGenerator' -DestinationPath 'dist\PBRAtlasGenerator-%VERSION%-portable.zip' -Force" || goto :fail

set "ISCC="
where iscc >nul 2>nul && set "ISCC=iscc"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe"
if defined ISCC (
    echo --- Building the installer
    "%ISCC%" /DMyAppVersion=%VERSION% installer\PBRAtlasGenerator.iss || goto :fail
) else (
    echo Inno Setup was not found: the installer was skipped. Install it from jrsoftware.org to get it.
)

echo.
echo === Done ===
echo   Folder   : dist\PBRAtlasGenerator\PBRAtlasGenerator.exe
echo   Portable : dist\PBRAtlasGenerator-%VERSION%-portable.zip
if defined ISCC echo   Installer: dist\installer\PBRAtlasGenerator-Setup-%VERSION%.exe
exit /b 0

:fail
echo.
echo *** BUILD FAILED ***
exit /b 1
