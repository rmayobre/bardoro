#!/usr/bin/env python3
"""
bardoro: one command for every Bardoro tool, so you do not have to remember script names.

  bardoro make EPUB SLUG [options]   two-phase wrapper (make-audiobook.sh): find words, then convert
  bardoro words EPUB                 list words a dictionary does not know (find_unknown_words.py)
  bardoro convert EPUB               convert an epub directly (epub_to_kokoro.py)
  bardoro say [WORD ...]             hear a word as written vs. respelled (test_pronunciation.py)
  bardoro test-glossary [FILE ...]   render a glossary into one reviewable audio file (test_glossary.py)
  bardoro review [TEST_DIR ...]      pick the better clip of each pair, update the glossary (review_pronunciations.py)
  bardoro merge SOURCE GLOSSARY      merge a book's pronunciations into a series glossary (update_glossary.py)
  bardoro glossaries {add,list,update,remove,check}
                                     follow shared glossary repositories (glossary_sources.py)
  bardoro voices {list,show,new}     manage voice profiles (voice_profiles.py)
  bardoro play FILE                  play an audio file (play_audio.py)
  bardoro check [--url URL]          verify Python, packages, ffmpeg and optionally the server (check_setup.py)
  bardoro epubs                      list the epubs in . and ./books
  bardoro where                      show the folders searched for glossaries and voices
  bardoro user-dir                   print your user glossary folder (outside the skill; survives plugin updates)

Everything after the command goes to the underlying script unchanged, so `bardoro COMMAND --help` shows its own
flags. Run `bardoro help` for this list, `bardoro --version` for the version.

Install the `bardoro` command on your PATH with ./install.sh (macOS, Linux, WSL). Without installing, run
scripts/bardoro (or `python scripts/bardoro.py` on Windows) from the repository.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit(f"Bardoro needs Python 3.9 or newer; this is {sys.version.split()[0]}.")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = "0.2.0"  # keep in step with pyproject.toml and .claude-plugin/plugin.json (the smoke test checks)

# command -> (script, one-line summary, extra args put before the user's)
COMMANDS = {
    "make": ("make-audiobook.sh", "two-phase wrapper: find words, then convert to <slug>.m4b", []),
    "words": ("find_unknown_words.py", "list words a dictionary does not know (names, places)", []),
    "convert": ("epub_to_kokoro.py", "convert an epub to a chaptered .m4b directly", []),
    "say": ("test_pronunciation.py", "hear a word as written vs. respelled", []),
    "test-glossary": ("test_glossary.py", "render a glossary into one reviewable audio file", []),
    "review": ("review_pronunciations.py", "pick the better clip of each pair and update the glossary", []),
    "merge": ("update_glossary.py", "merge a book's words.csv into a series glossary", []),
    "glossaries": ("glossary_sources.py", "follow shared glossary repositories, or check one", []),
    "voices": ("voice_profiles.py", "list, show or create voice profiles", []),
    "play": ("play_audio.py", "play an audio file", []),
    "check": ("check_setup.py", "verify Python, packages, ffmpeg (and the server with --url)", []),
    "epubs": ("resources.py", "list the epubs in . and ./books", ["epubs"]),
    "where": ("resources.py", "show the folders searched for glossaries and voices", ["where"]),
    "user-dir": ("resources.py", "print your user glossary folder (survives plugin updates)", ["user"]),
}
# other names people are likely to type
ALIASES = {
    "audiobook": "make", "find-words": "words", "test": "say", "pronounce": "say",
    "update-glossary": "merge", "voice": "voices", "glossary": "glossaries", "setup": "check", "doctor": "check",
}


def usage(out=sys.stdout):
    width = max(map(len, COMMANDS))
    print("usage: bardoro COMMAND [args...]    (bardoro COMMAND --help for that command's flags)\n", file=out)
    print("commands:", file=out)
    for name, (_, summary, _) in COMMANDS.items():
        print(f"  {name:<{width}}  {summary}", file=out)
    print("\nexample:\n  bardoro make \"Some Book.epub\" some-book --glossary magic-the-gathering   # run twice", file=out)
    print(f"\nScripts live in {HERE}. Docs: {ROOT / 'README.md'}", file=out)


def run(script, args):
    path = HERE / script
    if script.endswith(".sh"):
        bash = shutil.which("bash")
        if not bash:
            sys.exit("`bardoro make` needs bash (macOS, Linux, WSL or Git Bash). On plain Windows run the two steps "
                     "yourself: `bardoro words EPUB --out SLUG_work/words.csv`, then `bardoro convert EPUB ...`.")
        cmd = [bash, str(path)]
    else:
        cmd = [sys.executable, str(path)]
    env = dict(os.environ)
    env.setdefault("PYTHON", sys.executable)  # make-audiobook.sh then uses the same interpreter as this command
    try:
        return subprocess.call(cmd + list(args), env=env)
    except KeyboardInterrupt:
        return 130


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("help", "-h", "--help"):
        if len(argv) > 1:  # `bardoro help make` == `bardoro make --help`
            return main([argv[1], "--help"])
        usage()
        return 0
    if argv[0] in ("--version", "-V", "version"):
        print(f"bardoro {VERSION}")
        return 0
    name = ALIASES.get(argv[0], argv[0])
    if name not in COMMANDS:
        print(f"bardoro: unknown command '{argv[0]}'\n", file=sys.stderr)
        usage(sys.stderr)
        return 2
    script, _, pre = COMMANDS[name]
    return run(script, pre + argv[1:])


if __name__ == "__main__":
    sys.exit(main())
