#!/usr/bin/env python3
"""
Merge a finished book's pronunciations into a shared series glossary so the next book in the same
universe starts with them already filled in.

Usage:
  python update_glossary.py ../brothers-war_work/words.csv ../glossaries/magic-the-gathering.csv
  python update_glossary.py words.csv glossary.csv --dry-run      # show what would change
  python update_glossary.py words.csv glossary.csv --overwrite     # let the book's entries replace existing ones
  python update_glossary.py words.csv magic-the-gathering --user  # save to your user glossary folder

A bare name (no folder, no .csv) is looked up in ./glossaries, then your user glossary folder; a new name is
created in ./glossaries. With --user the result always goes to your user glossary folder (see `resources.py user`),
which every project shares; if only ./glossaries has that name, it is the starting point and is left unchanged.

Filled-in pronunciations are always copied. A blank row is copied only from another glossary, that is a CSV without
a `count` column, where blank means "reviewed, keep Kokoro's own pronunciation". In a book's words.csv (which has a
`count` column) and in other formats, blank may just mean nobody has looked at the word yet, so it is skipped.

Existing glossary entries, blank ones included, are kept unless --overwrite is given; conflicts are always reported.
The glossary is written as a `word,pronunciation` CSV sorted by word.
"""
import argparse
import csv
import sys
from pathlib import Path

from epub_to_kokoro import load_pronunciations
import resources


def is_glossary_csv(path):
    """True for a `word,pronunciation` CSV. A `count` column marks a book's words.csv, whose blanks may be unreviewed."""
    if Path(path).suffix.lower() != ".csv":
        return False
    with open(path, newline="", encoding="utf-8-sig") as f:
        header = [h.strip().lower() for h in next(csv.reader(f), [])]
    return "word" in header and "count" not in header


def describe(spoken):
    return repr(spoken) if spoken else "Kokoro's own pronunciation"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="book pronunciation file (.csv/.json/.py/.txt)")
    ap.add_argument("glossary", help="glossary CSV, or a bare name found in ./glossaries or your user glossary folder, "
                                     "to create or update")
    ap.add_argument("--user", action="store_true",
                    help=f"write to your user glossary folder ({resources.user_glossaries()}), which survives plugin updates")
    ap.add_argument("--overwrite", action="store_true", help="replace existing glossary entries that differ")
    ap.add_argument("--dry-run", action="store_true", help="print the changes without writing")
    args = ap.parse_args()

    gloss_path = Path(args.glossary)
    if not gloss_path.exists():
        found = resources.find_glossary(args.glossary)
        if found:                      # a bare name such as "warcraft" finds ./glossaries or the user folder
            gloss_path = found
        elif gloss_path.parent == Path(".") and gloss_path.suffix == "":
            gloss_path = Path("glossaries") / f"{args.glossary}.csv"   # a new glossary by name goes in ./glossaries
    read_path = gloss_path
    if args.user:  # start from the glossary found above (if any), but write the result to the user folder
        gloss_path = resources.user_glossaries() / f"{Path(args.glossary).stem}.csv"
        if gloss_path.exists():
            read_path = gloss_path
    source = load_pronunciations(args.source, keep_blank=True)
    if not is_glossary_csv(args.source):
        skipped = sum(not spoken for spoken in source.values())
        source = {word: spoken for word, spoken in source.items() if spoken}
        if skipped:
            print(f"{skipped} blank rows skipped: only a reviewed glossary's blanks count as decisions")
    # keep blank rows: they record "reviewed, Kokoro's own pronunciation is fine" and must survive a rewrite
    glossary = load_pronunciations(read_path, keep_blank=True) if read_path.exists() else {}

    added, changed, conflicts = [], [], []
    for word, spoken in source.items():
        if word not in glossary:
            glossary[word] = spoken
            added.append(word)
        elif glossary[word] != spoken:  # includes a blank glossary entry: that decision is kept unless --overwrite
            if args.overwrite:
                changed.append(f"{word}: {describe(glossary[word])} -> {describe(spoken)}")
                glossary[word] = spoken
            else:
                conflicts.append(f"{word}: keeping {describe(glossary[word])}, source has {describe(spoken)}")

    print(f"{len(added)} added, {len(changed)} replaced, {len(conflicts)} conflicts kept as-is, "
          f"{len(glossary)} total in glossary")
    for line in changed:
        print("  replaced ", line)
    for line in conflicts:
        print("  conflict ", line, "(use --overwrite to replace)")

    if args.dry_run:
        print("Dry run: nothing written.")
        return
    gloss_path.parent.mkdir(parents=True, exist_ok=True)
    with open(gloss_path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f, lineterminator="\n")
        wr.writerow(["word", "pronunciation"])
        wr.writerows(sorted(glossary.items(), key=lambda kv: kv[0].lower()))
    print(f"Wrote {gloss_path}")


if __name__ == "__main__":
    sys.exit(main())
