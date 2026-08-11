@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM ==============================
REM FFmpeg MCP Windows build script
REM ==============================

set "pkgname=ffmpeg"
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
if errorlevel 1 exit /b 1

REM -------------------------------
REM 0. Check or create conda environment
REM -------------------------------
echo Checking conda environment: %pkgname%
conda env list | findstr /R /C:"^%pkgname% " >nul 2>&1
if errorlevel 1 (
    echo Environment does not exist. Creating %pkgname%...
    call conda create -y -n %pkgname% python=3.10.19
    if errorlevel 1 exit /b 1
) else (
    echo Environment already exists.
)

REM -------------------------------
REM 1. Activate conda environment
REM -------------------------------
echo Activating conda environment: %pkgname%
call conda activate %pkgname%
if errorlevel 1 (
    echo [ERROR] Failed to activate conda environment.
    exit /b 1
)
echo Conda environment activated.
echo.

REM -------------------------------
REM 2. Check Python version
REM -------------------------------
echo Checking Python version...
python -c "import sys; exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.10 or later is required.
    exit /b 1
)
python --version
echo.

REM -------------------------------
REM 3. Install build dependency
REM -------------------------------
echo Installing PyInstaller...
python -m pip install -U pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 exit /b 1
echo PyInstaller installed.
echo.

REM -------------------------------
REM 3.1 Download Windows x64 FFmpeg runtime
REM -------------------------------
set "FFMPEG_URL=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
set "FFMPEG_ARCHIVE=%TEMP%\ffmpeg-master-latest-win64-gpl.zip"
set "FFMPEG_EXTRACT_DIR=%TEMP%\ffmpeg-win64-gpl"

echo Preparing Windows x64 FFmpeg runtime...

if exist "%FFMPEG_EXTRACT_DIR%" (
    rmdir /s /q "%FFMPEG_EXTRACT_DIR%"
)

REM Reuse the archive when it already exists.
if not exist "%FFMPEG_ARCHIVE%" (
    echo Downloading FFmpeg Windows x64 GPL build...
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "Invoke-WebRequest -Uri '!FFMPEG_URL!' -OutFile '!FFMPEG_ARCHIVE!'"
    if errorlevel 1 (
        echo [ERROR] Failed to download FFmpeg runtime.
        exit /b 1
    )
) else (
    echo FFmpeg archive already exists:
    echo %FFMPEG_ARCHIVE%
)

if not exist "%FFMPEG_ARCHIVE%" (
    echo [ERROR] FFmpeg archive was not downloaded.
    exit /b 1
)

REM -------------------------------
REM 3.2 Extract Windows FFmpeg runtime
REM -------------------------------
echo Extracting FFmpeg runtime...
mkdir "%FFMPEG_EXTRACT_DIR%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "Expand-Archive -LiteralPath '!FFMPEG_ARCHIVE!' -DestinationPath '!FFMPEG_EXTRACT_DIR!' -Force"
if errorlevel 1 (
    echo [ERROR] Failed to extract FFmpeg runtime.
    exit /b 1
)

REM -------------------------------
REM 3.3 Find ffmpeg.exe and ffprobe.exe
REM -------------------------------
set "FFMPEG_RUNTIME_DIR="
for /f "delims=" %%F in ('where /r "%FFMPEG_EXTRACT_DIR%" ffmpeg.exe 2^>nul') do (
    if not defined FFMPEG_RUNTIME_DIR (
        set "FFMPEG_RUNTIME_DIR=%%~dpF"
    )
)

if not defined FFMPEG_RUNTIME_DIR (
    echo [ERROR] ffmpeg.exe was not found after extraction.
    exit /b 1
)

if not exist "!FFMPEG_RUNTIME_DIR!ffmpeg.exe" (
    echo [ERROR] ffmpeg.exe was not found.
    exit /b 1
)

if not exist "!FFMPEG_RUNTIME_DIR!ffprobe.exe" (
    echo [ERROR] ffprobe.exe was not found.
    exit /b 1
)

echo FFmpeg runtime found:
echo !FFMPEG_RUNTIME_DIR!
"!FFMPEG_RUNTIME_DIR!ffmpeg.exe" -version | findstr /B /C:"ffmpeg version"
"!FFMPEG_RUNTIME_DIR!ffprobe.exe" -version | findstr /B /C:"ffprobe version"
echo.

REM -------------------------------
REM 4. Build Windows MCP executable
REM -------------------------------
echo Building Windows MCP executable...

if exist "%SCRIPT_DIR%dist" (
    rmdir /s /q "%SCRIPT_DIR%dist"
)
if exist "%SCRIPT_DIR%build" (
    rmdir /s /q "%SCRIPT_DIR%build"
)
if exist "%SCRIPT_DIR%%pkgname%win.spec" (
    del /f /q "%SCRIPT_DIR%%pkgname%win.spec"
)

pyinstaller --noconfirm --clean --onefile ^
    --exclude-module tkinter ^
    --exclude-module unittest ^
    --exclude-module test ^
    --exclude-module pydoc ^
    --exclude-module idlelib ^
    --exclude-module distutils ^
    --exclude-module setuptools ^
    --exclude-module wheel ^
    --exclude-module doctest ^
    --exclude-module ensurepip ^
    --exclude-module turtle ^
    --exclude-module sqlite3 ^
    --exclude-module difflib ^
    --exclude-module profile ^
    --exclude-module pstats ^
    --exclude-module bdb ^
    --runtime-tmpdir "./temp" ^
    --name "%pkgname%win" ^
    __main__.py

if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

if not exist "%SCRIPT_DIR%dist\%pkgname%win.exe" (
    echo [ERROR] dist\%pkgname%win.exe was not generated.
    exit /b 1
)

echo Build completed.
echo.

REM -------------------------------
REM 5. Check package files
REM -------------------------------
if not exist "!FFMPEG_RUNTIME_DIR!ffmpeg.exe" (
    echo [ERROR] ffmpeg.exe was not found.
    exit /b 1
)
if not exist "!FFMPEG_RUNTIME_DIR!ffprobe.exe" (
    echo [ERROR] ffprobe.exe was not found.
    exit /b 1
)
if not exist "%SCRIPT_DIR%%pkgname%.md" (
    echo [ERROR] %pkgname%.md was not found.
    exit /b 1
)
if not exist "%SCRIPT_DIR%ToolSetIcon.png" (
    echo [ERROR] ToolSetIcon.png was not found.
    exit /b 1
)

REM -------------------------------
REM 6. Create staging directory
REM -------------------------------
echo Preparing package files...
set "ZIP_EXE=%SCRIPT_DIR%..\zip\zip.exe"
set "ZIP_FILE=%SCRIPT_DIR%%pkgname%.zip"
set "STAGE_DIR=%TEMP%\%pkgname%-package-stage-win"

if not exist "%ZIP_EXE%" (
    echo [ERROR] ZIP tool was not found:
    echo %ZIP_EXE%
    exit /b 1
)

if exist "%STAGE_DIR%" (
    rmdir /s /q "%STAGE_DIR%"
)
mkdir "%STAGE_DIR%"
if errorlevel 1 (
    echo [ERROR] Failed to create staging directory.
    exit /b 1
)

REM -------------------------------
REM 7. Copy MCP executable
REM -------------------------------
echo Copying MCP executable...
copy /y ^
    "%SCRIPT_DIR%dist\%pkgname%win.exe" ^
    "%STAGE_DIR%\%pkgname%win.exe" >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy %pkgname%win.exe.
    exit /b 1
)

REM -------------------------------
REM 7.1 Copy Windows FFmpeg runtime
REM -------------------------------
echo Copying Windows FFmpeg runtime...
mkdir "%STAGE_DIR%\run\windows-x64" >nul 2>&1

copy /y ^
    "!FFMPEG_RUNTIME_DIR!ffmpeg.exe" ^
    "%STAGE_DIR%\run\windows-x64\ffmpeg.exe" >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy ffmpeg.exe.
    exit /b 1
)

copy /y ^
    "!FFMPEG_RUNTIME_DIR!ffprobe.exe" ^
    "%STAGE_DIR%\run\windows-x64\ffprobe.exe" >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy ffprobe.exe.
    exit /b 1
)

REM -------------------------------
REM 7.2 Copy icon
REM -------------------------------
copy /y ^
    "%SCRIPT_DIR%ToolSetIcon.png" ^
    "%STAGE_DIR%\ToolSetIcon.png" >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy ToolSetIcon.png.
    exit /b 1
)

REM -------------------------------
REM 7.3 Copy common MD
REM -------------------------------
copy /y ^
    "%SCRIPT_DIR%%pkgname%.md" ^
    "%STAGE_DIR%\%pkgname%.md" >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy %pkgname%.md.
    exit /b 1
)

REM -------------------------------
REM 7.4 Copy licenses
REM -------------------------------
if exist "%SCRIPT_DIR%licenses\." (
    xcopy ^
        "%SCRIPT_DIR%licenses\*" ^
        "%STAGE_DIR%\licenses\" ^
        /E /I /H /Y >nul
)
if exist "%SCRIPT_DIR%LICENSE" (
    copy /y ^
        "%SCRIPT_DIR%LICENSE" ^
        "%STAGE_DIR%\LICENSE" >nul
)

REM -------------------------------
REM 8. Verify staging directory
REM -------------------------------
echo.
echo ========================================
echo Package staging directory:
echo %STAGE_DIR%
echo ========================================
echo.
dir /s /b "%STAGE_DIR%"
echo.

if not exist "%STAGE_DIR%\%pkgname%win.exe" (
    echo [ERROR] %pkgname%win.exe is missing.
    exit /b 1
)
if not exist "%STAGE_DIR%\run\windows-x64\ffmpeg.exe" (
    echo [ERROR] bundled ffmpeg.exe is missing.
    exit /b 1
)
if not exist "%STAGE_DIR%\run\windows-x64\ffprobe.exe" (
    echo [ERROR] bundled ffprobe.exe is missing.
    exit /b 1
)
if not exist "%STAGE_DIR%\ToolSetIcon.png" (
    echo [ERROR] ToolSetIcon.png is missing.
    exit /b 1
)
if not exist "%STAGE_DIR%\%pkgname%.md" (
    echo [ERROR] %pkgname%.md is missing.
    exit /b 1
)

REM -------------------------------
REM 9. Create Windows ZIP package
REM -------------------------------
echo Creating Windows ZIP package...
if exist "%ZIP_FILE%" (
    del /f /q "%ZIP_FILE%"
)

"%ZIP_EXE%" ^
    "%ZIP_FILE%" ^
    "%STAGE_DIR%" ^
    "%SCRIPT_DIR%%pkgname%.md"

if errorlevel 1 (
    echo [ERROR] ZIP creation failed.
    exit /b 1
)

if not exist "%ZIP_FILE%" (
    echo [ERROR] ZIP file was not generated.
    exit /b 1
)

echo.
echo Package created successfully:
echo %ZIP_FILE%
echo.
echo Windows executable: %pkgname%win.exe
echo Bundled runtime: run\windows-x64\ffmpeg.exe + ffprobe.exe
echo ==============================
echo.
pause
