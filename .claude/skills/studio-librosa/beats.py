"""Find the beats in a piece of music and line film cuts up with them (librosa).

  python beats.py music.wav [--snap 4,10,15.5] [--out beats.json] [--fps 30]

Prints tempo, beat count, length, loudest moments, and (with --snap) each planned cut moved to the
nearest beat. Writes everything to JSON (times in seconds, plus frame numbers at --fps).
"""
import argparse, json, os, subprocess, sys, tempfile
import numpy as np, librosa

ap = argparse.ArgumentParser()
ap.add_argument('audio'); ap.add_argument('--snap', default=''); ap.add_argument('--out', default='')
ap.add_argument('--fps', type=float, default=30); ap.add_argument('--sections', type=int, default=0,
                help='split the music into this many sections by how it sounds (0 = skip)')
a = ap.parse_args()

try:
    y, sr = librosa.load(a.audio, sr=22050, mono=True)
except Exception:                                  # video files, m4a, etc.: pull the audio out with ffmpeg
    tmp = os.path.join(tempfile.mkdtemp(), 'audio.wav')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', a.audio, '-vn', '-ac', '1', '-ar', '22050', tmp], check=True)
    y, sr = librosa.load(tmp, sr=22050, mono=True)
dur = len(y) / sr
tempo, bf = librosa.beat.beat_track(y=y, sr=sr, units='frames')
beats = librosa.frames_to_time(bf, sr=sr)
tempo = float(np.atleast_1d(tempo)[0])
onset_env = librosa.onset.onset_strength(y=y, sr=sr)
onsets = librosa.onset.onset_detect(onset_envelope=onset_env, sr=sr, units='time')
# Strong beats: the beats with the most onset energy (good for hard cuts and hits).
strength = onset_env[np.clip(bf, 0, len(onset_env) - 1)] if len(bf) else np.array([])
strong = sorted(float(beats[i]) for i in np.argsort(strength)[::-1][:max(1, len(beats) // 4)]) if len(bf) else []
rms = librosa.feature.rms(y=y)[0]; rt = librosa.frames_to_time(np.arange(len(rms)), sr=sr)
peaks = sorted(float(rt[i]) for i in np.argsort(rms)[::-1][:200])
loud = []
for t in peaks:                                   # the 3 loudest moments, at least 2 s apart
    if all(abs(t - u) > 2 for u in loud): loud.append(t)
    if len(loud) == 3: break

out = {'file': a.audio, 'duration': round(dur, 3), 'tempo': round(tempo, 2), 'fps': a.fps,
       'beats': [round(float(b), 3) for b in beats], 'strong_beats': [round(b, 3) for b in strong],
       'onsets': [round(float(o), 3) for o in onsets], 'loudest': [round(t, 2) for t in sorted(loud)]}
if a.sections:
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    bounds = librosa.segment.agglomerative(chroma, a.sections)
    out['sections'] = [round(float(t), 2) for t in librosa.frames_to_time(bounds, sr=sr)]
if a.snap:
    if not len(beats): sys.exit('no beats found to snap to')
    plan = [float(x) for x in a.snap.split(',')]
    out['cuts'] = [{'planned': p, 'beat': round(float(beats[np.argmin(abs(beats - p))]), 3),
                    'frame': int(round(float(beats[np.argmin(abs(beats - p))]) * a.fps))} for p in plan]

print(f"{a.audio}: {dur:.1f}s, tempo {tempo:.1f} BPM, {len(beats)} beats, {len(onsets)} onsets, loudest at {', '.join(f'{t:.1f}s' for t in sorted(loud))}")
if 'sections' in out: print('sections start at', ', '.join(f'{t:.1f}s' for t in out['sections']))
for c in out.get('cuts', []): print(f"  cut {c['planned']:>6.2f}s -> beat {c['beat']:.3f}s (frame {c['frame']})")
if a.out: json.dump(out, open(a.out, 'w'), indent=1); print('wrote', a.out)
