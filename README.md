# Bardoro

A bard for your bookshelf: turn an epub into a single, chaptered `.m4b` audiobook using your own [Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI)
server, with a deep narrator voice and the names in the book pronounced correctly.

Most text-to-speech stumbles on invented names (Urza, Tocasia, Kroog). This toolkit finds the words a dictionary
doesn't know, lets you give each one a respelling, and applies those fixes before anything is sent to the server.
Pronunciations are saved per book and per series, so the work carries over to the next book in the same universe.

- Reads the prologue, chapters, interludes and epilogue in order; skips copyright pages, contents, acknowledgments, etc.
- Deep voice from a blend of Kokoro voices plus ffmpeg post-processing (lower pitch, slower pace, bass boost).
- Combines everything into one `.m4b` with chapter markers, ready for any audiobook player.
- Resumable: stop at any point and rerun the same command to carry on.

> Agent and contributor notes live in [AGENTS.md](AGENTS.md).

## Quick start

```bash
git clone https://github.com/rmayobre/bardoro && cd bardoro
./install.sh                                   # .venv + packages, puts `bardoro` in ~/.local/bin, checks ffmpeg
export KOKORO_URL=https://your-kokoro-server

bardoro make "Some Book.epub" some-book        # 1st run: writes some-book_work/words.csv; fill in respellings
bardoro say --pronunciations some-book_work/words.csv --max 10 --fx   # optional: hear a few first
bardoro make "Some Book.epub" some-book        # 2nd run: writes some-book.m4b
```

Prefer to let Claude do it? Install the plugin instead (see [Using it with Claude](#using-it-with-claude)):
`/plugin marketplace add rmayobre/bardoro`, then `/plugin install bardoro@bardoro`.

## How it works

```
book.epub
   │  find_unknown_words.py      words not in an English dictionary  ──►  words.csv
   │                                                                         │ you fill in respellings
   ▼                                                                         ▼
epub_to_kokoro.py  ◄───────────────────────────  glossaries/<series>.csv + words.csv
   │  split into chapters → apply respellings → Kokoro server → ffmpeg deep-voice → chapter_XX.flac
   ▼
<slug>.m4b   (one file, chapter markers)
```

## Requirements

- **Python 3.9 or newer.** Tested on 3.11-3.13; the code is syntax-checked for 3.9 but not run there.
- **Python packages** (installed with pip, see below): `ebooklib`, `beautifulsoup4`, `pyspellchecker`. Everything
  else the scripts use is in the standard library. Version ranges are in `scripts/requirements.txt` and `pyproject.toml`.
- **System programs, not installable with pip:** `ffmpeg` and `ffprobe` on your `PATH`
  (`sudo apt install ffmpeg`, `brew install ffmpeg`, or `winget install ffmpeg`).
- **A running Kokoro-FastAPI server** you can reach over HTTP(S). The scripts only talk to the URL you give them.

## Setup

**The easy way (macOS, Linux, WSL):** run `./install.sh` from this folder. It creates `.venv/` here, installs the
packages into it, links the `bardoro` command into `~/.local/bin` (change with `--bin-dir DIR`, skip with
`--no-link`), and runs `bardoro check`. It installs nothing else, and you can rerun it any time. To uninstall, delete
`~/.local/bin/bardoro` and `.venv/`. If `~/.local/bin` is not on your `PATH` it prints the line to add.

**By hand:** use an isolated environment (`venv`, `uv` or `conda`) so nothing is installed into your global Python. One command
installs everything and then verifies it (run it from this folder; on Windows use `.venv\Scripts\activate` instead of
`. .venv/bin/activate`):

```bash
python3 -m venv .venv && . .venv/bin/activate && python -m pip install -r scripts/requirements.txt && python scripts/check_setup.py
```

`check_setup.py` imports each package, runs `ffmpeg -version` and `ffprobe -version`, and exits non-zero with a line
marked `MISSING` for anything that is not ready. It changes nothing. To also test your server (one GET request):
`python scripts/check_setup.py --url https://your-kokoro-server`.

With [uv](https://docs.astral.sh/uv/) you can skip the manual environment: the scripts carry inline dependency
metadata, so `uv run scripts/check_setup.py` and `uv run scripts/find_unknown_words.py book.epub` fetch what they need.
(`scripts/make-audiobook.sh` uses a `.venv` in this folder when there is one, else whichever `python3` is first on `PATH`.)

Tell the tools where your server is once, instead of passing `--url` every time:

```bash
echo 'export KOKORO_URL=https://your-kokoro-server' >> ~/.bashrc    # or ~/.zshrc
source ~/.bashrc
```

## Making an audiobook

`bardoro make` (the wrapper `scripts/make-audiobook.sh`) works in two steps. Run the same command twice. The examples
below use the `bardoro` command from `./install.sh`; without it, run `scripts/bardoro` from this folder instead, or
call the scripts directly (`bardoro make` is `scripts/make-audiobook.sh`, and the other commands map to the scripts
listed under [The `bardoro` command](#the-bardoro-command)).

```bash
cp "/path/to/Some Book.epub" books/

# Step 1: find unusual words and write some-book_work/words.csv, then stop
bardoro make "books/Some Book.epub" some-book --glossary some-series

# Fill in the pronunciation column for any word that sounds wrong (leave the rest blank).
# Then listen to a few before committing to the full run:
bardoro say --pronunciations some-book_work/words.csv --max 10 --fx

# Step 2: convert (run the exact same command again)
bardoro make "books/Some Book.epub" some-book --glossary some-series
```

The result is `some-book.m4b` in the folder you ran the command from (pass `--output-dir DIR` to put it elsewhere), with the working files in `some-book_work/` beside it. Keep that folder: to fix a chapter, edit `words.csv`, delete the chapter's `.flac` and rerun. `--glossary` is optional and can be repeated. It takes a path or a bare name found in `./glossaries` or your user
glossary folder (see [Where glossaries live](#where-glossaries-live)). The book's own `words.csv` is applied last and
wins on conflicts.

Other things you can do with the wrapper:

```bash
bardoro make "books/Some Book.epub" some-book --list                  # preview which sections would be read
bardoro make "books/Some Book.epub" some-book -- --tempo 0.88         # extra flags go to the converter after --
bardoro make "books/Some Book.epub" some-book --refresh               # regenerate words.csv (overwrites it!)
bardoro make "books/Some Book.epub" some-book --output-dir ~/Audiobooks   # put the .m4b and working files elsewhere
```

### Fixing pronunciations

Open `<slug>_work/words.csv`:

```csv
word,count,pronunciation
Urza,412,Er-zuh
Tocasia,96,
```

Write the pronunciation as a respelling a text-to-speech model will read naturally: lowercase syllables joined by
hyphens, with doubled vowels or a familiar word to carry the sound. Leave it blank where the word already sounds
right, since blank rows are ignored.

- A blank pronunciation (`Urza,` or just `Urza`) means leave Kokoro's own pronunciation alone; the word is not respelled.
- Matching is whole-word and case-sensitive, and longer entries win, so `Urza Planeswalker` beats `Urza`.
- A pronunciation file can be `.csv`, `.json`, `.py` (a `PRONUNCIATIONS = {...}` dict) or `.txt` (`word = pronunciation`).
- When you finish a book, save its pronunciations for the next one in the series:

  ```bash
  bardoro merge some-book_work/words.csv some-series           # ./glossaries/some-series.csv
  bardoro merge some-book_work/words.csv some-series --user    # or your user glossary folder, for every project
  ```

New pronunciations only affect chapters generated afterwards. To redo a chapter, delete its
`<slug>_work/chapters/chapter_XX.flac` and rerun.

### Maintaining one glossary for a series

Books in the same universe share names, so keep **one main glossary per series** (in `./glossaries` or your user glossary folder, see below) and feed each new
book into it. New respellings are easiest to trust if they go into a small per-book *staging* glossary first, get
reviewed by ear, and only then are merged into the main one. For example, for Magic: The Gathering novels
(`magic-the-gathering.csv`, with staging glossaries such as `magic-the-gathering-bloodlines.csv`, all in `./glossaries`):

```bash
# 1. First book of the series: build the main glossary from its filled-in words.csv, then check it by ear
bardoro merge brothers-war_work/words.csv magic-the-gathering
bardoro test-glossary magic-the-gathering
bardoro review magic-the-gathering         # 1 / 2 / r; a pick of clip 1 leaves the row blank

# 2. Next book: find its words. Words the main glossary already covers can stay blank in words.csv;
#    fill in only the new names. Then save those as a staging glossary.
bardoro make "books/Bloodlines.epub" bloodlines --glossary magic-the-gathering
bardoro merge bloodlines_work/words.csv magic-the-gathering-bloodlines

# 3. Review the staging glossary by ear (it is updated as you choose)
bardoro test-glossary magic-the-gathering-bloodlines
bardoro review magic-the-gathering-bloodlines

# 4. Convert with both glossaries: main first, then the staging one
bardoro make "books/Bloodlines.epub" bloodlines \
  --glossary magic-the-gathering \
  --glossary magic-the-gathering-bloodlines

# 5. Happy with it? Preview, then merge the staging glossary into the main one
bardoro merge glossaries/magic-the-gathering-bloodlines.csv magic-the-gathering --dry-run
bardoro merge glossaries/magic-the-gathering-bloodlines.csv magic-the-gathering
```

Repeat steps 2 to 5 for each further book. Because every staging glossary only holds words the main one lacks,
merging several of them rarely clashes.

### Where glossaries live

No glossaries ship with Bardoro: you build your own from your books, or
[follow a shared set](#following-shared-glossaries).

A bare glossary name such as `magic-the-gathering` (for `--glossary`,
`test_glossary.py`, `review_pronunciations.py` and `update_glossary.py`) is looked up in two folders, and the first
match wins:

| Folder | Scope | Notes |
|---|---|---|
| `./glossaries` | This project | The folder you run the command from. A new glossary made by name goes here. |
| Your user glossary folder | Every project on this machine | `~/.local/share/bardoro/glossaries` (`$XDG_DATA_HOME/bardoro/glossaries` if set, `%APPDATA%\bardoro\glossaries` on Windows, or `$BARDORO_HOME/glossaries`). It is outside the skill, so plugin updates and fresh copies never touch it. `bardoro user-dir` prints it. |

To keep a series glossary for all your projects, save to the user folder with `--user`:

```bash
bardoro merge some-book_work/words.csv magic-the-gathering --user
```

If only `./glossaries` has a glossary of that name, `--user` starts from it and leaves it unchanged. `bardoro where`
lists the folders in search order. Glossaries are never kept in the skill or plugin folder, which updates replace.

### Following shared glossaries

A glossary repository is a git repository of pronunciations that you can follow. Add it once, then use its glossaries by
name. [book-glossaries](https://github.com/rmayobre/book-glossaries) has sets for Warcraft and Magic: The Gathering.

```bash
bardoro glossaries add https://github.com/rmayobre/book-glossaries
bardoro make "Some Book.epub" some-book --glossary warcraft
```

| Command | What it does |
|---|---|
| `bardoro glossaries add URL [--name NAME]` | Follow a repository. Private ones work too, using the git login already on your computer. |
| `bardoro glossaries list` | Show every glossary you have, where it comes from and the date of the version you have. |
| `bardoro glossaries update [NAME ...]` | Get the latest version of all followed repositories, or of the ones you name. |
| `bardoro glossaries remove NAME` | Stop following a repository and delete the downloaded copy. |
| `bardoro glossaries check [DIR]` | Test a glossary repository of your own against the format. |

- **Updates:** Bardoro looks for a newer version the first time a book uses a shared glossary, then keeps that version for
  the whole book, so a name can't change halfway through. If you are offline it warns you and uses the copy it has. To
  update partway through a book, add `--update-glossaries` to `bardoro make`; finished chapters stay as they are.
- **Your own changes:** the downloaded copy is never edited. A glossary of yours with the same name, in `./glossaries` or
  your user glossary folder, is applied on top, so it only needs the words you want to change. A blank pronunciation there
  cancels the shared one and goes back to Kokoro's own. `bardoro merge` and `bardoro review` save to your glossary.
- **Same name in two repositories:** use the full name, such as `--glossary book-glossaries/warcraft`.
- **Safety:** addresses must be `https` or `ssh`, only CSV and JSON files are read, and nothing in a repository is run.

To share your own, lay out a repository as the
[format guide](https://github.com/rmayobre/book-glossaries/blob/main/FORMAT.md) describes, and run
`bardoro glossaries check` in it.

**Which file wins** (the order matters):

| Situation | Rule |
|---|---|
| Converting with several `--glossary` files | Later files override earlier ones, and the book's own `words.csv` is applied last of all. Put the main glossary first and the staging one after it. |
| A blank pronunciation in a later file | Never cancels an earlier respelling. Blank means "nothing to apply", so the earlier file's entry still applies. To drop a respelling, blank or delete it in the file that contains it. |
| `update_glossary.py SOURCE GLOSSARY` | The first file is the one being merged in and the second is the one written. Words missing from GLOSSARY are added. If both have the word with different pronunciations, GLOSSARY keeps its own and the clash is printed as a `conflict`. `--overwrite` makes SOURCE win instead. |
| Merging several sources one after another | Without `--overwrite`, whichever is merged first wins a clash, so run each with `--dry-run` and read the conflicts. To make one source win, merge it last with `--overwrite`. |
| A blank row already in GLOSSARY | Counts as an existing decision ("keep Kokoro's pronunciation") and is kept, even against a filled-in source entry, unless `--overwrite`. |
| A blank row in SOURCE | Copied when SOURCE is a glossary (`word,pronunciation`), because there it means you reviewed the word and chose Kokoro's own pronunciation. With `--overwrite` it also replaces a respelling in GLOSSARY. Skipped when SOURCE is a book's `words.csv` (it has a `count` column), where blank may only mean the word hasn't been checked. To record those choices, use a staging glossary and `bardoro review`, or add the row by hand (`Karn,`). |

### Voice profiles

A voice profile is a small JSON file holding a voice and its settings. Profiles are read from `./voices` in your
working folder first, then from the `voices/` that ships with Bardoro. Choose one per book:

```bash
bardoro voices list                                                    # what is available
bardoro make "books/Some Book.epub" some-book --profile deep-narrator
bardoro voices new gravel --from deep-narrator --voice am_michael --pitch 0.9   # saved to ./voices/gravel.json
```

Profiles also work with `test_pronunciation.py` and `test_glossary.py` (`--profile NAME`). Settings are chosen in this
order: a command-line flag, then the profile, then the built-in default. Shipped profiles: `deep-narrator` (the
default sound) and `plain-onyx` (no post-processing). See `voices/README.md` for the file format. The settings used
for a book are saved in `<slug>_work/chapters/voice_settings.json`, and the converter warns if a rerun uses different
ones, since finished chapters keep the old voice.

### Voice and pace

Defaults: voice blend `am_onyx(4)+am_adam(1)`, pitch `0.94`, tempo `0.90`, bass `4` dB. Pass overrides to the converter after `--` (they beat the profile):

| Flag | Meaning |
|---|---|
| `--tempo 0.88` | Final speaking speed. Lower is slower; 0.88 to 0.92 is a good range. |
| `--pitch 0.92` | Pitch shift. Lower is deeper; go in small steps. |
| `--voice am_onyx` | Voice or blend. Use a plain voice if your server rejects blend syntax. |
| `--bass 4` | Low-shelf bass boost in dB. |
| `--no-fx` | Skip the ffmpeg deep-voice processing. |
| `--speed 1.0` | Server-side speed. Leave it near 1.0 and use `--tempo` to slow things down. |
| `--log FILE` | Where to write the progress log. Default: `<slug>_work/chapters/convert.log` (one per book, appended on reruns). |

### Which sections are read

`epub_to_kokoro.py` reads the book's reading order and keeps sections that start with Prologue, Prelude, Chapter,
Epilogue, Interlude, Introduction, Foreword, Preface, Afterword, Part or Book, plus any long section. It skips contents,
copyright, dedication, acknowledgments, about the author, notes and similar. Part and Book title pages are very short,
so they become short clips. Adjust `INCLUDE_RE`, `SKIP_RE` and `MIN_CHARS_OTHER` at the top of the script to change
this, and use `--list` to preview.

**Chapter titles.** Normally a section is titled from its own heading ("Part One: The Golden Boy"). Some epubs show
the chapter title as an image, so the text has no heading; then the title comes from the epub's table of contents, else
from the image's alt text when it is a number ("Chapter 7"), else it continues the numbering. These titles are also
spoken at the start of the section.

**Stray text.** Watermarks such as `OceanofPDF.com` are removed from every section before it is read, and are ignored by
`find_unknown_words.py`. To strip another site's tag, add it to `STRAY_RE` at the top of `epub_to_kokoro.py`.

## The `bardoro` command

`bardoro` is one entry point for every script below, so you do not need to remember file names or activate the
virtual environment (it uses this folder's `.venv` automatically). Everything after the command name is passed to the
script unchanged, so `bardoro COMMAND --help` shows that command's flags, and the flags in [Tools](#tools) apply.

| Command | Runs | What it does |
|---|---|---|
| `bardoro make EPUB SLUG [options]` | `make-audiobook.sh` | Two-step wrapper: find words, then convert |
| `bardoro words EPUB` | `find_unknown_words.py` | List words a dictionary does not know |
| `bardoro convert EPUB` | `epub_to_kokoro.py` | Convert an epub directly |
| `bardoro say [WORD ...]` | `test_pronunciation.py` | Hear a word as written vs. respelled |
| `bardoro test-glossary [FILE ...]` | `test_glossary.py` | Render a glossary into one audio file for review |
| `bardoro review [DIR ...]` | `review_pronunciations.py` | Choose between clips; updates the glossary |
| `bardoro merge SOURCE GLOSSARY` | `update_glossary.py` | Merge a book's `words.csv` into a series glossary |
| `bardoro glossaries {add,list,update,remove,check}` | `glossary_sources.py` | Follow shared glossary repositories (see [Following shared glossaries](#following-shared-glossaries)) |
| `bardoro voices {list,show,new}` | `voice_profiles.py` | Manage voice profiles |
| `bardoro play FILE` | `play_audio.py` | Play an audio file |
| `bardoro check [--url URL]` | `check_setup.py` | Verify Python, packages, ffmpeg and the server |
| `bardoro epubs` / `bardoro where` | `resources.py` | List epubs here and in `./books` / show the folders searched |
| `bardoro user-dir` | `resources.py` | Print your user glossary folder (see [Where glossaries live](#where-glossaries-live)) |

`bardoro help` lists them and `bardoro --version` prints the version. Without installing, run `scripts/bardoro` from
this folder. On Windows without WSL use `python scripts\bardoro.py COMMAND ...`; every command works there except
`make`, which needs bash (run `words` and then `convert` instead).

## Tools

Every script supports `--help`. All flags are listed here. Each one can also be run through `bardoro` (see above).

### `scripts/make-audiobook.sh EPUB SLUG [options] [-- converter flags]` (`bardoro make`)

Two-step wrapper: finds words on the first run, converts on the second. The epub can be a bare file name; it is
looked for in the current folder and `./books`.

| Flag | Meaning |
|---|---|
| `--glossary FILE` | Shared pronunciations applied first: a path, or a bare name found in `./glossaries` or your user glossary folder. Repeatable; later files override earlier ones and the book's `words.csv` always wins (see "Maintaining one glossary for a series"). |
| `--update-glossaries` | Get the latest version of shared glossaries. Without it, a book keeps the version it started with. |
| `--url URL` | Kokoro server URL. Default: `$KOKORO_URL`. |
| `--output-dir DIR` | Where `<slug>.m4b` and `<slug>_work/` go. Default: the current directory. |
| `--list` | Only preview which sections would be read. |
| `--refresh` | Regenerate `words.csv` even if it exists (overwrites it!). |
| `--profile NAME` | Voice profile from `./voices` or the shipped `voices/`. |
| `--list-profiles` | Show the available voice profiles and exit. |
| `-- ...` | Everything after `--` goes to `epub_to_kokoro.py`. |

### `scripts/find_unknown_words.py EPUB` (`bardoro words`)

Lists words that are not in an English dictionary (mostly names and places). The result, `words.csv`, holds every unrecognised word (names, invented terms, dialect and the odd fragment), not only names. Books started before the rename have `names.csv`; `make-audiobook.sh` renames it to `words.csv` automatically.

| Flag | Meaning |
|---|---|
| `--out [FILE]` | Save the full list. Format follows the extension: `.csv`, `.json`, `.py`, `.txt`. With no file name, writes `<epub name>_unknown_words.txt`. |
| `--min-count N` | Ignore words seen fewer than N times (default 2). |
| `--top N` | How many words to print (default 80). |
| `--known FILE` | Text file of extra words to treat as known, one per line. |

### `scripts/epub_to_kokoro.py EPUB` (`bardoro convert`)

Converts an epub to a chaptered `.m4b`. Resumable.

| Flag | Meaning |
|---|---|
| `--url URL` | Kokoro server URL. Default: `$KOKORO_URL`, else `http://localhost:8880`. |
| `--profile NAME` | Voice profile from `voices/` (or a path to a profile `.json`). Flags below override it. |
| `--voice VOICE` | Voice or blend (default `am_onyx(4)+am_adam(1)`). |
| `--speed X` | Server-side speed (default 1.0; keep near 1.0). |
| `--pitch X` | Pitch shift (default 0.94). |
| `--tempo X` | Final speaking speed (default 0.90). |
| `--bass DB` | Low-shelf bass boost in dB (default 4). |
| `--no-fx` | Skip the deep-voice ffmpeg processing. |
| `--pronunciations FILE...` | One or more `.csv`, `.json`, `.py` or `.txt` files. Later files win. |
| `--no-roman-numerals` | Do not spell out Roman numerals. By default II-XX after a name become "the Second", "the Third", ... (`Terenas Menethil II`), and after Part/Book/Chapter/Act/etc. become numbers (`Part II` -> "Part two"). Glossary entries are applied first, so a row like `Menethil II,Menethil the Second` always wins. A lone `I`, `V` or `X` is never changed. |
| `--out FILE` | Output file, `.m4b` or `.mp3`/`.m4a`. Default: `<epub name>.m4b`. |
| `--work DIR` | Folder for chapter files. Default: `<epub name>_chapters`. |
| `--log FILE` | Progress log to append to. Default: `<work>/convert.log`. |
| `--list` | Only list the sections that would be read. |

### `scripts/test_pronunciation.py [WORD ...]` (`bardoro say`)

Saves each word as written and respelled so you can compare. With no words, tests the filled-in entries of the
pronunciation files.

| Flag | Meaning |
|---|---|
| `--pronunciations FILE...` | Files to read respellings from. |
| `--url URL` | Kokoro server URL. Default: `$KOKORO_URL`. |
| `--profile NAME` | Voice profile; its settings (including whether to apply the deep-voice processing) are used. |
| `--voice VOICE` | Voice or blend (same default as the converter). |
| `--speed X` | Server-side speed (default 1.0). |
| `--fx` / `--no-fx` | Apply (or skip) the deep-voice processing. Off by default unless the profile turns it on. |
| `--pitch X`, `--tempo X`, `--bass DB` | Used with `--fx` (same defaults as the converter). |
| `--sentence TEXT` | Custom test sentence; `{word}` is replaced (default: "The name {word} echoed through the hall."). |
| `--max N` | Limit when testing a whole file (default 20). |
| `--out-dir DIR` | Where the test clips go (default: the OS temp folder, `<tmp>/bardoro-<user>/pronunciation_tests`). |

### `scripts/test_glossary.py [GLOSSARY ...]` (`bardoro test-glossary`)

Renders every entry of the glossaries (default: every `.csv` in `./glossaries` and your user glossary folder) as written and respelled, and joins the
clips into one review file per glossary with a timestamped index, so you can listen straight through and note the
respellings that sound wrong. Clips are reused on reruns; a changed respelling gets a new clip.

| Flag | Meaning |
|---|---|
| `GLOSSARY` | A glossary path or bare name such as `warcraft`. Default: every glossary in `./glossaries` and your user glossary folder. |
| `--words WORD...` | Only test these words. |
| `--max N`, `--start N` | Test N entries, skipping the first `--start`. |
| `--respelled-only` | Skip the as-written clip. |
| `--list` | Show what would be tested; no server needed. |
| `--url`, `--profile`, `--voice`, `--speed`, `--pitch`, `--tempo`, `--bass`, `--sentence` | Same as `test_pronunciation.py`. |
| `--no-fx` | Skip the deep-voice processing (it is on by default so clips match a real run). |
| `--out-dir DIR` | Default: the OS temp folder, `<tmp>/bardoro-<user>/pronunciation_tests`; output is `<dir>/<glossary>/<glossary>_review.flac` and `.txt`. |

### `scripts/review_pronunciations.py [TEST_DIR ...]` (`bardoro review`)

Plays the clips made by `test_glossary.py` two at a time (clip 1 is Kokoro's own pronunciation, clip 2 is the
respelling) and asks which sounds best. When every word is decided, the glossary is updated: the respelling is kept
if you pick clip 2, and the second column is left **blank** if you pick clip 1. Choices are saved after every word, so
you can quit and resume. Once a word is decided, its two clips move into `clips/reviewed/`; clips in a folder
called `reviewed` are ignored on later runs, so a rerun only plays what is left (`test_glossary.py` also reuses them
instead of re-rendering).

| Prompt | Meaning |
|---|---|
| `1` / `2` | Clip 1 / clip 2 sounds best. |
| `r` | Hear both clips again. |
| `q` | Save progress and quit (the glossary is only written once all words are decided, or with `--apply`). |

| Flag | Meaning |
|---|---|
| `TEST_DIR` | A folder in `<tmp>/bardoro-<user>/pronunciation_tests/` or a glossary name. Default: all of them. |
| `--shuffle` | Randomise which clip plays first (a blind test). `--shuffle-words` randomises the word order. |
| `--show-respelling` | Print the respelling next to each word. |
| `--redo` | Ask again about words already decided, including their clips in `reviewed/`. |
| `--apply` | Write the decisions made so far without asking more. |
| `--dry-run` | Show the glossary changes without writing anything: no glossary edit, no saved choices, no clips moved. |

A book's own `<slug>_work/words.csv` is applied after the glossary and still wins, so edit it too if a book already
carries an old respelling.

### `scripts/play_audio.py FILE` (`bardoro play`)

Plays an audio file on Linux, macOS or Windows with whatever is installed (ffplay, mpv, VLC, afplay, pw-play, paplay,
sox, aplay, Windows SoundPlayer), converting to wav with ffmpeg when a player needs it. Verified on Linux only.

| Flag | Meaning |
|---|---|
| `--start TIME` | Start offset such as `90`, `12:05` or `1:30:00` (ffplay, mpv, VLC). |
| `--list-players` | Show the players found on this machine. |
| `AUDIO_PLAYER` (env) | Force a player command, for example `AUDIO_PLAYER="mpv --no-video"`. |

### `scripts/voice_profiles.py {list,show,new}` (`bardoro voices`)

Manages voice profiles in `./voices` and the shipped `voices/`: `list` shows every profile, `show NAME` prints one, and
`new NAME` creates `./voices/NAME.json` (`--from PROFILE`, `--description`, `--voice`, `--speed`, `--pitch`, `--tempo`,
`--bass-db`, `--fx on|off`, `--force` to overwrite, `--shared` to save into the shipped `voices/` instead; a plugin
update replaces that folder, so keep your own profiles in `./voices`).

### `scripts/glossary_sources.py {add,list,update,remove,check}` (`bardoro glossaries`)

Follows shared glossary repositories, or checks one; see [Following shared glossaries](#following-shared-glossaries).
`add` takes `--name NAME`, and `remove` takes `--force` to delete a downloaded copy you edited. Needs `git`. Downloaded
copies are kept in `sources/` beside your user glossary folder.

### `scripts/update_glossary.py SOURCE GLOSSARY` (`bardoro merge`)

Merges a book's pronunciations, or a staging glossary, into a shared series glossary. Filled-in entries are copied, and so are blank rows from another glossary (Kokoro's own pronunciation was chosen); blank rows in a book's `words.csv` are skipped. Existing entries in the target win unless `--overwrite`, and every clash is printed. Blank rows already in the target are kept. See "Maintaining one glossary for a series" for the full ordering rules.

| Flag | Meaning |
|---|---|
| `--dry-run` | Print the changes without writing. |
| `--overwrite` | Let the book's entries replace existing glossary entries that differ. |
| `--user` | Write to your user glossary folder instead (see [Where glossaries live](#where-glossaries-live)). If only `./glossaries` has that name, it is the starting point and is left unchanged. |

`GLOSSARY` can be a path or a bare name. A bare name is looked up in `./glossaries`, then your user glossary folder; a
new name is created in `./glossaries` (or the user folder with `--user`). If a followed repository has that name, only
words it lacks, or that you change with `--overwrite`, are saved to your own glossary.

### `scripts/check_setup.py` (`bardoro check`)

Checks Python 3.9+, the packages, and `ffmpeg`/`ffprobe`, printing `ok` or `MISSING` for each and exiting 1 if anything
required is missing. It installs nothing.

| Flag | Meaning |
|---|---|
| `--url URL` | Also test this Kokoro server (one GET to `/v1/audio/voices`). |
| `--check-server` | Test the server in `$KOKORO_URL`. |

## Project layout

```
SKILL.md          the Claude skill (entry point)
.claude-plugin/   plugin.json and marketplace.json, so Claude Code can install the skill as a plugin
install.sh        sets up .venv and the `bardoro` command
scripts/          the scripts above, the `bardoro` command, requirements.txt, check_setup.py
pyproject.toml    project metadata (python and package requirements) for uv and other tools
voices/           shipped voice profiles (your own go in ./voices)
books/            your epubs (git-ignored)
<slug>.m4b        written to the current directory (or --output-dir), git-ignored
<slug>_work/      words.csv (tracked), chapters/ and logs, next to the .m4b (keep it to redo chapters)
tests/            smoke test and a fake Kokoro server
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `No Kokoro server URL` | Set `KOKORO_URL` or pass `--url`. The URL must start with `http://` or `https://`. |
| `Missing Python package ...` | Rerun `./install.sh`, or activate your virtual environment and run `python -m pip install -r scripts/requirements.txt`; `bardoro check` shows what is missing. |
| `'ffmpeg' was not found on PATH` | Install ffmpeg (it includes ffprobe) and open a new terminal. |
| `Could not read ... as an epub` | The file is not a valid epub or is DRM-protected. Remove the DRM or use another copy. |
| Server rejects the voice | Use `--voice am_onyx` (plain voice instead of a blend). |
| A word is still said wrong | Respell it in `words.csv`, check it with `bardoro say`, delete the affected chapter's `.flac`, rerun. |
| Pace is too fast | Lower `--tempo` (for example 0.88). Keep the server `--speed` at 1.0. |
| Speech sounds slurred or robotic | Avoid heavy server-side slowing or unusual voice blends; get depth from `--pitch` and the bass boost instead. |
| Chapter missing or wrong order | Run with `--list` and adjust the section patterns at the top of `epub_to_kokoro.py`. |
| Interrupted run | Rerun the same command; finished chapters and chunks are reused. |
| `bardoro: command not found` | Run `./install.sh`, then add `~/.local/bin` to your `PATH` as it suggests and open a new terminal. Or run `scripts/bardoro` from this folder. |
| `Glossary not found` | Check the name with `bardoro glossaries list`, or pass the full path. |

## Tests

```bash
tests/smoke_test.sh        # runs everything against a fake server; should end with ALL OK
```

GitHub Actions (`.github/workflows/tests.yml`) runs the same test on every pull request and on `main`, with Python 3.9 and
3.14.

Every script exits with status 0 on success and non-zero on any error, with the reason on stderr.

## Using it with Claude

`SKILL.md` (in the repo root) is a Claude skill that runs this whole workflow for you: it asks about the book and your
server, finds the unusual words, researches pronunciations using what you tell it about the book, checks them with
you, then runs the conversion.

**Claude Code plugin (recommended).** This repository is also a plugin marketplace. In Claude Code:

```
/plugin marketplace add rmayobre/bardoro
/plugin install bardoro@bardoro
```

or, from a shell, `claude plugin marketplace add rmayobre/bardoro && claude plugin install bardoro@bardoro`. The skill
then appears as `/bardoro:bardoro`, and Claude also picks it up when you ask for an audiobook. Update it with
`/plugin marketplace update bardoro`. Keep your own glossaries in `./glossaries` or your user glossary folder (`--user`), not in the plugin folder. The plugin still needs Python, the packages and ffmpeg on your machine; ask
Claude to run `check_setup.py`, or run `./install.sh` in a clone.

**Plain skill folder.** Copy or symlink this directory to `~/.claude/skills/bardoro`, or zip it and upload it in
Claude.

## Notes

Books are copyrighted: keep your epubs and the generated audio for personal use and out of version control (the
included `.gitignore` already excludes them).
