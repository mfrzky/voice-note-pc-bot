@echo off
set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" winget install -e --id Ollama.Ollama
if not exist "%OLLAMA%" (
  echo Ollama belum terpasang. Unduh manual dari https://ollama.com/download
  pause
  exit /b 1
)
timeout /t 10
"%OLLAMA%" pull qwen2.5:3b
if errorlevel 1 (echo Gagal mengambil model. Buka aplikasi Ollama lalu jalankan file ini lagi.) else (echo Selesai. Jalankan ulang jalankan.bat.)
pause
