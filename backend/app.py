import os
import uuid
import json
import logging
import threading
import subprocess
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__, static_folder='../frontend', static_url_path='')
CORS(app)

JOBS = {}  # job_id -> {status, result, error}
AUDIO_DIR = Path('/tmp/chord_audio')
AUDIO_DIR.mkdir(exist_ok=True)


def download_youtube_audio(url, output_path):
    """Download audio from YouTube URL using yt-dlp."""
    cmd = [
        'yt-dlp',
        '--extract-audio',
        '--audio-format', 'wav',
        '--audio-quality', '5',
        '--output', str(output_path),
        '--no-playlist',
        '--max-filesize', '50m',
        '--socket-timeout', '30',
        url
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"yt-dlp error: {result.stderr}")
    return output_path


def get_video_info(url):
    """Get YouTube video metadata."""
    cmd = [
        'yt-dlp',
        '--dump-json',
        '--no-playlist',
        url
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"Could not fetch video info: {result.stderr}")
    info = json.loads(result.stdout)
    return {
        'title': info.get('title', 'Unknown'),
        'artist': info.get('uploader', ''),
        'thumbnail': info.get('thumbnail', ''),
        'duration': info.get('duration', 0),
        'video_id': info.get('id', '')
    }


def analyze_job(job_id, url):
    """Background thread: download + analyze audio."""
    from chord_detector import detect_chords, get_chord_color

    try:
        JOBS[job_id]['status'] = 'fetching_info'
        logger.info(f"[{job_id}] Fetching video info...")
        video_info = get_video_info(url)
        JOBS[job_id]['video_info'] = video_info
        JOBS[job_id]['status'] = 'downloading'

        audio_path = AUDIO_DIR / f"{job_id}.wav"
        logger.info(f"[{job_id}] Downloading audio...")
        download_youtube_audio(url, audio_path)

        JOBS[job_id]['status'] = 'analyzing'
        logger.info(f"[{job_id}] Detecting chords...")
        chords, duration, tempo = detect_chords(str(audio_path))

        # Add color info
        for c in chords:
            c['color'] = get_chord_color(c['chord'])

        JOBS[job_id]['status'] = 'done'
        JOBS[job_id]['result'] = {
            'chords': chords,
            'duration': duration,
            'tempo': tempo,
            'video_info': video_info
        }
        logger.info(f"[{job_id}] Done! {len(chords)} chords @ {tempo} BPM.")

        # Cleanup audio file
        try:
            audio_path.unlink()
        except:
            pass

    except Exception as e:
        logger.error(f"[{job_id}] Error: {e}", exc_info=True)
        JOBS[job_id]['status'] = 'error'
        JOBS[job_id]['error'] = str(e)


@app.route('/')
def index():
    return send_from_directory('../frontend', 'index.html')


@app.route('/api/analyze', methods=['POST'])
def analyze():
    data = request.get_json()
    url = data.get('url', '').strip()

    if not url:
        return jsonify({'error': 'No URL provided'}), 400

    # Validate YouTube URL
    if 'youtube.com' not in url and 'youtu.be' not in url:
        return jsonify({'error': 'Please provide a valid YouTube URL'}), 400

    job_id = str(uuid.uuid4())[:8]
    JOBS[job_id] = {'status': 'queued', 'result': None, 'error': None, 'video_info': None}

    thread = threading.Thread(target=analyze_job, args=(job_id, url), daemon=True)
    thread.start()

    return jsonify({'job_id': job_id})


@app.route('/api/status/<job_id>')
def status(job_id):
    if job_id not in JOBS:
        return jsonify({'error': 'Job not found'}), 404

    job = JOBS[job_id]
    response = {
        'status': job['status'],
        'video_info': job.get('video_info'),
        'error': job.get('error')
    }

    if job['status'] == 'done':
        response['result'] = job['result']

    return jsonify(response)


@app.route('/api/health')
def health():
    return jsonify({'status': 'ok'})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=False)
