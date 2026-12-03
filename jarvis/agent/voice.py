"""
ElevenLabs, both directions. The key lives in this process only.

  speak(text)        -> mp3 bytes      (text-to-speech, voice "Lily" by default)
  transcribe(audio)  -> text           (Scribe speech-to-text, scribe_v1)

The browser never sees the key: it posts text to /api/speak and recorded audio
to /api/listen, and gets back mp3 bytes or a transcript. Nothing sensitive in
devtools, page source or a screen recording.

No browser Web Speech API anywhere — it only exists in Chrome, ships audio to
Google, and in Brave fails silently.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

API = "https://api.elevenlabs.io"
DEFAULT_VOICE = "pFZP5JQG7iQjIQuC4Bku"          # Lily — British, smooth, confident (premade, free tier)
TTS_MODEL = os.environ.get("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5")
STT_MODEL = os.environ.get("ELEVENLABS_STT_MODEL", "scribe_v1")
VOICE_SETTINGS = {"stability": 0.6, "similarity_boost": 0.8, "style": 0.0, "speed": 1.08}
MAX_TTS_CHARS = 600
_STATUS = {"checked": 0}


class VoiceError(RuntimeError):
    """Carries a message that is safe to show on screen (never the key)."""


def _key():
    return os.environ.get("ELEVENLABS_API_KEY", "").strip()


def voice_id():
    return os.environ.get("ELEVENLABS_VOICE_ID", "").strip() or DEFAULT_VOICE


def _explain(code, body):
    try:
        detail = json.loads(body).get("detail")
        msg = detail.get("message") if isinstance(detail, dict) else str(detail)
    except (ValueError, AttributeError):
        msg = body[:160]
    if code == 401:
        return "ElevenLabs rejected the key (401). Check ELEVENLABS_API_KEY in jarvis/.env."
    if code in (402, 429) or "quota" in (msg or "").lower():
        return f"ElevenLabs says no credit left or rate-limited ({code}): {msg}"
    return f"ElevenLabs error {code}: {msg}"


def _call(path, data=None, headers=None, timeout=45):
    if not _key():
        raise VoiceError("No ELEVENLABS_API_KEY in jarvis/.env — voice is off.")
    h = {"xi-api-key": _key()}
    h.update(headers or {})
    req = urllib.request.Request(API + path, data=data, headers=h, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise VoiceError(_explain(e.code, e.read(600).decode("utf-8", "replace"))) from None
    except urllib.error.URLError as e:
        raise VoiceError(f"Can't reach ElevenLabs: {e.reason}") from None


def status(refresh=False):
    """Key present? Key valid? Characters left this month. Cached for 5 minutes."""
    if not refresh and time.time() - _STATUS["checked"] < 300:
        return dict(_STATUS)
    st = dict(checked=time.time(), configured=bool(_key()), ok=False, voice="Lily" if voice_id() == DEFAULT_VOICE else voice_id())
    if not st["configured"]:
        st["detail"] = "no ELEVENLABS_API_KEY in jarvis/.env"
    else:
        try:
            sub = json.loads(_call("/v1/user/subscription", timeout=15))
            left = sub.get("character_limit", 0) - sub.get("character_count", 0)
            st.update(ok=True, tier=sub.get("tier"), chars_left=left,
                      detail=f"{st['voice']} · {left:,} characters left this month ({sub.get('tier')} plan)")
        except VoiceError as e:
            st["detail"] = str(e)
    _STATUS.clear(); _STATUS.update(st)
    return dict(st)


def _speakable(text):
    """Strip anything that doesn't survive being read aloud."""
    text = re.sub(r"[*_`#>]+", "", text or "")
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)          # markdown links -> their text
    text = re.sub(r"https?://\S+", "a link on screen", text)
    text = " ".join(text.split())
    return text[:MAX_TTS_CHARS]


def speak(text):
    text = _speakable(text)
    if not text:
        raise VoiceError("nothing to say")
    body = json.dumps({"text": text, "model_id": TTS_MODEL, "voice_settings": VOICE_SETTINGS}).encode()
    audio = _call(f"/v1/text-to-speech/{voice_id()}?output_format=mp3_44100_128", data=body,
                  headers={"content-type": "application/json", "accept": "audio/mpeg"})
    if _STATUS.get("chars_left") is not None:
        _STATUS["chars_left"] = max(0, _STATUS["chars_left"] - len(text))
    return audio


# Scribe narrates nothing as sound tags; strip those so silence never becomes a turn.
_TAGS = re.compile(r"\((?:[^)]{0,40})\)|\[(?:[^\]]{0,40})\]")


def transcribe(audio, mime="audio/webm"):
    if not audio:
        raise VoiceError("empty recording")
    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4", "audio/mpeg": "mp3",
           "audio/wav": "wav", "audio/x-wav": "wav"}.get(mime.split(";")[0].strip(), "webm")
    boundary = "----jarvis" + os.urandom(8).hex()
    b = boundary.encode()

    def field(name, value):
        return b"--" + b + b"\r\n" + f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()

    body = b"".join([
        field("model_id", STT_MODEL),
        field("tag_audio_events", "false"),
        b"--" + b + b"\r\n",
        f'Content-Disposition: form-data; name="file"; filename="turn.{ext}"\r\n'.encode(),
        f"Content-Type: {mime.split(';')[0]}\r\n\r\n".encode(), audio, b"\r\n",
        b"--" + b + b"--\r\n",
    ])
    out = json.loads(_call("/v1/speech-to-text", data=body,
                           headers={"content-type": f"multipart/form-data; boundary={boundary}"}, timeout=60))
    text = " ".join(_TAGS.sub(" ", out.get("text") or "").split()).strip()
    return text if len(re.sub(r"[^\w]", "", text)) >= 2 else ""
