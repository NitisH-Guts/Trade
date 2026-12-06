#!/usr/bin/env python3
"""
Turn a folder of pictures + a script into a finished YouTube Short.

    python3 jarvis/studio/make_short.py "C:\\Users\\you\\Documents\\GUTSSTown\\Shorts\\Who is Guts"

The folder needs:
    script.txt      one line per scene (a line = one picture on screen)
    1.jpg, 2.png …  your pictures, in order (any names; sorted like 1, 2, 10)

You get, in the same folder:
    short.mp4       1080x1920, voiceover, slow zoom on each picture, word-by-word
                    captions, an original low drone with hits, ready to upload
    voice.mp3 + voice.json   the voiceover and its word timings (reused next
                    time if the script hasn't changed, so re-renders cost nothing)

Needs ffmpeg (winget install Gyan.FFmpeg) and ELEVENLABS_API_KEY in jarvis/.env.
Asks before spending ElevenLabs characters. Uploads nothing — posting is yours.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                     # jarvis/
sys.path.insert(0, os.path.join(ROOT, "agent"))
import data  # noqa: E402  (only for load_env: the .env reader)

W, H, FPS = 1080, 1920, 30
VOICE = "JBFqnCBsd6RMkjVDRZzb"                   # George — warm British storyteller (premade, free plan)
MODEL = "eleven_multilingual_v2"
SETTINGS = {"stability": 0.45, "similarity_boost": 0.8, "style": 0.25, "speed": 0.95}
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
FONT = "Impact" if os.name == "nt" else "DejaVu Sans"
GOLD = "&H32B6F2&"                               # ASS colours are &HBBGGRR& — this is #F2B632


def die(msg):
    sys.exit("make_short: " + msg)


def natural(name):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", name)]


# ── voice ──────────────────────────────────────────────────────────
def voiceover(folder, text, voice):
    """voice.mp3 + word timings. Reuses the last take if the script and voice are unchanged."""
    mp3, meta = os.path.join(folder, "voice.mp3"), os.path.join(folder, "voice.json")
    tag = hashlib.sha256(f"{voice}|{MODEL}|{json.dumps(SETTINGS)}|{text}".encode()).hexdigest()[:16]
    if os.path.exists(mp3) and os.path.exists(meta):
        with open(meta, encoding="utf-8") as fh:
            old = json.load(fh)
        if old.get("tag") == tag:
            print("voice    reusing voice.mp3 (script unchanged, no characters spent)")
            return mp3, old["alignment"]
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key:
        die("no ELEVENLABS_API_KEY in jarvis/.env")
    left = None
    try:
        req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": key})
        sub = json.load(urllib.request.urlopen(req, timeout=20))
        left = sub["character_limit"] - sub["character_count"]
    except (urllib.error.URLError, KeyError, ValueError):
        pass
    print(f"voice    {len(text)} characters to generate" + (f" · {left:,} left this month" if left is not None else ""))
    try:
        yes = input("Spend them on this voiceover? (y/n) ").strip().lower()[:1] == "y"
    except EOFError:
        yes = False
    if not yes:
        die("stopped — nothing was spent")
    body = json.dumps({"text": text, "model_id": MODEL, "voice_settings": SETTINGS}).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps?output_format=mp3_44100_128",
        data=body, headers={"xi-api-key": key, "Content-Type": "application/json"})
    try:
        out = json.load(urllib.request.urlopen(req, timeout=180))
    except urllib.error.HTTPError as e:
        die(f"ElevenLabs error {e.code}: {e.read()[:300].decode('utf-8', 'replace')}")
    with open(mp3, "wb") as fh:
        fh.write(base64.b64decode(out["audio_base64"]))
    with open(meta, "w", encoding="utf-8") as fh:
        json.dump({"tag": tag, "alignment": out["alignment"]}, fh)
    return mp3, out["alignment"]


def words_from(alignment):
    chars = alignment["characters"]
    st, en = alignment["character_start_times_seconds"], alignment["character_end_times_seconds"]
    text = "".join(chars)
    out = []
    for m in re.finditer(r"\S+", text):
        out.append(dict(w=m.group(), s=st[m.start()], e=en[m.end() - 1],
                        line=text.count("\n", 0, m.start())))
    return out


# ── captions (ASS, burned in by ffmpeg) ────────────────────────────
def ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def captions(words, path):
    chunks, cur = [], []
    for i, w in enumerate(words):
        if cur and w["line"] != words[cur[-1]]["line"]:
            chunks.append(cur); cur = []
        cur.append(i)
        if len(cur) == 3 or re.search(r"[.,:;!?…]$", w["w"]):
            chunks.append(cur); cur = []
    if cur:
        chunks.append(cur)
    ev = []
    for ch in chunks:
        for k, i in enumerate(ch):
            start = words[i]["s"]
            end = words[ch[k + 1]]["s"] if k + 1 < len(ch) else words[i]["e"] + 0.25
            parts = []
            for j in ch:
                t = words[j]["w"].upper().replace("{", "(").replace("}", ")")
                if j == i:
                    parts.append(r"{\c" + GOLD + r"\fscx108\fscy108\t(0,120,\fscx100\fscy100)}" + t + r"{\r}")
                elif j < i:
                    parts.append(t)
                else:
                    parts.append(r"{\alpha&H99&}" + t + r"{\r}")
            ev.append([start, end, " ".join(parts)])
    for a, b in zip(ev, ev[1:]):          # never two captions on screen at once
        a[1] = min(a[1], b[0])
    ev = [f"Dialogue: 0,{ts(s)},{ts(e)},Cap,,0,0,0,,{txt}" for s, e, txt in ev if e > s]
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{FONT},92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,2,0,1,7,2,2,60,60,590,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(head + "\n".join(ev) + "\n")


# ── pictures → timed scenes ────────────────────────────────────────
def scenes(images, words, dur):
    lines = sorted({w["line"] for w in words})
    if len(images) == len(lines):        # one picture per script line: cut on the line's first word
        starts = [min(w["s"] for w in words if w["line"] == ln) for ln in lines]
    else:                                # otherwise: spread the pictures evenly
        starts = [dur * k / len(images) for k in range(len(images))]
    starts[0] = 0.0
    ends = starts[1:] + [dur]
    return [(img, s, e - s) for img, s, e in zip(images, starts, ends)]


def run(cmd, cwd):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        die("ffmpeg failed:\n" + p.stderr[-1500:])


def render(folder, mp3, words, plan, dur):
    tmp = os.path.join(folder, "_render")
    os.makedirs(tmp, exist_ok=True)
    captions(words, os.path.join(tmp, "subs.ass"))
    # 1) each picture: cover 9:16, slow push-in, quick fade in/out
    parts = []
    for n, (img, start, length) in enumerate(plan):
        frames = max(1, round(length * FPS))
        z_end = 1.10 if n % 2 == 0 else 1.0
        z_start = 1.0 if n % 2 == 0 else 1.10              # alternate push-in / pull-out
        zexpr = f"{z_start}+({z_end}-{z_start})*on/{frames}"
        out = f"p{n:02d}.mp4"
        vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
              f"zoompan=z='{zexpr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
              f"fade=t=in:st=0:d=0.2,fade=t=out:st={max(0, length - 0.2):.3f}:d=0.2,vignette=PI/5,format=yuv420p")
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", img, "-vf", vf, "-frames:v", str(frames),
             "-c:v", "libx264", "-preset", "medium", "-crf", "20", out], tmp)
        parts.append(out)
        print(f"picture  {n + 1}/{len(plan)}  {os.path.basename(img)}  {length:.1f}s")
    with open(os.path.join(tmp, "list.txt"), "w", encoding="utf-8") as fh:
        fh.write("".join(f"file '{p}'\n" for p in parts))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
         "-vf", "subtitles=subs.ass", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "video.mp4"], tmp)
    # 2) sound: the voice on top of an original drone + low hits at each picture change
    hits = [s for _, s, _ in plan]
    d = f"{dur:.3f}"
    drone = ("aevalsrc='0.16*sin(2*PI*55*t)*(0.65+0.35*sin(2*PI*0.13*t))+0.09*sin(2*PI*82.41*t)"
             f"*(0.6+0.4*sin(2*PI*0.21*t+1))+0.05*sin(2*PI*110.6*t)':s=44100:d={d}")
    boom = "aevalsrc='0.9*sin(2*PI*(38+70*exp(-9*t))*t)*exp(-2.6*t)':s=44100:d=2.2"
    inputs = ["-i", os.path.abspath(mp3), "-f", "lavfi", "-i", drone]
    for _ in hits:
        inputs += ["-f", "lavfi", "-i", boom]
    fc = [f"[1]afade=t=in:d=1.5,afade=t=out:st={max(0, dur - 1.2):.3f}:d=1.2,volume=0.5[bed]"]
    for i, h in enumerate(hits):
        fc.append(f"[{2 + i}]adelay={int(h * 1000)}|{int(h * 1000)},volume={0.7 if i == 0 else 0.35}[hit{i}]")
    fc.append("[bed]" + "".join(f"[hit{i}]" for i in range(len(hits)))
              + f"amix=inputs={1 + len(hits)}:normalize=0,lowpass=f=900[music]")
    fc.append("[0]aresample=44100,highpass=f=70,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,asplit=2[vox][key]")
    fc.append("[music][key]sidechaincompress=threshold=0.05:ratio=4:attack=20:release=300[ducked]")
    fc.append("[ducked][vox]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[out]")
    run(["ffmpeg", "-y", "-loglevel", "error"] + inputs + ["-filter_complex", ";".join(fc), "-map", "[out]",
         "-t", d, "-c:a", "aac", "-b:a", "192k", "audio.m4a"], tmp)
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", "video.mp4", "-i", "audio.m4a", "-c", "copy",
         "-shortest", "-movflags", "+faststart", os.path.join("..", "short.mp4")], tmp)
    shutil.rmtree(tmp, ignore_errors=True)


def main():
    if len(sys.argv) < 2:
        die('give the folder, e.g.  python3 jarvis/studio/make_short.py "Documents/GUTSSTown/Shorts/Who is Guts"')
    folder = os.path.abspath(os.path.expanduser(sys.argv[1]))
    voice = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("STUDIO_VOICE", VOICE)
    if not shutil.which("ffmpeg"):
        die("ffmpeg isn't installed. In PowerShell:  winget install Gyan.FFmpeg   then open a new window.")
    data.load_env()
    script = os.path.join(folder, "script.txt")
    if not os.path.exists(script):
        die(f"no script.txt in {folder}")
    with open(script, encoding="utf-8") as fh:
        lines = [ln.strip() for ln in fh.read().splitlines() if ln.strip() and not ln.strip().startswith("#")]
    text = "\n".join(re.sub(r"^\[[^\]]*\]\s*", "", ln) for ln in lines)    # "[Hook] ..." labels are dropped
    images = sorted((os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(IMG_EXT)),
                    key=lambda p: natural(os.path.basename(p)))
    if not images:
        die(f"no pictures in {folder} (jpg, png or webp)")
    print(f"script   {len(lines)} lines · {len(text.split())} words · {len(images)} pictures")
    mp3, alignment = voiceover(folder, text, voice)
    words = words_from(alignment)
    dur = alignment["character_end_times_seconds"][-1] + 0.4
    plan = scenes(images, words, dur)
    if len(images) != len(lines):
        print(f"note     {len(images)} pictures for {len(lines)} lines — spreading them evenly")
    render(folder, mp3, words, plan, dur)
    print(f"done     {os.path.join(folder, 'short.mp4')}  ({dur:.1f}s)")


if __name__ == "__main__":
    main()
