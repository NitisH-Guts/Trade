---
name: studio-librosa
description: >-
  Beat Sync. Listens to a piece of music (or the soundtrack of a video) with
  librosa and finds its tempo, every beat, the strongest beats, the loudest
  moments and where the sections change, then moves planned scene cuts onto
  the nearest beat and gives each one as a time and a frame number. Writes
  beats.json for the edit (HyperFrames, Remotion, ffmpeg). Reads wav, mp3,
  flac, ogg and the audio of mp4/mov/m4a files. Use when the user says "cut
  to the beat", "sync to the music", "beat sync", "what's the tempo / BPM",
  "find the beats", "where does the drop / chorus come", "time the cuts",
  "match the edit to the song", or before assembling a film that has music.
argument-hint: "<music file> [--snap 4,10,15] [--sections N]"
---

# studio-librosa

Edits feel right when cuts land on beats. This finds the beats and moves your planned cuts
onto them. It uses the pinned librosa in `video-studio/repos/librosa/librosa`, run with its own
Python environment.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

## Run it

From the repo root:

```bash
PY=video-studio/repos/librosa/librosa/.venv/bin/python
$PY ${CLAUDE_SKILL_DIR}/beats.py music.wav --snap 4,10,15,19,23,27 --sections 4 --out beats.json --fps 30
```

If `$PY` does not exist, install it first: `bash video-studio/setup.sh librosa`.

Example output (the Moti film's score):

```
music.wav: 30.5s, tempo 161.5 BPM, 78 beats, 73 onsets, loudest at 0.2s, 3.2s, 6.2s
sections start at 0.0s, 9.0s, 11.8s, 20.9s
  cut   4.00s -> beat 3.994s (frame 120)
  cut  10.00s -> beat 9.985s (frame 300)
```

| Option | Does |
|--------|------|
| `--snap 4,10,15` | moves each planned cut (seconds) to the nearest beat |
| `--sections N` | splits the music into N parts by how it sounds (verse, chorus, drop) |
| `--fps 30` | frame numbers for that frame rate (match the film) |
| `--out beats.json` | writes everything: `beats`, `strong_beats`, `onsets`, `loudest`, `sections`, `cuts` |

## Using the result

- **Scene cuts:** use the `cuts` times as the start of each scene in the edit. In HyperFrames,
  `data-start` on each clip; in Remotion, `<Sequence from={frame}>`.
- **Hits and accents:** put flashes, camera shakes, text pops or sound effects on `strong_beats`.
- **Big moments:** the title reveal or the climax goes on a section change or one of the `loudest` times.
- **Tempo** tells you the beat length: 60 / BPM seconds (at 120 BPM a beat is 0.5 s, so cuts every
  2 or 4 beats are 1 s or 2 s apart).

The tempo can come out doubled or halved on slow or busy music (80 vs 160 BPM). If cuts look too
close together, use every second beat.

For anything else librosa does (pitch, spectrograms, onset strength curves for animation), write a
short script and run it with the same `$PY`. Docs: `video-studio/repos/librosa/librosa/docs/`.
