"""Bot Telegram: ngobrol dengan PC lewat voice note / teks. AI (Ollama) memilih aksinya."""
import asyncio
import ctypes
import io
import json
import logging
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from faster_whisper import WhisperModel
from PIL import ImageGrab
from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters


def baca_env():
    berkas = Path(__file__).with_name(".env")
    if not berkas.exists():
        berkas.write_text("BOT_TOKEN=\nALLOWED_ID=\n", encoding="utf-8")
    data = {}
    for baris in berkas.read_text(encoding="utf-8-sig").splitlines():
        if "=" in baris:
            k, v = baris.split("=", 1)
            data[k.strip()] = v.strip()
    return data


ALIAS = {"vs code": "visual studio code", "vscode": "visual studio code",
         "chrome": "google chrome", "kalkulator": "calculator", "pengaturan": "settings"}


# Tambah situs sendiri di sini: "nama yang diucapkan": "alamat"
SITUS = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "google drive": "https://drive.google.com",
    "whatsapp web": "https://web.whatsapp.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
}


def daftar_aplikasi():
    """Semua aplikasi di Start Menu sebagai (judul, AppID)."""
    hasil = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json"],
        capture_output=True, encoding="utf-8", check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    data = json.loads(hasil.stdout)
    return [(a["Name"], a["AppID"]) for a in data]


def pilih_aplikasi(nama, daftar):
    nama = ALIAS.get(nama, nama)
    cocok = []
    for judul, app_id in daftar:
        j = rapikan(judul)
        if "uninstall" in j:
            continue
        if j == nama:
            return judul, app_id
        if set(nama.split()) <= set(j.split()):
            cocok.append((judul, app_id))
    return min(cocok, key=lambda c: len(c[0])) if cocok else None


def buka(nama):
    if nama in SITUS:
        webbrowser.open(SITUS[nama])
        return f"{nama} dibuka di browser."
    app = pilih_aplikasi(nama, daftar_aplikasi())
    if not app:
        return None
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app[1]])
    return f"{app[0]} dibuka."


def tutup(nama):
    # nama sudah dirapikan (hanya huruf, angka, spasi), aman disisipkan
    skrip = (f"$p = @(Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{nama}*' }}); "
             "$p | ForEach-Object { [void]$_.CloseMainWindow() }; $p.Count")
    hasil = subprocess.run(["powershell", "-NoProfile", "-Command", skrip],
                           capture_output=True, text=True, check=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    jumlah = hasil.stdout.strip()
    if jumlah == "0":
        return f"Tidak ada jendela '{nama}'."
    return f"Meminta {jumlah} jendela '{nama}' untuk ditutup."


def cari(kata):
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(kata))
    return f"Mencari: {kata}"


VOLUME = {"volume naik": (0xAF, 5), "volume turun": (0xAE, 5), "bisukan": (0xAD, 1)}


def volume(tombol, kali):
    for _ in range(kali):
        ctypes.windll.user32.keybd_event(tombol, 0, 0, 0)
        ctypes.windll.user32.keybd_event(tombol, 0, 2, 0)


def kunci():
    if not ctypes.windll.user32.LockWorkStation():
        raise RuntimeError("gagal mengunci layar")


def shutdown(*args):
    subprocess.run(["shutdown", *args], check=True)


def rapikan(teks):
    kata = re.sub(r"[^a-z0-9 ]", " ", teks.lower()).split()
    return " ".join(k for k in kata if k not in {"tolong", "dong", "aplikasi"})


env = baca_env()
model = None
tunggu_konfirmasi = 0.0


def alat(fungsi, keterangan, /, **param):
    return {"type": "function", "function": {"name": fungsi, "description": keterangan, "parameters": {
        "type": "object", "properties": {k: {"type": "string", "description": v} for k, v in param.items()},
        "required": list(param)}}}


ALAT = [
    alat("buka_aplikasi", "Buka aplikasi di PC, atau situs seperti youtube dan gmail.", nama="nama aplikasi/situs"),
    alat("tutup_aplikasi", "Tutup jendela SATU aplikasi tertentu.", nama="nama aplikasi"),
    alat("cari_youtube", "Cari video atau channel di YouTube.", kata_kunci="yang dicari"),
    alat("cari_google", "Cari sesuatu di Google, hasilnya tampil di browser PC.", kata_kunci="yang dicari"),
    alat("atur_volume", "Atur volume PC.", aksi="naik, turun, atau bisukan"),
    alat("kunci_layar", "Kunci layar PC."),
    alat("matikan_pc", "Minta mematikan PC. Pengguna masih harus konfirmasi."),
    alat("kirim_screenshot", "Kirim gambar layar PC ke pengguna."),
]

PETUNJUK = (
    "Kamu asisten di PC Windows milik pengguna, diajak ngobrol lewat HP. Jawab singkat dan santai "
    "dalam bahasa Indonesia. Pakai alat hanya jika pengguna memang meminta aksi; kalau cuma ngobrol "
    "atau bertanya, jawab saja. Jangan menutup atau mematikan apa pun kalau tidak diminta jelas. "
    "Kalau maksudnya tidak jelas, tanya balik. Jangan mengaku sudah melakukan sesuatu tanpa memakai alat. "
    "Kamu tidak bisa melihat isi layar atau membaca file."
)

riwayat = []


async def pakai_alat(update, nama, arg):
    global tunggu_konfirmasi
    teks = rapikan(str(arg.get("nama") or ""))
    kata = str(arg.get("kata_kunci") or "").strip()
    if nama == "buka_aplikasi" and teks:
        return buka(teks) or f"Aplikasi '{teks}' tidak ditemukan."
    if nama == "tutup_aplikasi" and teks:
        if "semua" in teks.split():
            return "Ditolak: hanya bisa menutup satu aplikasi per permintaan."
        return tutup(teks)
    if nama == "cari_youtube" and kata:
        webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(kata))
        return f"Hasil YouTube untuk '{kata}' dibuka."
    if nama == "cari_google" and kata:
        return cari(kata)
    if nama == "atur_volume":
        pilihan = {"naik": "volume naik", "turun": "volume turun", "bisukan": "bisukan"}
        aksi = pilihan.get(rapikan(str(arg.get("aksi") or "")))
        if not aksi:
            return "Aksi volume tidak dikenal."
        volume(*VOLUME[aksi])
        return f"Selesai: {aksi}."
    if nama == "kunci_layar":
        kunci()
        return "Layar dikunci."
    if nama == "matikan_pc":
        tunggu_konfirmasi = time.time() + 60
        return "BELUM dimatikan. Pengguna harus membalas 'ya matikan' dalam 60 detik."
    if nama == "kirim_screenshot":
        buf = io.BytesIO()
        ImageGrab.grab(all_screens=True).save(buf, "PNG")
        buf.seek(0)
        await update.effective_message.reply_document(buf, filename="layar.png")
        return "Screenshot terkirim."
    return "Alat atau isiannya tidak dikenal."


def tanya_ollama(pesan):
    badan = {"model": env.get("OLLAMA_MODEL") or "qwen2.5:3b", "stream": False, "tools": ALAT,
             "options": {"temperature": 0.2, "num_ctx": 8192},
             "messages": [{"role": "system", "content": PETUNJUK}, *pesan]}
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(badan).encode(),
                                 {"Content-Type": "application/json"})
    # tanpa proxy: Ollama ada di PC ini sendiri
    pembuka = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with pembuka.open(req, timeout=180) as r:
        return json.loads(r.read())["message"]


async def jalankan(update, teks):
    global tunggu_konfirmasi, riwayat
    pesan = update.effective_message
    mentah = " ".join(re.sub(r"[^a-z ]", " ", teks.lower()).split())

    # dua perintah ini sengaja tidak lewat AI
    if mentah == "ya matikan" and time.time() < tunggu_konfirmasi:
        tunggu_konfirmasi = 0.0
        shutdown("/s", "/t", "60")
        await pesan.reply_text("PC mati dalam 60 detik. Kirim 'batal matikan' untuk membatalkan.")
        return
    tunggu_konfirmasi = 0.0
    if mentah == "batal matikan":
        shutdown("/a")
        await pesan.reply_text("Shutdown dibatalkan.")
        return

    obrolan = riwayat + [{"role": "user", "content": teks}]
    hasil_aksi = []
    jawaban = ""
    for _ in range(4):
        balas = await asyncio.to_thread(tanya_ollama, obrolan)
        obrolan.append(balas)
        panggilan = balas.get("tool_calls") or []
        if not panggilan:
            jawaban = (balas.get("content") or "").strip()
            break
        for p in panggilan:
            f = p.get("function", {})
            try:
                hasil = await pakai_alat(update, f.get("name"), f.get("arguments") or {})
            except Exception as e:
                hasil = f"Gagal: {e}"
            hasil_aksi.append(hasil)
            obrolan.append({"role": "tool", "tool_name": f.get("name"), "content": hasil})
        if tunggu_konfirmasi:
            jawaban = "Yakin mau dimatikan? Balas 'ya matikan'."
            break

    # ingat beberapa giliran terakhir, dimulai dari pesan pengguna
    riwayat = obrolan[-12:]
    while riwayat and riwayat[0]["role"] != "user":
        riwayat.pop(0)

    bagian = [f"- {h}" for h in hasil_aksi] + [jawaban]
    await pesan.reply_text("\n".join(b for b in bagian if b) or "Maaf, saya belum paham. Coba ulangi?")


async def terima(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pesan = update.effective_message
    uid = update.effective_user.id
    if not env.get("ALLOWED_ID"):
        await pesan.reply_text(f"ID Telegram kamu: {uid}\nIsi ke ALLOWED_ID di .env, lalu jalankan ulang.")
        return
    if str(uid) != env["ALLOWED_ID"]:
        return  # abaikan orang lain
    if pesan.forward_origin:
        return  # pesan terusan tidak dijalankan
    try:
        teks = pesan.text
        if pesan.voice:
            with tempfile.TemporaryDirectory() as folder:
                audio = Path(folder) / "suara.ogg"
                await (await pesan.voice.get_file()).download_to_drive(audio)
                segmen, _ = model.transcribe(str(audio), language="id")
                teks = " ".join(s.text for s in segmen).strip()
            await pesan.reply_text(f"Terdengar: {teks}")
        await jalankan(update, teks)
    except Exception as e:
        await pesan.reply_text(f"Gagal: {type(e).__name__}: {e}")


def main():
    global model
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # agar token tidak tercetak di log
    if not env.get("BOT_TOKEN"):
        raise SystemExit("Isi BOT_TOKEN di file .env dulu.")
    print("Memuat Whisper (pertama kali akan mengunduh model)...")
    model = WhisperModel("small", device="cpu", compute_type="int8")
    app = Application.builder().token(env["BOT_TOKEN"]).build()
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & (filters.VOICE | filters.TEXT), terima))
    print("Bot jalan.")
    app.run_polling(drop_pending_updates=True)  # perintah lama tidak dijalankan


if __name__ == "__main__":
    main()
