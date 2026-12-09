import os
import shutil
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from flask import Flask, render_template, request, send_file, jsonify
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
MAX_SECONDS = 25
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}

def ffmpeg(*args):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
                       capture_output=True, text=True, timeout=180)
    if p.returncode:
        raise RuntimeError(p.stderr[-1800:] or "تعذر تحويل الفيديو")

def has_audio(path: Path) -> bool:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=25
    )
    return p.returncode == 0 and "audio" in p.stdout

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/convert")
def convert():
    uploaded = request.files.get("video")
    if not uploaded or not uploaded.filename:
        return jsonify(error="اختار فيديو الأول."), 400
    suffix = Path(secure_filename(uploaded.filename)).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        return jsonify(error="الصيغ المدعومة: MP4 وMOV وWEBM وMKV."), 400

    with tempfile.TemporaryDirectory(prefix="a7md_") as tmp:
        folder = Path(tmp)
        src = folder / f"input{suffix}"
        webp = folder / "A7MD_Animated_Sticker.webp"
        mp4 = folder / "A7MD_Video_With_Audio.mp4"
        uploaded.save(src)
        try:
            ffmpeg("-i", str(src), "-t", str(MAX_SECONDS), "-an",
                   "-vf", "fps=15,scale=512:512:force_original_aspect_ratio=decrease:flags=lanczos,pad=512:512:(ow-iw)/2:(oh-ih)/2:color=0x00000000",
                   "-c:v", "libwebp_anim", "-lossless", "0", "-q:v", "45",
                   "-compression_level", "6", "-loop", "0", str(webp))
            audio = has_audio(src)
            ffmpeg("-i", str(src), "-t", str(MAX_SECONDS), "-map", "0:v:0", "-map", "0:a?",
                   "-vf", "scale=720:720:force_original_aspect_ratio=decrease:flags=lanczos,pad=720:720:(ow-iw)/2:(oh-ih)/2",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                   "-movflags", "+faststart", str(mp4))
            # Return a ZIP containing both outputs; temporary files are removed after response.
            bundle = folder / "A7MD_Sticker_and_Video.zip"
            with __import__("zipfile").ZipFile(bundle, "w", __import__("zipfile").ZIP_DEFLATED) as z:
                z.write(webp, webp.name)
                z.write(mp4, mp4.name)
            response = send_file(BytesIO(bundle.read_bytes()), as_attachment=True,
                                 download_name="A7MD_Sticker_and_Video.zip",
                                 mimetype="application/zip")
            response.headers["X-A7MD-Audio-Present"] = "yes" if audio else "no"
            return response
        except subprocess.TimeoutExpired:
            return jsonify(error="التحويل استغرق وقتًا أطول من المسموح. جرّب فيديو أقصر."), 408
        except Exception as exc:
            app.logger.exception("conversion failed")
            return jsonify(error=str(exc)[:1800] or "حدث خطأ أثناء التحويل."), 500

@app.errorhandler(413)
def too_large(_):
    return jsonify(error="حجم الفيديو أكبر من 25 ميجابايت."), 413

@app.get("/health")
def health():
    return {"status": "ok", "app": "A7MD Audio Sticker Web"}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
