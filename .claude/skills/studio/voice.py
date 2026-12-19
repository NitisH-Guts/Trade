"""Narration with ElevenLabs: one WAV per line, silence trimmed, plus each line's length.

  python3 voice.py lines.json voices/ [--voice JBFqnCBsd6RMkjVDRZzb] [--speed 0.92] [--only v1,v3]

lines.json: [{"id": "v1", "text": "This is Moti."}, ...]
Writes voices/<id>.wav (48 kHz mono) and voices/dur.json ({"v1": 1.84, ...}) for timing the edit.
The API key is added by this session's network proxy; elsewhere, set XI_API_KEY.
"""
import argparse, json, os, pathlib, subprocess, urllib.request, urllib.error

ap = argparse.ArgumentParser()
ap.add_argument('lines'); ap.add_argument('out')
ap.add_argument('--voice', default='JBFqnCBsd6RMkjVDRZzb', help='ElevenLabs voice id (default: George, warm narrator)')
ap.add_argument('--model', default='eleven_multilingual_v2'); ap.add_argument('--speed', type=float, default=0.95)
ap.add_argument('--stability', type=float, default=0.6); ap.add_argument('--only', default='')
a = ap.parse_args()

out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
only = set(filter(None, a.only.split(',')))
durf = out / 'dur.json'; dur = json.loads(durf.read_text()) if durf.exists() else {}
for L in json.loads(pathlib.Path(a.lines).read_text()):
    if only and L['id'] not in only: continue
    body = json.dumps({'text': L['text'], 'model_id': a.model,
                       'voice_settings': {'stability': a.stability, 'similarity_boost': 0.8, 'style': 0.15, 'speed': a.speed}}).encode()
    req = urllib.request.Request(f'https://api.elevenlabs.io/v1/text-to-speech/{a.voice}?output_format=mp3_44100_128', body,
                                 {'xi-api-key': os.environ.get('XI_API_KEY', 'proxy'), 'Content-Type': 'application/json'})
    try: audio = urllib.request.urlopen(req, timeout=120).read()
    except urllib.error.HTTPError as e: raise SystemExit(f"{L['id']}: ElevenLabs said {e.code}: {e.read()[:300].decode(errors='replace')}")
    mp3 = out / f"{L['id']}.mp3"; mp3.write_bytes(audio)
    wav = out / f"{L['id']}.wav"
    trim = 'silenceremove=start_periods=1:start_threshold=-50dB,areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse,adelay=10,apad=pad_dur=0.1'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mp3), '-af', trim, '-ar', '48000', '-ac', '1', str(wav)], check=True)
    mp3.unlink()
    d = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(wav)],
                             capture_output=True, text=True, check=True).stdout)
    dur[L['id']] = round(d, 3); print(f"{L['id']}: {d:.2f}s  {L['text'][:60]}")
durf.write_text(json.dumps(dur, indent=1)); print('wrote', durf)
