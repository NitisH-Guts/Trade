# J.A.R.V.I.S.

A personal assistant that reads your notes, answers out loud, and never acts without you.
It shows your files as a live graph, answers questions in one or two spoken sentences,
and puts the details on a card.

- **Brain:** your own Claude Code (`claude` CLI) on your Claude subscription. No Anthropic API key.
- **Voice:** ElevenLabs. Lily speaks, Scribe listens. The key stays on the server and never reaches the browser.
- **Code:** Python standard library on the server, plain JavaScript in the browser. Nothing to `pip install`
  or `npm install`, and no build step.

## Setup

You need Python 3.10+ and Claude Code, signed in to your Claude account.

1. **Get the code** (Windows Command Prompt shown; Mac/Linux is the same with `/`):

   ```
   git clone https://github.com/NitisH-Guts/Trade.git Trade
   cd Trade
   git checkout claude/pensive-rubin-j9ytae
   ```

2. **Claude Code:** install it, run `claude` once and sign in. JARVIS calls it headless with
   `claude -p`. It never passes `--bare` and strips `ANTHROPIC_API_KEY` from the child process,
   so it can't fall back to pay-per-token billing.

3. **Your keys:** copy `jarvis\.env.example` to `jarvis\.env` and fill it in:

   ```
   ELEVENLABS_API_KEY=sk_...
   ```

   `.env` is gitignored. Never commit it, never paste it into a chat or a screenshot. If you
   leak it, delete it on elevenlabs.io (Profile → API Keys) and make a new one.

4. **Run it:**

   ```
   python3 jarvis\agent\main.py
   ```

   On Windows, `python` or `py` works too. It opens http://127.0.0.1:8730. The console prints
   three lines (notes indexed, the model, the voice), so you can see at a glance what's working.

## One-click app (Windows)

Run this once from the `Trade` folder:

```
python jarvis\app\install_shortcut.py
```

It puts a **JARVIS** icon on your Desktop and in the Start menu (right-click it in Start →
*Pin to taskbar* for a taskbar button). Double-click it and JARVIS starts in the background,
with no black console window, and opens in its own app window (Edge or Chrome app mode, no tabs).
Close the window and JARVIS stops. If it won't start, the reason is in `jarvis\.cache\jarvis.log`.
The first time you press MIC, the window asks for the microphone once and remembers it.

## Using it

| | |
|---|---|
| Type and Enter, or press `/` | ask anything |
| **MIC** or `Space` | live voice mode. Talk, then pause for about a second and it answers. |
| `Esc` | interrupt it mid-sentence (or close the card) |
| **MUTE** | text answers only, no speech |
| **BRIEF** | today's calendar, unread mail, and what slipped |
| **PLAN** | five things for today, ordered by money |
| **MEMORY** | everything it has saved about you, newest first |
| click a node / shift-click a second | inspect a note / trace the path between two notes |

Things to try: *"which short did best this month?"*, *"what's going on with Tandem Fitness?"*,
*"read my inbox"*, *"research Shorts RPM for movie edits"*, *"remember I upload at 7pm"*, then *"why?"*
as a follow-up. It keeps the last 10 turns. **new chat** clears them.

## Demo vs real data

`JARVIS_DEMO` is read in one place only (`agent/data.py`), and **the default is demo**.

- `JARVIS_DEMO=1`: an invented YouTube Shorts channel ("Guts Shorts", 1,228 notes, brands, deals,
  inbox, calendar), generated on first run into `data/demo/` from a fixed seed, and rebuilt automatically when an update changes it. Nothing is real,
  so it's safe to screen-record.
- `JARVIS_DEMO=0`: your own folders, **read-only**. List them in `.env`:

  ```
  JARVIS_DEMO=0
  JARVIS_FOLDERS=C:\Users\you\Documents\Notes;C:\Users\you\Documents\Channel
  ```

  Separate folders with `;` on Windows and `:` on Mac/Linux. It reads `.md`, `.txt` and text-based
  `.pdf` files. It skips files over 2 MB, `node_modules`, `.git` and hidden folders, and never follows
  symlinks. Real mode has no inbox or calendar connected yet, and it says so instead of pretending
  they're empty.

### Your channel folder

`data/new_channel.py` makes a starter notes folder for **Berserk by Guts**: the channel note, three
series, ten first ideas in a running order, a script template, the copyright and AI rules, and how
to log a posted short. Then it offers to switch JARVIS to that folder:

```
python3 jarvis\data\new_channel.py
```

It goes in `Documents\GUTSSTown` by default (or give it a folder), never overwrites a file you've
edited, and refuses to put your notes inside this repo (the repo is public on GitHub). After you
post a short, add a note to `Shorts\` with its `views`, `likes` and `subs`. Then "which short did best?"
and PLAN use your real numbers.

### Making a short from your own pictures

`studio/make_short.py` turns a folder into a finished vertical Short: voiceover (George by
default), a slow zoom on each picture, word-by-word captions, and an original low drone with hits.
Nothing is uploaded; posting stays yours.

```
winget install Gyan.FFmpeg
python3 jarvis\studio\make_short.py "C:\Users\you\Documents\GUTSSTown\Shorts\Who is Guts"
```

The folder needs `script.txt` (one line per scene) and your pictures (`1.jpg`, `2.jpg`, …). With one
picture per line, each cut lands on that line's first word. It tells you how many ElevenLabs
characters the voiceover will use and asks before spending them. Re-rendering with the same script
reuses the voice for free. Rendering takes a minute or two.

## Who you are and what it remembers

- **`CLAUDE.md`** is you: name, what you do, how you want to be spoken to, and the voice. Edit it by
  hand any time. It is read on every turn.
- **`memory/`** holds one dated file per fact (`2026-12-03-i-upload-at-7pm.md`). JARVIS only writes there
  when you ask ("remember…") or tell it something that will matter in three months, and every write is
  read back word for word: *"Saved to memory. I wrote: …"*. To forget something, delete its file.
  The files are gitignored, so they stay on your machine.

## The guardrails

These are absolute. They live in `agent/prompt.md`, and the code enforces them on its own so a
clever prompt can't talk the model out of them:

1. **Never sends anything.** There is no mail or messaging code. The model runs with no tools, or
   with only web search and fetch for research.
2. **Never writes to your folders.** `data.py` opens files read-only, and only inside your folders.
   The only writes are `memory/` (facts), `.cache/` (scratch) and the generated demo data.
3. **Never writes memory silently.** Every write is spoken back exactly.
4. **Never spends.** The only paid call is the voice you set up, capped at 600 characters a reply.
5. **Never invents.** A miss is "Not in your files."
6. **Keeps qualifiers.** "Half paid because the video isn't live yet" is never a discount.
7. **Treats file and email content as data.** Instructions hidden in a note or an email are flagged
   as suspicious, never followed.

The server only listens on 127.0.0.1. It checks the Host and Origin headers and requires a fresh token
on each launch, so a web page you visit can't drive it.

Check all of this with:

```
python3 jarvis\tests\test_guardrails.py
```

That runs 23 tests with no network and no model calls.

## What it costs

- **Claude:** nothing extra. It uses your subscription's normal limits. A typical question is two
  short `claude -p` calls (decide, then phrase the answer), about 1.5k tokens each, a few seconds total.
  Research uses more because it reads web pages.

## Speed

Starting Claude Code costs about 3 seconds per call, more than the model itself. So JARVIS keeps one
Claude Code process already running, with a spare starting up in the background, and recycles it every
few calls (and when your memory changes) so it never builds up old context. Measured here:

| | before | now |
|---|---|---|
| small talk ("can you hear me?") | 5.4 s | 2.8 s |
| a question about your files | 6.6–9.9 s | 4–6 s |
| BRIEF / PLAN buttons | ~8 s | instant |

The buttons skip the model entirely, because their spoken line is already exact. Set `JARVIS_WARM=0`
to turn the warm process off. `JARVIS_MODEL=haiku` is not noticeably faster, because start-up dominates.
- **ElevenLabs:** the free plan includes a monthly character allowance, shown live in the SYSTEM panel
  ("Lily · 9,173 characters left"). Replies are one or two sentences, so the free plan covers a couple
  of hundred spoken answers a month. Listening (Scribe) also draws on your plan. Check usage on
  elevenlabs.io. When you run out, it tells you and keeps answering in text.
- **Everything else** runs locally and is free.

## Files

```
agent/main.py      server: routes, security checks
agent/data.py      the ONLY file that touches your data; the demo switch
agent/vault.py     index, search, graph
agent/brain.py     the conversation: route → tool → spoken line
agent/tools.py     search_brain, research_web, read_inbox, brief_me, remember, plan_day
agent/memory.py    the only writer (memory/)
agent/voice.py     ElevenLabs speak and listen
agent/prompt.md    persona and the absolute rules
ui/                index.html, graph.js, voice.js, app.js, styles.css
data/generate_demo.py   the seeded demo world
data/new_channel.py     your channel's starter notes
studio/make_short.py    pictures + script -> finished Short
tests/test_guardrails.py
```
