"""
Find glossaries, voice profiles and epubs. The current directory is always searched first, so a local file wins.

  glossaries   ./glossaries/NAME.csv, then your user glossary folder <user>/glossaries/NAME.csv (or any path).
               <user> is $BARDORO_HOME, else $XDG_DATA_HOME/bardoro or ~/.local/share/bardoro (%APPDATA%\\bardoro on
               Windows). It lives outside the skill, so plugin updates never touch it, and every project shares it.
               No glossaries ship with the skill: download or build your own and put them in either folder.
               Shared glossary repositories are followed in <user>/sources (see glossary_sources.py).
  voices       ./voices/NAME.json,    then <skill>/voices/NAME.json      (or any path to a .json file)
  epubs        the path as given, then ./NAME, ./NAME.epub, ./books/NAME, ./books/NAME.epub

Command line (used by make-audiobook.sh):
  python resources.py glossary NAME      print the path of a glossary, exit 1 if not found
  python resources.py epub NAME          print the path of an epub, exit 1 if not found
  python resources.py epubs              list the .epub files in ./ and ./books
  python resources.py where              show the folders searched
  python resources.py user               print the user glossary folder (it may not exist yet)
  python resources.py tests              print the folder pronunciation test clips are written to (OS temp)
"""
import getpass
import os
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
# Scratch audio from the pronunciation test scripts goes in the OS temp folder, so the OS cleans it up eventually.
# The folder name carries the user name so users of a shared machine do not collide or follow each other's symlinks.
def _user():
    try:
        return "".join(c for c in getpass.getuser() if c.isalnum() or c in "-_") or "user"
    except Exception:
        return "user"


TEST_ROOT = Path(tempfile.gettempdir()) / f"bardoro-{_user()}"
TEST_DIR = TEST_ROOT / "pronunciation_tests"


def make_dir(path):
    """mkdir -p `path`. Inside TEST_ROOT the root is created private (0700) and must be a real folder we own."""
    path = Path(path)
    try:
        inside = TEST_ROOT == path or TEST_ROOT in path.parents
    except Exception:
        inside = False
    if inside:
        if TEST_ROOT.is_symlink():
            sys.exit(f"Refusing to use {TEST_ROOT}: it is a symbolic link. Remove it or pass --out-dir.")
        TEST_ROOT.mkdir(mode=0o700, exist_ok=True)
        if hasattr(os, "getuid") and TEST_ROOT.stat().st_uid != os.getuid():
            sys.exit(f"Refusing to use {TEST_ROOT}: it belongs to another user. Pass --out-dir somewhere of your own.")
    path.mkdir(parents=True, exist_ok=True)


def user_dir():
    """The per-user Bardoro folder, outside the skill so plugin updates never replace it."""
    env = os.environ.get("BARDORO_HOME")
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "bardoro"


def user_glossaries():
    return user_dir() / "glossaries"


def sources_dir():
    """Downloaded copies of the followed glossary repositories (see glossary_sources.py)."""
    return user_dir() / "sources"


def search_dirs(kind):
    """Glossaries: [./glossaries, <user>/glossaries]. Voices: [./voices, <skill>/voices]. Duplicates removed."""
    out, seen = [], set()
    for base in (Path.cwd(), user_dir() if kind == "glossaries" else SKILL_DIR):
        d = (base / kind).resolve()
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _find(kind, name, suffix):
    p = Path(name)
    if p.is_file():
        return p
    for d in search_dirs(kind):
        for cand in (d / name, d / f"{name}{suffix}"):
            if cand.is_file():
                return cand
    return None


def find_glossary(name):
    return _find("glossaries", name, ".csv")


def find_voice(name):
    return _find("voices", name, ".json")


def find_epub(name):
    for base in (Path("."), Path("books")):
        for cand in (base / name, base / f"{name}.epub"):
            if cand.is_file():
                return cand
    return None


def list_epubs():
    return sorted(p for d in (Path("."), Path("books")) for p in d.glob("*.epub"))


def list_files(kind, pattern):
    """[(path, 'local', 'user' or 'skill')] for every match in search order; an earlier file hides a later one."""
    seen, out = set(), []
    for d in search_dirs(kind):
        origin = ("local" if d.parent == Path.cwd().resolve()
                  else "user" if d.parent == user_dir().resolve() else "skill")
        for f in sorted(d.glob(pattern)):
            if f.name not in seen:
                seen.add(f.name)
                out.append((f, origin))
    return out


def main():
    cmd, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd in ("glossary", "epub") and rest:
        found = (find_glossary if cmd == "glossary" else find_epub)(rest[0])
        if not found:
            sys.exit(1)
        print(found)
    elif cmd == "epubs":
        for p in list_epubs():
            print(p)
    elif cmd == "user":
        print(user_glossaries())
    elif cmd == "tests":
        print(TEST_DIR)
    elif cmd == "where":
        for kind in ("glossaries", "voices"):
            print(f"{kind}: " + ", ".join(str(d) for d in search_dirs(kind)))
        print(f"followed glossary repositories: {sources_dir()}")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
