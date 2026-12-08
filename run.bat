@echo off
rem Bank statement ledger: makes .venv on first run, installs the tool, then opens the app in your browser.
rem With arguments they go to bankledger instead, e.g.  run.bat convert statement.pdf --account "Current account"
cd /d "%~dp0"
if not exist .venv\Scripts\bankledger.exe (
  echo First start: setting up, this takes a minute or two...
  if not exist .venv ( py -3 -m venv .venv 2>nul || python -m venv .venv )
  if not exist .venv\Scripts\python.exe (
    echo Python 3.10 or newer is needed. Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
    pause
    exit /b 1
  )
  .venv\Scripts\python -m pip install --quiet --upgrade pip
  .venv\Scripts\python -m pip install --quiet .
)
if "%~1"=="" (
  .venv\Scripts\bankledger app
) else (
  .venv\Scripts\bankledger %*
)
if errorlevel 1 pause
