import numpy as np
import librosa
import logging

logger = logging.getLogger(__name__)

# Chromatic scale
NOTES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

def build_chord_templates():
    """Build chroma templates for common chord types."""
    templates = {}
    
    chord_intervals = {
        'maj':  [0, 4, 7],
        'min':  [0, 3, 7],
        '7':    [0, 4, 7, 10],
        'maj7': [0, 4, 7, 11],
        'min7': [0, 3, 7, 10],
        'dim':  [0, 3, 6],
        'aug':  [0, 4, 8],
        'sus2': [0, 2, 7],
        'sus4': [0, 5, 7],
    }
    
    for root_idx, root_name in enumerate(NOTES):
        for chord_type, intervals in chord_intervals.items():
            template = np.zeros(12)
            for interval in intervals:
                template[(root_idx + interval) % 12] = 1.0
            
            # Normalize
            template = template / np.linalg.norm(template)
            
            if chord_type == 'maj':
                label = root_name
            elif chord_type == 'min':
                label = root_name + 'm'
            else:
                label = root_name + chord_type
            
            templates[label] = template
    
    return templates

CHORD_TEMPLATES = build_chord_templates()

def get_chord_midi_notes(chord_label, octave=4):
    """Return MIDI note numbers for a chord."""
    note_map = {n: i for i, n in enumerate(NOTES)}
    
    root = None
    chord_type = 'maj'
    
    # Parse chord label
    for n in sorted(NOTES, key=len, reverse=True):
        if chord_label.startswith(n):
            root = n
            suffix = chord_label[len(n):]
            if suffix == 'm':
                chord_type = 'min'
            elif suffix == '7':
                chord_type = '7'
            elif suffix == 'maj7':
                chord_type = 'maj7'
            elif suffix == 'min7':
                chord_type = 'min7'
            elif suffix == 'dim':
                chord_type = 'dim'
            elif suffix == 'aug':
                chord_type = 'aug'
            elif suffix == 'sus2':
                chord_type = 'sus2'
            elif suffix == 'sus4':
                chord_type = 'sus4'
            break
    
    if root is None:
        return []
    
    chord_intervals = {
        'maj':  [0, 4, 7],
        'min':  [0, 3, 7],
        '7':    [0, 4, 7, 10],
        'maj7': [0, 4, 7, 11],
        'min7': [0, 3, 7, 10],
        'dim':  [0, 3, 6],
        'aug':  [0, 4, 8],
        'sus2': [0, 2, 7],
        'sus4': [0, 5, 7],
    }
    
    root_midi = 60 + note_map.get(root, 0)  # C4 = 60
    intervals = chord_intervals.get(chord_type, [0, 4, 7])
    return [root_midi + i for i in intervals]


def detect_chords(audio_path, beats_per_bar=4):
    """
    Detect one chord per musical bar (measure).
    Uses tempo/beat detection to align chord windows to bars,
    mimicking Chordify's bar-quantized output.
    Returns list of {start, end, chord, confidence, midi_notes, bar} dicts.
    """
    HOP = 512   # small hop for good chroma resolution

    logger.info(f"Loading audio: {audio_path}")
    y, sr = librosa.load(audio_path, sr=22050, mono=True)

    duration = librosa.get_duration(y=y, sr=sr)
    logger.info(f"Audio duration: {duration:.2f}s")

    # ── 1. Tempo & beat tracking ──────────────────────────────────────────
    logger.info("Detecting tempo and beats...")
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr, hop_length=HOP, trim=False)
    tempo = float(tempo)
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=HOP)
    logger.info(f"Detected tempo: {tempo:.1f} BPM, {len(beat_times)} beats")

    # Group beats into bars of `beats_per_bar`
    bar_boundaries = []
    for i in range(0, len(beat_times), beats_per_bar):
        bar_start = beat_times[i]
        bar_end   = beat_times[min(i + beats_per_bar, len(beat_times) - 1)]
        bar_boundaries.append((bar_start, bar_end))

    # Make sure last bar reaches end of audio
    if bar_boundaries:
        bar_boundaries[-1] = (bar_boundaries[-1][0], duration)

    # ── 2. CQT chroma (high resolution) ──────────────────────────────────
    logger.info("Extracting chroma features...")
    chroma = librosa.feature.chroma_cqt(
        y=y, sr=sr,
        hop_length=HOP,
        n_chroma=12,
        bins_per_octave=36,
    )
    frame_times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=HOP)

    # ── 3. One chord per bar ──────────────────────────────────────────────
    segments = []
    for bar_idx, (t_start, t_end) in enumerate(bar_boundaries):
        # Sum all chroma frames that fall inside this bar
        mask = (frame_times >= t_start) & (frame_times < t_end)
        if not mask.any():
            continue

        bar_chroma = chroma[:, mask].mean(axis=1)  # average chroma in bar
        norm = np.linalg.norm(bar_chroma)
        if norm < 0.01:
            continue

        bar_chroma_norm = bar_chroma / norm

        best_chord = 'N'
        best_score = -1.0
        for chord_name, template in CHORD_TEMPLATES.items():
            score = float(np.dot(bar_chroma_norm, template))
            if score > best_score:
                best_score = score
                best_chord = chord_name

        segments.append({
            'start':      float(t_start),
            'end':        float(t_end),
            'chord':      best_chord,
            'confidence': float(best_score),
            'midi_notes': get_chord_midi_notes(best_chord),
            'bar':        bar_idx + 1,
        })

    # ── 4. Merge consecutive identical chords (optional clean-up) ─────────
    segments = merge_repeated_bars(segments)

    logger.info(f"Detected {len(segments)} chord segments ({tempo:.0f} BPM, {beats_per_bar}/4 time)")
    return segments, duration, round(tempo)


def merge_repeated_bars(segments):
    """Merge back-to-back bars that share the same chord."""
    if not segments:
        return []
    merged = [segments[0].copy()]
    for seg in segments[1:]:
        if seg['chord'] == merged[-1]['chord']:
            merged[-1]['end'] = seg['end']   # extend previous
        else:
            merged.append(seg.copy())
    return merged


def get_chord_color(chord):
    """Return a color for visualization based on root note."""
    colors = {
        'C': '#FF6B6B', 'C#': '#FF8E53', 'D': '#FFA726',
        'D#': '#FFCC02', 'E': '#A8E063', 'F': '#56AB2F',
        'F#': '#43CEA2', 'G': '#185A9D', 'G#': '#4776E6',
        'A': '#8E54E9', 'A#': '#CB356B', 'B': '#E91E8C'
    }
    for note, color in colors.items():
        if chord.startswith(note):
            return color
    return '#888888'
