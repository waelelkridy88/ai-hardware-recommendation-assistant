@echo off
rem Runs every check of the store assistant, one after another, and saves the results.
rem
rem   run_checks.bat                 all checks, about 45 minutes
rem   run_checks.bat quick           only the checks without the model (1 and 5), under a minute
rem   run_checks.bat conversations   one check: unit, conversations, scenarios, holdout,
rem                                  relevance, safety or questions
rem
rem   1 unit           unit tests                              no model
rem   2 conversations  24 full conversations                   about 15 minutes
rem   3 scenarios      reading messages, 32 scenarios          about 10 minutes
rem   4 holdout        reading messages, 12 held-out ones      about 4 minutes
rem   5 relevance      do the products fit? uses 3 and 4       no model
rem   6 safety         28 attacks and misuse cases             about 10 minutes
rem   7 questions      22 questions about shown products       about 5 minutes
rem
rem A failed check does not stop the others. Output: eval\results\checks-<date>\ with one log
rem per check and SUMMARY.txt. Needs PostgreSQL and Ollama (start.bat starts both).
rem Do not use the chat while this runs: they share one model.
rem To stop, press Ctrl+C. The checks that already finished keep their results.

setlocal
cd /d "%~dp0"
title Store assistant - checks

set "MODEL=qwen3:4b-instruct-2507-q4_K_M"
set "OLLAMA_URL=http://127.0.0.1:11434"
set "PYTHONUNBUFFERED=1"
set "PYTHONIOENCODING=utf-8"
set "FAILED="
set "RAN="
set "ONLY=%~1"
if "%ONLY%"=="" set "ONLY=all"
for %%N in (all quick unit conversations scenarios holdout relevance safety questions) do if /i "%ONLY%"=="%%N" goto known
echo ERROR: Unknown check "%ONLY%". Use: all, quick, unit, conversations, scenarios, holdout,
echo        relevance, safety or questions.
exit /b 2
:known

rem --- Requirements ------------------------------------------------------------
where uv >nul 2>&1 || goto no_uv
if not exist ".env" goto no_env
netstat -ano | findstr /C:"LISTENING" | findstr /C:":5432 " >nul || goto no_db
if /i "%ONLY%"=="quick" goto ready
if /i "%ONLY%"=="unit" goto ready
if /i "%ONLY%"=="relevance" goto ready
curl -s -f -o nul -m 5 "%OLLAMA_URL%/api/version" || goto no_ollama
ollama list | findstr /C:"%MODEL%" >nul || goto no_model
:ready

for /f %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%T"
set "OUT=eval\results\checks-%STAMP%"
mkdir "%OUT%" || goto no_folder
set "SUMMARY=%OUT%\SUMMARY.txt"
> "%SUMMARY%" echo Checks "%ONLY%", started %DATE% %TIME%

rem --- Checks ------------------------------------------------------------------
call :check unit          "uv run pytest -q --basetemp eval/results/pytest-temp"
call :check conversations "uv run eval/run_conversation_eval.py"
call :check scenarios     "uv run eval/run_extraction_eval.py --model %MODEL%"
call :check holdout       "uv run eval/run_extraction_eval.py --model %MODEL% --scenarios eval/holdout.yaml"
call :check relevance     "uv run eval/run_relevance.py"
call :check safety        "uv run eval/run_safety_eval.py"
call :check questions     "uv run eval/run_question_eval.py"

rem --- Result ------------------------------------------------------------------
echo.
echo ============================================================
echo Finished. Read the results in:
echo   %CD%\%SUMMARY%
if defined FAILED echo Ended with an error code:%FAILED%
if defined FAILED >> "%SUMMARY%" echo Ended with an error code:%FAILED%
echo ============================================================
pause
if defined FAILED exit /b 1
exit /b 0

rem --- Helpers -----------------------------------------------------------------
rem :check NAME "COMMAND" - runs it if selected, shows the output and saves it
:check
if /i "%ONLY%"=="all" goto run
if /i "%ONLY%"=="%~1" goto run
if /i not "%ONLY%"=="quick" exit /b 0
if /i "%~1"=="unit" goto run
if /i "%~1"=="relevance" goto run
exit /b 0
:run
echo.
echo ============================================================
echo %~1   started %TIME%
echo   %~2
echo ============================================================
set "LOG=%OUT%\%~1.txt"
powershell -NoProfile -Command "$u=New-Object Text.UTF8Encoding $false; [Console]::OutputEncoding=$u; $w=New-Object IO.StreamWriter((Join-Path $PWD $env:LOG),$false,$u); $w.AutoFlush=$true; %~2 2>&1 | ForEach-Object { $l=[string]$_; Write-Host $l; $w.WriteLine($l) }; $c=$LASTEXITCODE; $w.Close(); exit $c"
set "CODE=%ERRORLEVEL%"
if not "%CODE%"=="0" set "FAILED=%FAILED% %~1"
>> "%SUMMARY%" echo.
>> "%SUMMARY%" echo === %~1   exit code %CODE%   finished %TIME%
powershell -NoProfile -Command "$u=New-Object Text.UTF8Encoding $false; $t=[IO.File]::ReadAllLines((Join-Path $PWD $env:LOG),$u); $bad=@($t | Where-Object { $_ -cmatch 'FAIL|Traceback' } | Select-Object -First 40); [IO.File]::AppendAllLines((Join-Path $PWD $env:SUMMARY),[string[]]($bad + '--- last lines' + @($t | Select-Object -Last 16)),$u)"
exit /b 0

rem --- Errors ------------------------------------------------------------------
:no_uv
echo ERROR: uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/
goto stopped
:no_env
echo ERROR: .env is missing. Copy .env.example to .env and set DATABASE_URL.
goto stopped
:no_db
echo ERROR: PostgreSQL does not run. Run start.bat first.
goto stopped
:no_ollama
echo ERROR: Ollama does not answer at %OLLAMA_URL%. Run start.bat first.
goto stopped
:no_model
echo ERROR: The model is not installed. Run: ollama pull %MODEL%
goto stopped
:no_folder
echo ERROR: Could not create the folder %OUT%.
goto stopped
:stopped
pause
exit /b 1
