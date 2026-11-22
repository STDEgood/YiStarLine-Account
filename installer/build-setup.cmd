@echo off
rem Build the distributable Setup package (offline, no external tools).
setlocal EnableExtensions
cd /d "%~dp0.."

set "ROOT=%CD%"
set "DIST=%ROOT%\dist"
set "STAGE=%DIST%\stage\YiStarLineAccount"
set "ZIP=%DIST%\YiStarLine Account Unified App Setup.zip"
set "EXE=%DIST%\YiStarLine Account Unified App Setup.exe"
set "PAYLOAD=%DIST%\payload.zip"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

echo.
echo  YiStarLine Account Unified App - package build
echo.

if exist "%DIST%" rmdir /s /q "%DIST%"
mkdir "%STAGE%"

echo [0/6] python runtime
if not exist "runtime\python\python.exe" (
  echo   downloading portable Python 3.13 ...
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "New-Item -ItemType Directory -Force 'runtime' | Out-Null; Invoke-WebRequest 'https://www.python.org/ftp/python/3.13.0/python-3.13.0-embed-amd64.zip' -OutFile 'runtime\py.zip'; Expand-Archive 'runtime\py.zip' 'runtime\python' -Force; Remove-Item 'runtime\py.zip'"
)
if not exist "runtime\python\python.exe" (
  echo   WARNING: portable runtime missing, package will require Python on the target machine
)

echo [1/6] copying files
for %%D in (app web desktop run integration installer docs runtime) do (
  xcopy "%%D" "%STAGE%\%%D\" /E /I /Y /Q >nul
)
copy /y "README.md" "%STAGE%\README.md" >nul
copy /y "YiStarLine Account Unified App.exe" "%STAGE%\" >nul
copy /y "YiStarLine Account Unified App.exe.config" "%STAGE%\" >nul

> "%STAGE%\Setup.cmd" echo @echo off
>>"%STAGE%\Setup.cmd" echo cd /d "%%~dp0"
>>"%STAGE%\Setup.cmd" echo powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%%~dp0installer\install.ps1"
>>"%STAGE%\Setup.cmd" echo pause

echo [2/6] creating zip
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Compress-Archive -Path '%STAGE%' -DestinationPath '%ZIP%' -CompressionLevel Optimal -Force"
if not exist "%ZIP%" ( echo  zip build FAILED & exit /b 1 )

echo [3/6] compiling self-extracting setup host
if not exist "%CSC%" ( echo  csc not found, skipping exe & goto :summary )
copy /y "%ZIP%" "%PAYLOAD%" >nul
"%CSC%" /nologo /target:winexe /optimize+ "/out:%EXE%" "/resource:%PAYLOAD%,payload.zip" ^
  /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll ^
  installer\SetupHost.cs
if errorlevel 1 ( echo  exe build FAILED & del "%PAYLOAD%" & goto :summary )
del "%PAYLOAD%"

:summary
echo [4/6] cleanup stage
rmdir /s /q "%DIST%\stage"

echo [5/6] done
for %%F in ("%ZIP%") do echo  Package (zip): %%~fF  (%%~zF bytes)
if exist "%EXE%" for %%F in ("%EXE%") do echo  Setup  (exe): %%~fF  (%%~zF bytes)
echo.
