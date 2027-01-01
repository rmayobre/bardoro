# AGENTS.md

Guidance for AI coding agents (and humans) working in Bardoro, this repository.

## What this repo does

Turns epubs into single, chaptered `.m4b` audiobooks using a self-hosted
[Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI) server, with a deep voice and corrected
pronunciations for invented names. Pipeline per book:

1. `find_unknown_words.py` lists words that are not in an English dictionary (mostly names and places).
2. A human or agent fills in a respelling for each word that is read wrongly.
3. `epub_to_kokoro.py` sends each prologue/chapter/interlude/epilogue to Kokoro, post-processes the audio with
   ffmpeg (lower pitch, slower tempo, bass boost), and combines everything into one `.m4b` with chapter markers.

## Layout

This repository is an AI skill project: `SKILL.md` at the root is the skill entry point (frontmatter `name` and
`description`), and the executable tooling lives in `scripts/`.

```
SKILL.md                   the skill (name: bardoro); the workflow an agent follows
.claude-plugin/            plugin.json + marketplace.json: the repo root is a Claude Code plugin and its own marketplace
install.sh                 human setup: .venv, packages, `bardoro` symlink in ~/.local/bin, then `bardoro check`
scripts/
  bardoro, bardoro.py      the `bardoro COMMAND` entry point for humans; maps commands to the scripts below
  epub_to_kokoro.py        main converter (resumable)
  find_unknown_words.py    unrecognised-word finder, exports .csv/.json/.py/.txt
  test_pronunciation.py    renders a word as written vs. respelled so it can be heard
  test_glossary.py         renders every glossary entry into one reviewable audio file with an index
  review_pronunciations.py plays test clips two at a time and writes the chosen result back to the glossary
  play_audio.py            cross-platform audio player (ffplay, mpv, VLC, afplay, pw-play, ...)
  voice_profiles.py        voice profile loader/CLI (voices/*.json); shared by the converter and test scripts
  deps.py                  startup checks: friendly errors for missing packages, ffmpeg and old Python
  check_setup.py           verifies the install (Python 3.9+, packages, ffmpeg/ffprobe, optionally the server)
  resources.py             finds glossaries (./ then user folder), voices (./ then skill) and epubs
  glossary_sources.py      follows shared glossary repositories (git) and layers the user's own glossary on top
  update_glossary.py       merges a book's pronunciations into a shared series glossary
  make-audiobook.sh        two-phase wrapper tying the above together
  requirements.txt         Python dependencies (ffmpeg/ffprobe come from the OS)
voices/                    shared voice profiles, one JSON per voice (tracked); chosen with --profile NAME
                           (also read from ./voices in the working directory, which wins)
(no glossaries/)           glossaries are NOT shipped: they are read from ./glossaries in the working directory, then
                           the user folder ~/.local/share/bardoro/glossaries ($BARDORO_HOME/glossaries); a public set
                           lives in rmayobre/book-glossaries, which users follow with `bardoro glossaries add` (copies go
                           in <user folder>/sources). scripts/resources.py does the lookup, and the epub
                           is found in . or ./books
books/                     source epubs (git-ignored; copyrighted)
<outdir>/<slug>.m4b      finished audiobook; <outdir> is the current directory or --output-dir (git-ignored)
<outdir>/<slug>_work/    per book: words.csv (TRACKED), chapters/, convert.log (kept so chapters can be redone)
.github/workflows/tests.yml GitHub Actions: runs the smoke test on pull requests and main (Python 3.9 and 3.14)
.github/workflows/release.yml GitHub Actions: publishes a release when main has a version that isn't released yet
release-notes/             one vX.Y.Z.md per release, used as the text of the GitHub release
tests/                     smoke_test.sh + fake_kokoro_server.py (no real TTS or network needed)
```

## Setup

`./install.sh` does all of the following and adds the `bardoro` command. By hand:

```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -r scripts/requirements.txt   # also needs ffmpeg and ffprobe on PATH
python scripts/check_setup.py                        # verifies Python, packages and ffmpeg; exits 1 if anything is missing
export KOKORO_URL=https://your-kokoro-server
```

## Everyday commands

```bash
# Phase 1: write <slug>_work/words.csv (stops so pronunciations can be filled in)
scripts/make-audiobook.sh "books/Some Book.epub" some-book --glossary glossaries/<series>.csv
# Phase 2 (same command again): convert to <slug>.m4b
scripts/make-audiobook.sh "books/Some Book.epub" some-book --glossary glossaries/<series>.csv
# Preview which sections will be read
scripts/make-audiobook.sh "books/Some Book.epub" some-book --list
# Hear respellings before a full run
python scripts/test_pronunciation.py --pronunciations some-book_work/words.csv --max 10 --fx
# Save a finished book's pronunciations for the next book in the series
python scripts/update_glossary.py some-book_work/words.csv glossaries/<series>.csv
```

Each of these also runs as `bardoro make ...`, `bardoro say ...`, `bardoro merge ...` (see `bardoro help`).

Extra flags for the converter go after `--`, for example `-- --tempo 0.88 --voice am_onyx`.

## Verify changes

Run `tests/smoke_test.sh` after editing anything under `scripts/`. It builds a tiny epub (with an apostrophe in its
title on purpose), runs both wrapper phases against a fake Kokoro server, and checks: names found, respellings (from
both a glossary and the book file) reach the server, three chapters and chapter markers in the `.m4b`, a rerun makes
no new server calls, and the glossary update works. It must print `ALL OK`. Do not test against the real server
unless the user asks, because full runs take a long time.

## Behaviours to preserve

- **Resumable:** finished `chapter_XX.flac` files are skipped, and existing chunk files are reused. Changing a
  pronunciation does not alter finished chapters; delete the chapter's `.flac` to redo it.
- **Paths:** book titles contain spaces and apostrophes ("The Brothers' War"). Use `concat_line()` for ffmpeg
  concat lists, sanitised work-folder names, and quote every shell variable.
- **Pronunciation files:** `.csv` (`word,count,pronunciation` or `word,pronunciation`), `.json`, `.py` (parsed with
  `ast.literal_eval`, never executed), or `.txt` (`word = pronunciation`). Blank pronunciations are ignored (blank = keep Kokoro's own
  pronunciation; glossaries keep blank rows to record that a word was reviewed, and `update_glossary.py` copies them from
  a glossary but not from a `words.csv`, told apart by its `count` column). Several
  files can be given; later ones win. Replacement is whole-word, case-sensitive, longest match first.
- **Shared glossaries:** never write to a downloaded copy in `sources/`; changes go to the user's own glossary, which is
  layered on top (there a blank cancels the shared respelling). A book pins the version it first used in
  `<slug>_work/shared-glossaries/`. Adding a repository applies nothing by itself. Fetch over https or ssh only, and read
  only the CSV files and `glossaries.json`. The format is defined in `FORMAT.md` in rmayobre/book-glossaries.
- **Speed vs. tempo:** keep the server `--speed` at 1.0 and use `--tempo` (ffmpeg) to slow delivery. Heavy server-side
  slowing and exaggerated voicepacks caused mispronunciations earlier.
- **Voice settings** come from a flag, else the `--profile` JSON in `voices/`, else the built-in defaults in
  `voice_profiles.py`. The settings used are recorded in `<work>/voice_settings.json` and a rerun with different ones warns.
- **Voice blend syntax** (`am_onyx(4)+am_adam(1)`) is a Kokoro-FastAPI feature. If the server rejects it, fall back
  to a plain voice such as `am_onyx`.
- CSV files are written with `\n` line endings so diffs and `sed` behave.

## Rules for agents

- Never invent a pronunciation. Use what the user says about the book, official audiobook or author guidance, and
  trusted wikis; mark anything uncertain and ask. Leave `pronunciation` blank for words that already sound right.
- Ask for the Kokoro URL and any book context instead of assuming. Do not hardcode a server URL in committed files;
  it comes from `KOKORO_URL` or `--url`.
- Do not commit epubs or generated audio (`.gitignore` covers them). Do commit `<slug>_work/words.csv`; that is the
  reusable work. Do not add glossaries to this repository: they belong in the user's own folders (or a separate
  glossary repository).
- Standard library first: add a third-party package only when it clearly saves a lot of code. Declare it in
  `scripts/requirements.txt` AND `pyproject.toml` (lower bound plus `<next major`) and import it lazily through
  `deps.require()` so a missing package gives an install hint, not a traceback. Keep code Python 3.9 compatible.
- Prefer small, additive changes to `scripts/`; keep the scripts dependency-light (see `requirements.txt`) and make
  new options discoverable via `--help` and the module docstring.
- The workspace an agent runs in may not be able to reach the user's Kokoro server. If it cannot, prepare everything
  up to the final command and give the user the exact command to run, rather than retrying other routes.

## Skill and plugin

`SKILL.md` is the Claude skill `bardoro` and is the single source of truth. If workflow steps or flags change,
update it in the same change. To install it, copy or symlink this directory into a skills folder (for example
`~/.claude/skills/bardoro`) or zip it and upload it in Claude.

The repository root is also a Claude Code plugin (`.claude-plugin/plugin.json`) and a marketplace that lists it
(`.claude-plugin/marketplace.json`, `"source": "./"`). Users install it with `/plugin marketplace add rmayobre/bardoro`
and `/plugin install bardoro@bardoro`; the skill loads as `bardoro:bardoro` because a plugin with `SKILL.md` at its
root loads as a single skill. Keep these true (the smoke test checks most of them):

- The `name` in `SKILL.md`, `plugin.json` and the marketplace entry stay the same.
- `version` in `plugin.json`, `pyproject.toml` and `scripts/bardoro.py` stays in step. Users stay on a plugin
  version until it changes, so bump all three when a change should reach plugin users.
  Merging a new version to main publishes it as a GitHub release, so add `release-notes/vX.Y.Z.md` in the same change
  (without it, the notes are generated from the merged pull requests).
- Never write user data into the skill folder by default: a plugin update replaces it. User-wide glossaries go in
  `resources.user_glossaries()` (`update_glossary.py --user`).
- No top-level `bin/` directory: claude.ai and Cowork refuse to install a plugin that has one. The human command lives
  in `scripts/`.
- Run `claude plugin validate .` after editing either manifest. The `CLAUDE.md at the plugin root` warning is expected
  (it is for contributors, not plugin users).
- New human-facing scripts get a `bardoro` subcommand in `scripts/bardoro.py` and a row in the README table.
