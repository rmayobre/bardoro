#!/usr/bin/env python3
"""
Merge a finished book's pronunciations into a shared series glossary so the next book in the same
universe starts with them already filled in.

Usage:
  python update_glossary.py ../brothers-war_work/words.csv ../glossaries/magic-the-gathering.csv
  python update_glossary.py words.csv glossary.csv --dry-run      # show what would change
  python update_glossary.py words.csv glossary.csv --overwrite     # let the book's entries replace existing ones
  python update_glossary.py words.csv magic-the-gathering --user  # save to your user glossary folder

A bare name (no folder, no .csv) is looked up in ./glossaries, your user glossary folder, then the skill's
glossaries/; a new name is created in ./glossaries. With --user the result always goes to your user glossary folder
(see `resources.py user`), starting from the existing glossary of that name wherever it was found, so a glossary that
ships with the skill can be extended without editing the skill (a plugin update would replace those edits).

Only entries with a filled-in pronunciation are copied. Existing glossary entries are kept unless --overwrite
is given; conflicts are always reported. Blank rows already in the glossary (words reviewed where Kokoro's own
pronunciation was chosen) are preserved, and win over a book's respelling unless --overwrite. The glossary is
written as a `word,pronunciation` CSV sorted by word.
"""
import argparse
import csv
import sys
from pathlib import Path

from epub_to_kokoro import load_pronunciations
import resources


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="book pronunciation file (.csv/.json/.py/.txt)")
    ap.add_argument("glossary", help="glossary CSV, or a bare name found in ./glossaries, your user glossaries or the "
                                     "skill's glossaries/, to create or update")
    ap.add_argument("--user", action="store_true",
                    help=f"write to your user glossary folder ({resources.user_glossaries()}), which survives plugin updates")
    ap.add_argument("--overwrite", action="store_true", help="replace existing glossary entries that differ")
    ap.add_argument("--dry-run", action="store_true", help="print the changes without writing")
    args = ap.parse_args()

    gloss_path = Path(args.glossary)
    if not gloss_path.exists():
        found = resources.find_glossary(args.glossary)
        if found:                      # a bare name such as "warcraft" finds ./glossaries, the user folder or the skill's
            gloss_path = found
        elif gloss_path.parent == Path(".") and gloss_path.suffix == "":
            gloss_path = Path("glossaries") / f"{args.glossary}.csv"   # a new glossary by name goes in ./glossaries
    read_path = gloss_path
    if args.user:  # start from the glossary found above (if any), but write the result to the user folder
        gloss_path = resources.user_glossaries() / f"{Path(args.glossary).stem}.csv"
        if gloss_path.exists():
            read_path = gloss_path
    elif resources.SKILL_DIR.resolve() in gloss_path.resolve().parents:
        print(f"Note: {gloss_path} ships with the skill; a plugin update or fresh copy replaces it. "
              f"Add --user to keep your changes in {resources.user_glossaries()} instead.", file=sys.stderr)
    source = load_pronunciations(args.source)
    # keep blank rows: they record "reviewed, Kokoro's own pronunciation is fine" and must survive a rewrite
    glossary = load_pronunciations(read_path, keep_blank=True) if read_path.exists() else {}

    added, changed, conflicts = [], [], []
    for word, spoken in source.items():
        if word not in glossary:
            glossary[word] = spoken
            added.append(word)
        elif glossary[word] != spoken:  # includes a blank glossary entry: that decision is kept unless --overwrite
            if args.overwrite:
                changed.append(f"{word}: {glossary[word]!r} -> {spoken!r}")
                glossary[word] = spoken
            else:
                kept = glossary[word] or "Kokoro's own pronunciation"
                conflicts.append(f"{word}: keeping {kept!r}, book has {spoken!r}")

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
