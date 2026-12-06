#!/usr/bin/env python3
"""
Create your real channel's notes folder (once), and optionally point JARVIS at it.

    python3 jarvis/data/new_channel.py                 # -> Documents/GUTSSTown
    python3 jarvis/data/new_channel.py D:\\Notes\\Channel

Run by you, by hand. It never overwrites: a file that already exists is left
alone, so running it twice is safe. JARVIS itself still only READS this folder.
Keep the folder out of git: the Trade repo is public.
"""
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # jarvis/
TODAY = dt.date.today().isoformat()
CHANNEL = "Berserk by Guts"


def note(ntype, body, **meta):
    fm = "\n".join(f"{k}: {v}" for k, v in {"type": ntype, "date": TODAY, **meta}.items())
    return f"---\n{fm}\n---\n\n{body.strip()}\n"


NICHES = {
    "Story in 60 seconds": "One arc or one moment of the story, told start to finish in under a minute.",
    "Character breakdowns": "One character per short: who they are, what they want, the moment that defines them.",
    "Details you missed": "Symbols, foreshadowing and small details — the 'wait, really?' shorts.",
}

IDEAS = [  # (title, niche, angle)
    ("Who is Guts", "Character breakdowns", "The whole character in 60 seconds, for people who've never read it."),
    ("Griffith's dream", "Character breakdowns", "What he wanted, and what he was willing to pay for it."),
    ("Casca", "Character breakdowns", "Her place in the Band of the Hawk, told with respect."),
    ("The Dragon Slayer", "Details you missed", "The sword: where it comes from and why its description matters."),
    ("The Brand of Sacrifice", "Details you missed", "What the brand is and why it never lets Guts rest."),
    ("Behelits explained", "Details you missed", "What they are, without spoiling the big reveal."),
    ("The Band of the Hawk", "Story in 60 seconds", "From mercenaries to legends: the rise, in one minute."),
    ("The Golden Age in 60 seconds", "Story in 60 seconds", "The arc everyone starts with. Spoiler warning at the start."),
    ("Zodd the Immortal", "Character breakdowns", "Why every fight with him feels like a test."),
    ("The Skull Knight", "Details you missed", "Who he might be — clues only, clearly labelled as theory."),
]

FILES = {
    f"{CHANNEL}.md": note("channel", f"""
# {CHANNEL}

YouTube Shorts channel · handle **@GUTSSTown** · started {TODAY}.

What it is: Berserk, told and explained in under a minute. Original visuals
(animation or AI images I made) with an AI voiceover. Never the manga's own pages
or the anime's footage — see [[Copyright and AI rules]].

Series: [[Story in 60 seconds]], [[Character breakdowns]], [[Details you missed]].
How a short gets made: [[Making a short]]. Script format: [[Script template]].
After posting, log it: [[How to log a short]].
"""),
    "SOPs/Making a short.md": note("sop", f"""
# Making a short

1. Pick an idea from Ideas/ and change its `status:` from backlog to scripted.
   (`order:` is the running order JARVIS suggests; lower goes first. Change it freely.)
2. Write the script with the [[Script template]] — 120 to 150 words is about 50 seconds.
3. Hook in the first 2 seconds: a question or a bold line, not "hey guys".
4. Voiceover: generate it in ElevenLabs (or record it), and listen back once.
5. Visuals: your own animation or AI images in the style you choose — never scans of the
   manga or clips of the anime. See [[Copyright and AI rules]].
6. Captions on screen (most people watch muted). Music only from the YouTube Audio Library.
7. Upload as a Short: vertical 9:16, under 60 seconds. Title under 50 characters.
8. If AI visuals look realistic, tick "Altered or synthetic content" when uploading.
9. Log it in Shorts/ — see [[How to log a short]] — so JARVIS can tell you what works.

Part of [[{CHANNEL}]].
"""),
    "SOPs/Copyright and AI rules.md": note("sop", f"""
# Copyright and AI rules

- Never show manga pages, panel scans, PDFs of the manga, or anime clips. Content ID and
  copyright strikes apply; three strikes deletes the channel.
- Telling the story in my own words, over my own visuals, is commentary — that's the channel.
- No copyrighted music. YouTube Audio Library only.
- Theories are labelled as theories. Spoilers get a warning in the first second.
- AI voiceover and AI images are fine. Tick "Altered or synthetic content" when they look real.
- Every short needs its own idea — YouTube rejects channels of near-identical mass-made videos.
- Credit: "Berserk by Kentaro Miura" in the description of every short.

Part of [[{CHANNEL}]].
"""),
    "Templates/Script template.md": note("template", f"""
# Script template

**Hook (0–2 s):** one line that makes them stay. A question or a surprise.
**Setup (2–15 s):** who or what this is about, in plain words.
**The point (15–45 s):** the story beat, the detail, or the meaning.
**Payoff (45–55 s):** the line they'll remember.
**Loop / CTA (last 2 s):** a line that leads back to the start, or "follow for part 2".

Target: 120–150 words. Read it out loud once before recording.

Used by [[Making a short]].
"""),
    "Shorts/How to log a short.md": note("template", f"""
# How to log a short

After you post, make one note here per short, named after its title, like this:

    ---
    type: short
    date: 2026-12-10
    views: 0
    likes: 0
    subs: 0
    ---
    # Who is Guts

    Niche: [[Character breakdowns]]. Idea: [[Who is Guts]].

Update `views`, `likes` and `subs` a couple of days later (numbers only, no commas).
Then ask JARVIS "which short did best this month?" or "plan my day".

Part of [[{CHANNEL}]].
"""),
}
for name, desc in NICHES.items():
    FILES[f"Niches/{name}.md"] = note("niche", f"# {name}\n\n{desc}\n\nA series on [[{CHANNEL}]].")
for order, (title, niche, angle) in enumerate(IDEAS, 1):
    FILES[f"Ideas/{title}.md"] = note("idea", f"# {title}\n\n{angle}\n\nNiche: [[{niche}]]. For [[{CHANNEL}]].",
                                      status="backlog", order=order)


def default_folder():
    return os.path.join(os.path.expanduser("~"), "Documents", "GUTSSTown")


def update_env(folder):
    """Set JARVIS_DEMO=0 and JARVIS_FOLDERS in jarvis/.env, keeping every other line as it was."""
    path = os.path.join(ROOT, ".env")
    lines = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    want = {"JARVIS_DEMO": "0", "JARVIS_FOLDERS": folder}
    out, seen = [], set()
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in want and not line.lstrip().startswith("#"):
            out.append(f"{key}={want[key]}")
            seen.add(key)
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in want.items() if k not in seen]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


def main():
    folder = os.path.abspath(os.path.expanduser(sys.argv[1])) if len(sys.argv) > 1 else default_folder()
    if os.path.realpath(folder).startswith(os.path.realpath(os.path.dirname(ROOT)) + os.sep):
        sys.exit(f"{folder} is inside the Trade repo, which is public on GitHub. Pick a folder outside it.")
    made = skipped = 0
    for rel, text in FILES.items():
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, "x", encoding="utf-8") as fh:      # 'x': never overwrite your edits
                fh.write(text)
            made += 1
        except FileExistsError:
            skipped += 1
    print(f"{folder}\n  {made} notes created, {skipped} already there (left untouched)")
    try:
        yes = input("Switch JARVIS to this folder now? (y/n) ").strip().lower().startswith("y")
    except EOFError:
        yes = False
    if yes:
        update_env(folder)
        print("Done: jarvis/.env now has JARVIS_DEMO=0 and JARVIS_FOLDERS set. Restart JARVIS.")
        print("To go back to the demo later, change JARVIS_DEMO=0 to JARVIS_DEMO=1 in jarvis/.env.")
    else:
        print(f"Not switched. To switch later, put these two lines in jarvis/.env:\n"
              f"  JARVIS_DEMO=0\n  JARVIS_FOLDERS={folder}")


if __name__ == "__main__":
    main()
