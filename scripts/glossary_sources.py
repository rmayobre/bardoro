#!/usr/bin/env python3
"""
Follow shared glossary repositories: git repositories that hold pronunciation glossaries (`bardoro glossaries`).

Usage:
  python glossary_sources.py add https://github.com/rmayobre/book-glossaries
  python glossary_sources.py add git@example.com:me/private-names.git --name mine
  python glossary_sources.py list                    # every glossary you have and where it comes from
  python glossary_sources.py update [NAME ...]       # get the latest version of all followed repositories, or some
  python glossary_sources.py remove NAME             # stop following one and delete the downloaded copy
  python glossary_sources.py check [DIR]             # test a glossary repository (default: .) against the format

After `add`, use a glossary by name (`--glossary warcraft`), or as REPOSITORY/NAME (`--glossary book-glossaries/warcraft`)
when two repositories have the same one. Nothing is applied unless you name it.

The format is described at https://github.com/rmayobre/book-glossaries/blob/main/FORMAT.md: glossaries/<series>.csv
files plus a glossaries.json that lists them. Only those CSV and JSON files are read; nothing in a repository is run.

Your own changes stay separate. Downloaded copies live in <user>/sources/ and are never edited. Your own glossary of the
same name (./glossaries, else your user glossary folder) is applied on top of the shared one, so it only needs the words
you changed. There, a blank pronunciation cancels the shared respelling.

A book keeps the version it started with. The first time a book uses a shared glossary, Bardoro checks for updates and
copies it to <slug>_work/shared-glossaries/; later runs use that copy (make-audiobook.sh --update-glossaries renews it).

Needs `git` on PATH for add and update. Private repositories use the git login already on your computer.
"""
import argparse
import csv
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import resources
from epub_to_kokoro import load_pronunciations

FORMAT = 1
MANIFEST = "glossaries.json"
PINS = "shared-glossaries"   # folder in <slug>_work/ with the versions a book uses
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
SOURCE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class SourceError(Exception):
    """A problem to report to the user in one line."""


def clean(text):
    """Text from a repository, safe to print: no terminal control characters."""
    return "".join(c if c.isprintable() else " " for c in str(text))


# ---- reading repositories ----

def parse_manifest(text):
    try:
        data = json.loads(text)
    except ValueError as e:
        raise SourceError(f"{MANIFEST} is not valid JSON ({e})")
    if not isinstance(data, dict) or not isinstance(data.get("glossaries"), dict):
        raise SourceError(f"{MANIFEST} must be an object with a \"glossaries\" object in it")
    fmt = data.get("format")
    if type(fmt) is not int or fmt < 1:
        raise SourceError(f"{MANIFEST} must have \"format\": {FORMAT}")
    if fmt > FORMAT:
        raise SourceError(f"it uses glossary format {fmt}, and this version of Bardoro reads up to {FORMAT}. Update Bardoro")
    return data


def read_manifest(folder):
    path = Path(folder) / MANIFEST
    if path.is_symlink() or not path.is_file():
        raise SourceError(f"there is no {MANIFEST}, so it is not a glossary repository")
    try:
        return parse_manifest(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        raise SourceError(f"{MANIFEST} is not UTF-8")


def read_table(path):
    """{word: pronunciation} of a shared glossary, blank rows included."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        header = [h.strip().lower() for h in rows[0]] if rows else []
        w, p = header.index("word"), header.index("pronunciation")
    except (ValueError, csv.Error):  # ValueError covers bad UTF-8 and a missing column
        raise SourceError(f"{Path(path).name} is not a UTF-8 CSV with word and pronunciation columns")
    table = {}
    for row in rows[1:]:
        word = row[w].strip() if len(row) > w else ""
        if word:
            table[word] = row[p].strip() if len(row) > p else ""
    return table


def write_table(path, table):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["word", "pronunciation"])
        wr.writerows(sorted(table.items(), key=lambda kv: kv[0].lower()))


def shared_files(folder):
    """{name: path} of the glossaries a repository lists and has. Links are ignored: they could point anywhere."""
    base = Path(folder) / "glossaries"
    if base.is_symlink():
        return {}
    found = {}
    for name in read_manifest(folder)["glossaries"]:
        path = base / f"{name}.csv"
        if NAME_RE.fullmatch(name) and path.is_file() and not path.is_symlink():
            found[name] = path
    return found


def followed():
    """{source name: folder} of the followed repositories."""
    base = resources.sources_dir()
    if not base.is_dir():
        return {}
    return {d.name: d for d in sorted(base.iterdir()) if SOURCE_RE.fullmatch(d.name) and d.is_dir()}


def all_shared():
    """[(source, glossary name, path)]; a repository that cannot be read is reported and skipped."""
    out = []
    for source, folder in followed().items():
        try:
            out += [(source, name, path) for name, path in sorted(shared_files(folder).items())]
        except SourceError as e:
            print(f"Skipping shared glossaries from {source}: {e}", file=sys.stderr)
    return out


# ---- finding a glossary by name, with your own copy on top ----

class Glossary:
    """A glossary as it applies: `own` is your file (or None), `base` the shared file under it (or None)."""

    def __init__(self, name, own=None, base=None, source=None):
        self.name, self.own, self.base, self.source = name, own, base, source

    def target(self):
        """The file that changes are written to; never the downloaded copy. It may not exist yet."""
        return self.own or resources.user_glossaries() / f"{self.name}.csv"

    def table(self):
        """{word: pronunciation} with your own rows, blank ones included, replacing the shared ones."""
        return layered(self.base, self.own)


def layered(base, own):
    table = read_table(base) if base else {}
    if own:
        table.update(load_pronunciations(own, keep_blank=True))
    return table


def find(request):
    """The Glossary for a path, a bare name or SOURCE/NAME; None if there is none."""
    path = Path(request)
    if path.is_file():
        for source, name, shared in all_shared() if in_sources(path) else []:
            if shared.resolve() == path.resolve():
                return Glossary(name, resources.find_glossary(name), shared, source)
        return Glossary(path.stem, own=path)
    own = resources.find_glossary(request)
    source, _, name = strip_csv(request).rpartition("/")
    if own and source:
        return Glossary(own.stem, own=own)
    hits = [(s, p) for s, n, p in all_shared() if n == name and source in ("", s)]
    if len(hits) > 1:
        raise SourceError(f"{name} is in more than one followed repository. Use one of: "
                          + ", ".join(f"{s}/{name}" for s, _ in hits))
    if hits:
        return Glossary(name, resources.find_glossary(name), hits[0][1], hits[0][0])
    return Glossary(own.stem, own=own) if own else None


def strip_csv(name):
    return name[:-4] if name.lower().endswith(".csv") else name


def in_sources(path):
    return resources.sources_dir().resolve() in Path(path).resolve().parents


def not_found(request):
    looked = [str(d) for d in resources.search_dirs("glossaries")] + [f"followed repository {s}" for s in followed()]
    return f"Glossary not found: {request} (looked in: {', '.join(looked)})"


# ---- the version a book uses ----

def for_book(requests, work, renew=False):
    """[file to apply] for each requested glossary. Shared ones are updated and copied into `work` on first use."""
    pins = Path(work) / PINS
    record_path = pins / "versions.json"
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {}
    before, checked, out = json.dumps(record), {}, []
    for request in requests:
        if Path(request).is_file() and not in_sources(request):
            out.append(Path(request))
            continue
        key = strip_csv(request)
        if renew or key not in record:
            g = find(request)
            if g is None:
                raise SourceError(not_found(request))
            if g.base:
                if g.source not in checked:
                    checked[g.source] = refresh_for_book(g.source)
                g = find(request)   # the update may have dropped it
                if g is None or not g.base:
                    raise SourceError(f"{request} is no longer in the followed repository")
                write_table(pins / g.source / f"{g.name}.csv", read_table(g.base))
                record[key] = {"source": g.source, "name": g.name, **checked[g.source]}
            else:
                record[key] = None   # only your own file: a repository followed later must not change this book
        pin = record[key]
        if pin is None:
            own = resources.find_glossary(request)
            if not own:
                raise SourceError(not_found(request))
            out.append(own)
            continue
        base = pins / pin["source"] / f"{pin['name']}.csv"
        if not base.is_file():
            raise SourceError(f"{base} is missing. Run again with --update-glossaries to download it")
        own = resources.find_glossary(pin["name"])
        if own:   # merged into one file, because a blank row of yours has to cancel the shared respelling
            merged = base.with_name(f"{pin['name']}.merged.csv")
            write_table(merged, layered(base, own))
            base = merged
        out.append(base)
    if json.dumps(record) != before:
        pins.mkdir(parents=True, exist_ok=True)
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return out


def refresh_for_book(source):
    """Update a followed repository, or warn and carry on with the copy we have. Returns its url and commit."""
    folder = followed()[source]
    try:
        old, new = update(folder, prompt=False)
        if old != new:
            print(f"Updated shared glossaries from {source}", file=sys.stderr)
    except SourceError as e:
        print(f"WARNING: could not update shared glossaries from {source}, using the copy from "
              f"{committed(folder)}: {e}", file=sys.stderr)
    return {"url": origin(folder), "commit": head(folder)}


# ---- git ----

def git(*args, prompt=True, timeout=60):
    """Run git and return its output. Repositories can only be fetched over https or ssh, redirects included."""
    exe = shutil.which("git")
    if not exe:
        raise SourceError("git is not installed, and shared glossaries need it")
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env.setdefault("GIT_ALLOW_PROTOCOL", "https:ssh")
    if not prompt:
        env["GIT_TERMINAL_PROMPT"] = "0"
    # files rather than pipes: after a timeout, a leftover helper process holding a pipe would block us
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            code = subprocess.run([exe, *args], stdout=out, stderr=err, stdin=subprocess.DEVNULL, env=env,
                                  timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            raise SourceError(f"git took longer than {timeout} seconds")
        out.seek(0)
        err.seek(0)
        if code:
            lines = [ln for ln in err.read().decode("utf-8", "replace").splitlines() if ln.strip()]
            wanted = [ln for ln in lines if ln.startswith(("fatal:", "error:"))] or lines or ["git failed"]
            raise SourceError(clean(wanted[0]))
        return out.read().decode("utf-8", "replace").strip()


def head(folder):
    return git("-C", str(folder), "rev-parse", "HEAD")


def origin(folder):
    return git("-C", str(folder), "config", "--get", "remote.origin.url")


def committed(folder):
    return git("-C", str(folder), "log", "-1", "--format=%cd", "--date=short")


def check_repo_url(url):
    """Refuse anything but https and ssh, and addresses with a password or token in them."""
    if re.match(r"https://", url):
        if "@" in url[len("https://"):].split("/", 1)[0]:
            raise SourceError("leave the user name and password out of the address; git uses the login on your computer")
    elif not re.match(r"ssh://[^-]", url) and not re.match(r"[A-Za-z0-9._]+@[A-Za-z0-9][A-Za-z0-9.-]*:[^:]", url):
        raise SourceError("the address must start with https:// or ssh://, or look like git@host:path")
    return url


def update(folder, prompt=True):
    """Move a followed repository to its latest version; returns (old commit, new commit)."""
    if git("-C", str(folder), "status", "--porcelain"):
        raise SourceError(f"files in {folder} were edited. Move your changes to your own glossary folder, "
                          "then remove and add the repository again")
    old = head(folder)
    git("-C", str(folder), "fetch", "--quiet", "--depth", "1", "--no-tags", "origin", "HEAD", prompt=prompt)
    try:
        text = git("-C", str(folder), "show", f"FETCH_HEAD:{MANIFEST}")
    except SourceError:
        raise SourceError(f"its latest version has no {MANIFEST}")
    parse_manifest(text)   # keep the version we have if Bardoro cannot read the new one
    git("-C", str(folder), "reset", "--quiet", "--hard", "FETCH_HEAD")
    return old, head(folder)


def delete_tree(folder):
    for root, _, files in os.walk(folder):   # git marks its files read-only, which stops deletion on Windows
        for f in files:
            p = Path(root) / f
            if not p.is_symlink():
                p.chmod(p.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(folder)


# ---- commands ----

def cmd_add(args):
    url = check_repo_url(args.url.strip())
    name = args.name or re.sub(r"\.git$", "", url.rstrip("/")).replace(":", "/").rsplit("/", 1)[-1]
    if not SOURCE_RE.fullmatch(name):
        raise SourceError(f"{clean(name)!r} can't be used as a name. Choose one with --name (letters, digits, . _ -)")
    base = resources.sources_dir()
    dest = base / name
    if dest.exists():
        raise SourceError(f"you already follow a repository called {name} ({origin(dest)}). "
                          "Use --name to give this one another name")
    base.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".adding-", dir=base))
    try:
        # symlinks are written as plain text files, so a repository cannot point at files outside itself
        git("clone", "--quiet", "--depth", "1", "--no-tags", "-c", "core.symlinks=false", "-c", "core.autocrlf=false",
            "--", url, str(tmp / "repo"), timeout=300)
        files = shared_files(tmp / "repo")
        (tmp / "repo").rename(dest)
    finally:
        delete_tree(tmp)
    print(f"Following {name}. Glossaries: {', '.join(sorted(files)) or 'none yet'}")
    for g in sorted(files):
        if resources.find_glossary(g):
            print(f"  You have your own {g}: it is applied on top of the shared one ({resources.find_glossary(g)}).")
    if files:
        print(f"Use one with: --glossary {sorted(files)[0]}")


def cmd_list(args):
    own = resources.list_files("glossaries", "*.csv")
    if own:
        print("Your own glossaries:")
        for path, _ in own:
            print(f"  {path.stem}  ({len(load_pronunciations(path, keep_blank=True))} words)  {path}")
    for source, folder in followed().items():
        print(f"{source}  ({clean(origin(folder))}, version of {committed(folder)}):")
        try:
            titles = read_manifest(folder)["glossaries"]
            for name, path in sorted(shared_files(folder).items()):
                info = titles[name] if isinstance(titles[name], dict) else {}
                print(f"  {name}  ({len(read_table(path))} words)  {clean(info.get('title', ''))}")
        except SourceError as e:
            print(f"  can't be read: {e}")
    if not own and not followed():
        print("No glossaries yet. Follow a shared set with: bardoro glossaries add URL")


def cmd_update(args):
    have = followed()
    for name in args.names:
        if name not in have:
            raise SourceError(f"you don't follow a repository called {name}")
    if not have:
        print("You don't follow any glossary repositories yet.")
    failed = False
    for name in args.names or have:
        try:
            old, new = update(have[name])
            print(f"{name}: " + ("already up to date" if old == new else f"updated to the version of {committed(have[name])}"))
        except SourceError as e:
            failed = True
            print(f"{name}: not updated: {e}", file=sys.stderr)
    return 1 if failed else 0


def cmd_remove(args):
    folder = followed().get(args.name)
    if not folder:
        raise SourceError(f"you don't follow a repository called {args.name}")
    if not args.force and shutil.which("git") and git("-C", str(folder), "status", "--porcelain"):
        raise SourceError(f"files in {folder} were edited. Copy what you want to keep, then use --force")
    delete_tree(folder)
    print(f"Stopped following {args.name}. Your own glossaries and books already started are unchanged.")


def problems(folder):
    """Everything in a repository that does not follow the format, one line each."""
    try:
        listed = read_manifest(folder)["glossaries"]
    except SourceError as e:
        return [str(e)]
    base = Path(folder) / "glossaries"
    if base.is_symlink() or not base.is_dir():
        return ["there is no glossaries/ folder"]
    out = [f"glossaries/{p.name}/: subfolders are not read" for p in sorted(base.iterdir()) if p.is_dir()]
    files = {p.stem: p for p in sorted(base.glob("*.csv"))}
    out += [f"{MANIFEST} lists {clean(n)}, but there is no glossaries/{clean(n)}.csv" for n in listed if n not in files]
    for name, info in listed.items():
        for field in ("title", "language"):
            if not isinstance(info, dict) or not isinstance(info.get(field), str) or not info[field].strip():
                out.append(f"{MANIFEST}: {clean(name)} has no {field}")
    for name, path in files.items():
        label = f"glossaries/{clean(path.name)}"
        if name not in listed:
            out.append(f"{label} is not listed in {MANIFEST}")
        if not NAME_RE.fullmatch(name):
            out.append(f"{label}: use only lowercase letters, digits and hyphens in the file name")
        out += [f"{label}{p}" for p in ([": is a link"] if path.is_symlink() else file_problems(path))]
    return out


def file_problems(path):
    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [": is not UTF-8"]
    out = []
    if "\r" in text:
        out.append(": use \\n line endings")
    if not text.endswith("\n"):
        out.append(": the last line needs a line ending")
    reader = csv.reader(text.splitlines())
    if next(reader, None) != ["word", "pronunciation"]:
        return out + [": the first line must be exactly word,pronunciation"]
    seen, last = set(), ""
    for row in reader:
        where = f" line {reader.line_num}: "
        if len(row) != 2 or not row[0].strip():
            out.append(where + "needs a word, a comma and a pronunciation (which can be blank)")
            continue
        word = row[0]
        if any(cell != cell.strip() for cell in row):
            out.append(where + f"extra spaces around {clean(word.strip())}")
        if word in seen:
            out.append(where + f"{clean(word)} is listed twice")
        elif word.lower() < last:
            out.append(where + f"{clean(word)} is out of alphabetical order")
        seen.add(word)
        last = max(last, word.lower())
    return out


def cmd_check(args):
    found = problems(args.dir)
    for line in found:
        print(line)
    if found:
        print(f"{len(found)} problem(s) found.")
        return 1
    print("OK: this repository follows the glossary format.")


def cmd_for_book(args):
    for path in for_book(args.names, args.work, args.renew):
        print(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True, metavar="{add,list,update,remove,check}")
    p = sub.add_parser("add", help="follow a glossary repository")
    p.add_argument("url", help="https:// or ssh address of the git repository")
    p.add_argument("--name", help="what to call it here (default: the repository's name)")
    p.set_defaults(func=cmd_add)
    p = sub.add_parser("list", help="show every glossary you have and where it comes from")
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("update", help="get the latest version of the followed repositories")
    p.add_argument("names", nargs="*", metavar="NAME", help="only these (default: all)")
    p.set_defaults(func=cmd_update)
    p = sub.add_parser("remove", help="stop following a repository and delete the downloaded copy")
    p.add_argument("name", metavar="NAME")
    p.add_argument("--force", action="store_true", help="also when files in the downloaded copy were edited")
    p.set_defaults(func=cmd_remove)
    p = sub.add_parser("check", help="test a glossary repository against the format")
    p.add_argument("dir", nargs="?", default=".", metavar="DIR")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("for-book")   # used by make-audiobook.sh: prints the file to apply for each glossary
    p.add_argument("--work", required=True)
    p.add_argument("--renew", action="store_true")
    p.add_argument("names", nargs="+")
    p.set_defaults(func=cmd_for_book)
    args = ap.parse_args()
    try:
        return args.func(args)
    except SourceError as e:
        sys.exit(f"bardoro glossaries: {e}" if args.command != "for-book" else str(e))


if __name__ == "__main__":
    sys.exit(main())
