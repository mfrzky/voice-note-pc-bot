# Voice-note PC control

Control a Windows PC from your phone by sending a Telegram voice note or text.

- Speech to text: faster-whisper (`small` model, runs on CPU)
- Intent and tool calling: Ollama (`qwen2.5:3b` by default, override with `OLLAMA_MODEL`)
- Actions: open or close apps, search Google or YouTube, volume, lock screen, shutdown, screenshot

## Safety
- Only the Telegram user in `ALLOWED_ID` is served, in private chats only
- Forwarded messages are ignored
- Shutdown needs a typed or spoken "ya matikan" within 60 seconds, handled without the model

## Setup
1. Run `pasang-ollama.bat` to install Ollama and pull the model.
2. Create a bot with @BotFather, then put `BOT_TOKEN` in `.env`.
3. Run `jalankan.bat`. Send the bot a message to get your ID, set `ALLOWED_ID`, and restart.

The bot replies in Indonesian.
