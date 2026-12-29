@echo off
set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" winget install -e --id Ollama.Ollama
if not exist "%OLLAMA%" (
  echo Ollama is not installed. Download it manually from https://ollama.com/download
  pause
  exit /b 1
)
timeout /t 10
"%OLLAMA%" pull qwen2.5:3b
if errorlevel 1 (echo Could not download the model. Open the Ollama app, then run this file again.) else (echo Done. Run run.bat again.)
pause
