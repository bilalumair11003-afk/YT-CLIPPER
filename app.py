import os
import uuid
import subprocess
import json
import tempfile
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import yt_dlp

app = Flask(__name__)
CORS(app)

TEMP_DIR = tempfile.gettempdir()


def get_video_duration(url):
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        return info.get("duration", 0), info.get("title", "clip")


def download_video(url, output_path):
    ydl_opts = {
        "format": "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4][height<=720]/best",
        "outtmpl": output_path,
        "quiet": True,
        "no_warnings": True,
        "merge_output_format": "mp4",
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])


def cut_clip(input_path, output_path, start_time, duration):
    cmd = [
        "ffmpeg",
        "-y",
        "-ss", str(start_time),
        "-i", input_path,
        "-t", str(duration),
        "-c:v", "libx264",
        "-c:a", "aac",
        "-preset", "fast",
        "-movflags", "+faststart",
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg error: {result.stderr}")


@app.route("/api/timestamps", methods=["POST"])
def get_timestamps():
    data = request.get_json()
    url = data.get("url")
    num_clips = int(data.get("num_clips", 3))
    clip_duration = int(data.get("clip_duration", 15))

    if not url:
        return jsonify({"error": "Missing URL"}), 400

    try:
        duration, title = get_video_duration(url)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    if duration <= 0:
        return jsonify({"error": "Could not determine video duration"}), 400

    usable_duration = max(duration - clip_duration, 0)
    if num_clips == 1:
        starts = [usable_duration // 2]
    else:
        spacing = usable_duration / (num_clips - 1) if num_clips > 1 else 0
        starts = [int(i * spacing) for i in range(num_clips)]

    timestamps = []
    for i, start in enumerate(starts):
        minutes = int(start) // 60
        seconds = int(start) % 60
        timestamps.append({
            "index": i + 1,
            "start": start,
            "label": f"{minutes:02d}:{seconds:02d}",
            "duration": clip_duration,
        })

    return jsonify({"timestamps": timestamps, "title": title, "video_duration": duration})


@app.route("/api/clip", methods=["POST"])
def generate_clip():
    data = request.get_json()
    url = data.get("url")
    start_time = float(data.get("start_time", 0))
    duration = int(data.get("duration", 15))
    clip_index = int(data.get("clip_index", 1))

    if not url:
        return jsonify({"error": "Missing URL"}), 400

    session_id = str(uuid.uuid4())[:8]
    video_path = os.path.join(TEMP_DIR, f"yt_source_{session_id}.mp4")
    clip_path = os.path.join(TEMP_DIR, f"yt_clip_{session_id}_clip{clip_index}.mp4")

    try:
        download_video(url, video_path)
        cut_clip(video_path, clip_path, start_time, duration)

        response = send_file(
            clip_path,
            mimetype="video/mp4",
            as_attachment=True,
            download_name=f"clip_{clip_index}_at_{int(start_time)}s.mp4",
        )
        return response

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if os.path.exists(video_path):
            try:
                os.remove(video_path)
            except Exception:
                pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
