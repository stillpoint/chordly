# Chordly — Chord Detection Web App

A Chordify-style webapp that detects chords from YouTube videos and lets you play along with MIDI output.

## Features

- 🎵 **Chord Detection** — Paste a YouTube URL, get chords extracted via audio analysis (librosa + CQT chroma features)
- 🎹 **Interactive Piano** — Visual keyboard highlights the current chord notes in real time
- 🎛 **MIDI Output** — Web MIDI API integration sends chords to any connected MIDI device/DAW
- ⏱ **Synchronized Timeline** — Color-coded chord blocks scroll with the video
- 📊 **Chord Frequency Chart** — See which chords appear most in the song

## Quick Start

```bash
docker compose up --build
```

Then open: **http://localhost:5010**

## How It Works

1. **yt-dlp** downloads audio from the YouTube URL (WAV format)
2. **librosa** extracts CQT-based chroma features from the audio
3. Chroma vectors are compared against chord templates (major, minor, 7th, maj7, min7, dim, aug, sus2, sus4) using cosine similarity
4. Consecutive identical chords are merged into segments
5. The frontend syncs chord display to the YouTube player's `getCurrentTime()`

## MIDI Integration

The app uses the **Web MIDI API** (Chrome/Edge required for MIDI):
- Select an output device from the MIDI panel
- Toggle "Send MIDI on chord change" to enable
- Adjust velocity, channel, octave offset, and mode (Full Chord / Root Only / Bass + 5th)
- Works with any DAW, hardware synth, or virtual instrument

## Architecture

```
chordify-app/
├── backend/
│   ├── app.py           # Flask API (analyze, status endpoints)
│   ├── chord_detector.py # Audio analysis with librosa
│   └── requirements.txt
├── frontend/
│   └── index.html       # Single-page app (YouTube + Piano + MIDI)
├── Dockerfile
└── docker-compose.yml
```

## Notes

- Analysis takes 30–120 seconds depending on song length
- Chord accuracy is ~70-80% on clear recordings; complex arrangements may be less accurate
- MIDI requires Chrome or Edge browser (Web MIDI API not available in Firefox/Safari without extension)
- YouTube's Terms of Service apply to audio downloading
