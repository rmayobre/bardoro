#!/usr/bin/env bash
# End-to-end check of the whole toolchain against a fake Kokoro server (no real TTS, no network).
# Builds a tiny epub whose title has an apostrophe, runs both wrapper phases, and verifies that
# pronunciations were applied, chapters were produced, and the .m4b has chapter markers.
#
# usage: tests/smoke_test.sh          (needs: python deps from scripts/requirements.txt, ffmpeg, ffprobe)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$ROOT/.venv/bin/activate" ] && source "$ROOT/.venv/bin/activate"
TMP="$(mktemp -d)"; PORT=18999
trap 'kill $SERVER_PID 2>/dev/null || true; rm -rf "$TMP"' EXIT
export BARDORO_HOME="$TMP/no-user-glossaries"   # keep your real user glossaries out of the test

python - "$TMP" <<'EOF'
import sys
from ebooklib import epub
b = epub.EpubBook(); b.set_identifier("smoke"); b.set_title("Smoke"); b.set_language("en")
chapters = []
for i, body in enumerate([
    "<h1>Prologue</h1><p>Urza waited. Tocasia nodded, and the night was quiet.</p>",
    "<h1>Chapter 1</h1><p>Urza's brother Mishra arrived. " + "They spoke at length. " * 40 + "</p>",
    "<h1>Epilogue</h1><p>Mishra remembered everything.</p>"], 1):
    c = epub.EpubHtml(title=f"c{i}", file_name=f"c{i}.xhtml", lang="en"); c.content = body
    b.add_item(c); chapters.append(c)
b.spine = chapters; b.add_item(epub.EpubNcx()); b.add_item(epub.EpubNav())
epub.write_epub(f"{sys.argv[1]}/The Brothers' War - Smoke (2000).epub", b)
EOF
EPUB="$TMP/The Brothers' War - Smoke (2000).epub"

python "$ROOT/tests/fake_kokoro_server.py" $PORT "$TMP/requests.log" & SERVER_PID=$!
sleep 1
export KOKORO_URL="http://127.0.0.1:$PORT"
cd "$TMP"; mkdir -p scripts; cp -r "$ROOT/scripts/." scripts/   # run against a scratch copy of the repo layout
W="$TMP/scripts/make-audiobook.sh"

echo "== phase 1: find unknown words"
"$W" "$EPUB" smoke --glossary "$TMP/gloss.csv" 2>&1 | tail -3 || true
test -f "$TMP/smoke_work/words.csv"
grep -q "Urza" "$TMP/smoke_work/words.csv"

printf 'word,pronunciation\nMishra,Mish-ruh\n' > "$TMP/gloss.csv"
sed -i 's/^Urza,\([0-9]*\),$/Urza,\1,Er-zuh/' "$TMP/smoke_work/words.csv"

echo "== phase 2: convert"
"$W" "$EPUB" smoke --glossary "$TMP/gloss.csv" -- --tempo 0.9

M4B="$TMP/smoke.m4b"
test -s "$M4B"
CH=$(ffprobe -v error -show_chapters -of csv=p=0 "$M4B" | wc -l)
[ "$CH" -eq 3 ] || { echo "expected 3 chapters, got $CH"; exit 1; }
grep -q "Er-zuh" "$TMP/requests.log" || { echo "Urza respelling was not sent to the server"; exit 1; }
grep -q "Mish-ruh" "$TMP/requests.log" || { echo "glossary respelling was not sent to the server"; exit 1; }
grep -q "Urza" "$TMP/requests.log" && { echo "unreplaced name reached the server"; exit 1; }

echo "== resume: second run must not call the server again"
N1=$(wc -l < "$TMP/requests.log")
"$W" "$EPUB" smoke --glossary "$TMP/gloss.csv" -- --tempo 0.9 >/dev/null
N2=$(wc -l < "$TMP/requests.log")
[ "$N1" -eq "$N2" ] || { echo "resume re-synthesized chapters"; exit 1; }

echo "== --output-dir puts the .m4b and working files elsewhere"
mkdir -p "$TMP/elsewhere"
"$W" "$EPUB" other --output-dir "$TMP/elsewhere" >/dev/null 2>&1 || true
test -f "$TMP/elsewhere/other_work/words.csv" && ! test -e "$TMP/other_work" || { echo "--output-dir not honoured"; exit 1; }

echo "== epub, glossaries and voices are found in the working directory as well as the user / skill folder"
mkdir -p "$TMP/proj/books" "$TMP/proj/glossaries" "$TMP/proj/voices" "$BARDORO_HOME/glossaries" "$TMP/glossaries"
cp "$EPUB" "$TMP/proj/books/local.epub"
printf 'word,pronunciation\nMishra,Local-ruh\n' > "$TMP/proj/glossaries/loc.csv"
printf 'word,pronunciation\nMishra,User-ruh\nUrza,Er-zuh\n' > "$BARDORO_HOME/glossaries/shared.csv"
printf 'word,pronunciation\nMishra,Skill-ruh\n' > "$TMP/glossaries/skillonly.csv"   # the skill folder is no longer searched
mkdir -p "$TMP/voices"; printf '{"voice": "skill_voice"}\n' > "$TMP/voices/test.json"   # shared profile
printf '{"voice": "local_voice"}\n' > "$TMP/proj/voices/test.json"          # same name as the skill's "test": local wins
(cd "$TMP/proj" && "$W" local smoke2 --glossary loc --glossary shared >/dev/null 2>&1 || true)
test -f "$TMP/proj/smoke2_work/words.csv" || { echo "epub not found by bare name in ./books"; exit 1; }
(cd "$TMP/proj" && python "$TMP/scripts/resources.py" glossary loc | grep -q "proj/glossaries/loc.csv") || { echo "local glossary not found"; exit 1; }
(cd "$TMP/proj" && python "$TMP/scripts/resources.py" glossary shared | grep -q "$BARDORO_HOME/glossaries/shared.csv") || { echo "user glossary not found"; exit 1; }
(cd "$TMP/proj" && python "$TMP/scripts/resources.py" glossary skillonly >/dev/null) && { echo "the skill's glossaries/ must not be searched"; exit 1; } || true
(cd "$TMP/proj" && python "$TMP/scripts/voice_profiles.py" show test | grep -q local_voice) || { echo "local voice profile did not win"; exit 1; }
(cd "$TMP/proj" && python "$TMP/scripts/voice_profiles.py" list | grep -q "^test: voice local_voice") || { echo "voice list wrong"; exit 1; }
(cd "$TMP/proj" && python "$TMP/scripts/test_glossary.py" --list | grep -q "shared") || { echo "test_glossary does not see user glossaries"; exit 1; }

echo "== a book started before the rename (names.csv) is migrated, not regenerated"
mv "$TMP/smoke_work/words.csv" "$TMP/smoke_work/names.csv"
"$W" "$EPUB" smoke --glossary "$TMP/gloss.csv" -- --tempo 0.9 > "$TMP/migrate.out"
grep -q "Renamed" "$TMP/migrate.out"
test -f "$TMP/smoke_work/words.csv" && ! test -f "$TMP/smoke_work/names.csv"
grep -q "Urza,[0-9]*,Er-zuh" "$TMP/smoke_work/words.csv"

echo "== update_glossary"
python "$TMP/scripts/update_glossary.py" "$TMP/smoke_work/words.csv" "$TMP/gloss.csv" > "$TMP/glossary.out"
head -1 "$TMP/glossary.out"
grep -q "Urza,Er-zuh" "$TMP/gloss.csv"

echo "== test_glossary (list, then render)"
python "$TMP/scripts/test_glossary.py" "$TMP/gloss.csv" --list > "$TMP/tl.out"
grep -q "Mishra -> Mish-ruh" "$TMP/tl.out"
python "$TMP/scripts/test_glossary.py" "$TMP/gloss.csv" --out-dir "$TMP/gtests" >/dev/null
test -s "$TMP/gtests/gloss/gloss_review.flac"
grep -q "00:00  Mishra -> Mish-ruh" "$TMP/gtests/gloss/gloss_review.txt"
grep -q "Mish-ruh" "$TMP/requests.log"

echo "== blank second column = keep Kokoro's pronunciation"
printf 'Blankword,\nBareword\n' >> "$TMP/gloss.csv"
python "$TMP/scripts/test_glossary.py" "$TMP/gloss.csv" --out-dir "$TMP/gtests" > "$TMP/tg.out"
grep -q "2 blank entries skipped" "$TMP/tg.out"
python "$TMP/scripts/update_glossary.py" "$TMP/smoke_work/words.csv" "$TMP/gloss.csv" >/dev/null
grep -q "^Blankword,$" "$TMP/gloss.csv" || { echo "blank glossary row was lost by update_glossary"; exit 1; }

echo "== update_glossary: a glossary's blank rows are decisions, a words.csv's are not"
UPD=(python "$TMP/scripts/update_glossary.py")
printf 'word,pronunciation\nKarn,\nMishra,\nUrza,Er-zuh\n' > "$TMP/staging.csv"
printf 'word,count,pronunciation\nKarn,9,\nTeferi,4,Teh-fair-ee\n' > "$TMP/bookwords.csv"
printf 'word,pronunciation\nMishra,Mish-ruh\n' > "$TMP/main.csv"
"${UPD[@]}" "$TMP/bookwords.csv" "$TMP/main.csv" > "$TMP/skip.out"
grep -q "1 blank rows skipped" "$TMP/skip.out" || { echo "skipped blanks were not reported"; exit 1; }
! grep -q "^Karn" "$TMP/main.csv" && grep -q "^Teferi,Teh-fair-ee$" "$TMP/main.csv" || { echo "an unreviewed blank from words.csv was copied"; exit 1; }
"${UPD[@]}" "$TMP/staging.csv" "$TMP/main.csv" > "$TMP/blank.out"
grep -q "^Karn,$" "$TMP/main.csv" || { echo "a reviewed blank was not copied"; exit 1; }
grep -q "^Mishra,Mish-ruh$" "$TMP/main.csv" && grep -q "conflict.*Mishra" "$TMP/blank.out" || { echo "a blank must not replace a respelling without --overwrite"; exit 1; }
"${UPD[@]}" "$TMP/staging.csv" "$TMP/main.csv" --overwrite >/dev/null
grep -q "^Mishra,$" "$TMP/main.csv" || { echo "--overwrite should apply a reviewed blank"; exit 1; }

echo "== play_audio"
CLIP=$(ls "$TMP"/gtests/gloss/clips/*.flac | head -1)
python "$TMP/scripts/play_audio.py" --list-players >/dev/null
AUDIO_PLAYER=true python "$TMP/scripts/play_audio.py" "$CLIP"
python "$TMP/scripts/play_audio.py" "$TMP/missing.flac" 2>/dev/null && { echo "missing file should fail"; exit 1; } || true

echo "== review_pronunciations (r replays, 1 = clip 1 / native, 2 = clip 2 / respelled)"
export AUDIO_PLAYER=true
printf 'r\n1\n2\n' | python "$TMP/scripts/review_pronunciations.py" "$TMP/gtests/gloss" >/dev/null
grep -q "^Mishra,$" "$TMP/gloss.csv" || { echo "choosing clip 1 should blank Mishra"; exit 1; }
grep -q "^Urza,Er-zuh$" "$TMP/gloss.csv" || { echo "choosing clip 2 should keep Urza's respelling"; exit 1; }
grep -q "^Blankword,$" "$TMP/gloss.csv" || { echo "review dropped a blank row"; exit 1; }
! grep -q "Mish-ruh" "$TMP/gloss.csv" || { echo "Mishra respelling should be gone"; exit 1; }
G="$TMP/gtests/gloss/clips"
[ -z "$(ls "$G"/*.flac 2>/dev/null)" ] || { echo "reviewed clips were not moved out of clips/"; exit 1; }
[ "$(ls "$G"/reviewed/*.flac | wc -l)" -eq 4 ] || { echo "expected 4 clips in clips/reviewed/"; exit 1; }
printf '' | python "$TMP/scripts/review_pronunciations.py" "$TMP/gtests/gloss" > "$TMP/rv0.out"
grep -q "0 to review" "$TMP/rv0.out" || { echo "clips in reviewed/ should be ignored"; exit 1; }
printf 'q\n' | python "$TMP/scripts/review_pronunciations.py" "$TMP/gtests/gloss" --redo > "$TMP/rv.out"
grep -q "0 change(s)" "$TMP/rv.out"  # quitting a --redo keeps earlier decisions; nothing changes
echo "== a changed respelling re-renders only its own clip; the as-written clip is reused from reviewed/"
N1=$(wc -l < "$TMP/requests.log")
sed -i 's/^Urza,Er-zuh$/Urza,Er-zah/' "$TMP/gloss.csv"
python "$TMP/scripts/test_glossary.py" "$TMP/gloss.csv" --out-dir "$TMP/gtests" > "$TMP/tg2.out"
N2=$(wc -l < "$TMP/requests.log")
[ $((N2 - N1)) -eq 1 ] || { echo "expected exactly 1 new request, got $((N2 - N1))"; exit 1; }
printf '2\n' | python "$TMP/scripts/review_pronunciations.py" "$TMP/gtests/gloss" > "$TMP/rv2.out"
grep -q "^Urza,Er-zah$" "$TMP/gloss.csv" || { echo "new respelling choice was not written"; exit 1; }
[ -z "$(ls "$G"/*.flac 2>/dev/null)" ] || { echo "new clip was not moved to reviewed/"; exit 1; }
unset AUDIO_PLAYER

echo "== voice profiles"
mkdir -p "$TMP/voices"
cat > "$TMP/voices/test.json" <<'JSON'
{"description": "smoke", "voice": "test_voice", "tempo": 0.8, "fx": false}
JSON
python "$TMP/scripts/voice_profiles.py" list > "$TMP/vp.out"
grep -q "^test: voice test_voice" "$TMP/vp.out"
python "$TMP/scripts/voice_profiles.py" new made --from test --pitch 0.9 --voice made_voice >/dev/null
grep -q '"made_voice"' "$TMP/voices/made.json" && grep -q '"tempo": 0.8' "$TMP/voices/made.json"
python "$TMP/scripts/voice_profiles.py" new made >/dev/null 2>&1 && { echo "new must not overwrite without --force"; exit 1; } || true
echo '{"tempoo": 1}' > "$TMP/voices/bad.json"
python "$TMP/scripts/epub_to_kokoro.py" "$EPUB" --profile bad --list >/dev/null 2>&1 && { echo "unknown profile key should fail"; exit 1; } || true
rm "$TMP/voices/bad.json"
CONV=(python "$TMP/scripts/epub_to_kokoro.py" "$EPUB" --url "$KOKORO_URL")
"${CONV[@]}" --profile test --work "$TMP/w2" --out "$TMP/w2.m4b" > "$TMP/p1.out"
tail -1 "$TMP/requests.log" | grep -q '"voice": "test_voice"' || { echo "profile voice did not reach the server"; exit 1; }
grep -q '"tempo": 0.8' "$TMP/w2/voice_settings.json" && grep -q '"fx": false' "$TMP/w2/voice_settings.json"
"${CONV[@]}" --profile test --tempo 0.7 --work "$TMP/w2" --out "$TMP/w2.m4b" > "$TMP/p2.out"
grep -q "WARNING: voice settings differ" "$TMP/p2.out" || { echo "changed voice settings were not flagged on a rerun"; exit 1; }
"${CONV[@]}" --profile test --voice flag_voice --work "$TMP/w3" --out "$TMP/w3.m4b" > /dev/null
tail -1 "$TMP/requests.log" | grep -q '"voice": "flag_voice"' || { echo "a flag should override the profile"; exit 1; }
"$W" --list-profiles | grep -q "^test:"

echo "== stray text is removed and image-only chapter titles are recovered"
python - "$TMP" <<'EOF2'
import sys
from ebooklib import epub
b = epub.EpubBook(); b.set_identifier("img"); b.set_title("Img"); b.set_language("en")
prose = "<p>" + "He walked on through the quiet hall. " * 120 + "</p>"
stray = '<div><p><a href="https://oceanofpdf.com"><i>OceanofPDF.com</i></a></p></div>'
docs = [("pref.xhtml", "<p>" + "The long road home. " * 200 + "</p>" + stray),
        ("book1.xhtml", "<h1>Book I</h1><h1>THE FIRST PART</h1><h1>(1-2 A.R.)</h1><p>An epigraph.</p>"),
        ("c01.xhtml", '<div><img alt="7" src="x.jpg"/></div>' + prose + stray),
        ("c02.xhtml", '<div><img alt="" src="y.jpg"/></div>' + prose)]
items = []
for name, body in docs:
    c = epub.EpubHtml(title=name, file_name=name, lang="en"); c.content = body; b.add_item(c); items.append(c)
b.toc = [epub.Link("pref.xhtml", "Preface: The Legacy", "pref")]
b.spine = items; b.add_item(epub.EpubNcx()); b.add_item(epub.EpubNav())
epub.write_epub(sys.argv[1] + "/imgbook.epub", b)
EOF2
python -I - "$TMP" <<'EOF3'
import sys
sys.path.insert(0, sys.argv[1] + "/scripts")
from epub_to_kokoro import extract_sections
secs = extract_sections(sys.argv[1] + "/imgbook.epub")
titles = [t for t, _ in secs]
assert titles == ["Preface: The Legacy", "Book I: The First Part", "Chapter 7", "Chapter 8"], titles
assert not any("oceanofpdf" in x.lower() for _, x in secs), "stray text left in"
assert secs[2][1].startswith("Chapter 7.\n"), "image-only title was not spoken"
EOF3

echo "== Roman numerals are spelled out"
python -I - "$TMP" <<'EOF4'
import sys
sys.path.insert(0, sys.argv[1] + "/scripts")
from epub_to_kokoro import expand_roman_numerals as e
assert e("Terenas Menethil II ruled.") == "Terenas Menethil the Second ruled."
assert e("Henry VIII and Menethil II's son") == "Henry the Eighth and Menethil the Second's son"
assert e("See Part II and Chapter IV.") == "See Part two and Chapter four."
assert e("I and V and he said II was odd") == "I and V and he said II was odd"
EOF4

echo "== release hygiene: dependencies, setup check, failure modes"
python - "$ROOT" <<'EOF5'
import re, sys
from pathlib import Path
root = Path(sys.argv[1])
req = {re.split(r"[<>=]", l.split("#")[0].strip())[0].lower() for l in (root / "scripts/requirements.txt").read_text().splitlines() if l.split("#")[0].strip()}
for l in (root / "scripts/requirements.txt").read_text().splitlines():
    l = l.split("#")[0].strip()
    assert not l or (">=" in l and "<" in l), f"requirement needs a lower and an upper bound: {l}"
pyproj = (root / "pyproject.toml").read_text()
block = re.search(r"^dependencies\s*=\s*\[(.*?)\]", pyproj, re.M | re.S).group(1)
dep = {re.split(r"[<>=]", d)[0].lower() for d in re.findall(r'"([^"]+)"', block)}
assert req == dep, f"requirements.txt {req} and pyproject.toml {dep} differ"
src = "".join(f.read_text() for f in (root / "scripts").glob("*.py"))
assert not re.search(r"^\s*(import|from) requests", src, re.M), "requests is no longer a dependency"
assert not re.search(r"/Users/|/home/[a-z]", src), "hardcoded home path"
EOF5
python "$TMP/scripts/check_setup.py" > "$TMP/cs.out" || { echo "check_setup failed"; cat "$TMP/cs.out"; exit 1; }
grep -q "All good" "$TMP/cs.out"
python "$TMP/scripts/check_setup.py" --url "http://127.0.0.1:$PORT" | grep -q "Kokoro server answered" || { echo "check_setup --url failed"; exit 1; }
python "$TMP/scripts/check_setup.py" --url "file:///etc/passwd" >/dev/null && { echo "file:// URL must be refused"; exit 1; } || true
echo "not an epub" > "$TMP/bad.epub"
python "$TMP/scripts/epub_to_kokoro.py" "$TMP/bad.epub" --list 2> "$TMP/bad.err" && { echo "bad epub must fail"; exit 1; } || true
grep -q "Could not read" "$TMP/bad.err" && ! grep -q Traceback "$TMP/bad.err" || { echo "bad epub should give a one-line error"; exit 1; }
python "$TMP/scripts/epub_to_kokoro.py" "$EPUB" --url "ftp://nope" --work "$TMP/never" 2> "$TMP/url.err" && { echo "ftp URL must fail"; exit 1; } || true
grep -q "http://" "$TMP/url.err" || { echo "bad URL message missing"; exit 1; }
python "$TMP/scripts/epub_to_kokoro.py" "$TMP/missing.epub" 2> "$TMP/miss.err" && { echo "missing epub must fail"; exit 1; } || true
grep -q "Epub not found" "$TMP/miss.err"
( cd "$TMP" && for m in bardoro deps resources voice_profiles epub_to_kokoro find_unknown_words test_glossary test_pronunciation review_pronunciations update_glossary; do
    PYTHONPATH="$TMP/scripts" python -c "import $m" || exit 1; done )   # importing must not run anything

echo "== user glossary folder: searched after ./glossaries, written with --user"
export BARDORO_HOME="$TMP/userhome"
UG="$BARDORO_HOME/glossaries"; mkdir -p "$UG" "$TMP/ug/glossaries"
[ "$(python "$TMP/scripts/resources.py" user)" = "$UG" ] || { echo "BARDORO_HOME not honoured"; exit 1; }
printf 'word,pronunciation\nMishra,User-ruh\n' > "$UG/series.csv"
printf 'word,pronunciation\nMishra,Local-ruh\nUrza,Er-zuh\n' > "$TMP/ug/glossaries/series.csv"
(cd "$TMP/ug" && python "$TMP/scripts/resources.py" glossary series | grep -q "ug/glossaries/series.csv") || { echo "local glossary should beat the user's"; exit 1; }
(cd "$TMP" && python "$TMP/scripts/resources.py" glossary series | grep -q "$UG/series.csv") || { echo "user glossary not found"; exit 1; }
(cd "$TMP" && python "$TMP/scripts/test_glossary.py" --list | grep -q "User-ruh") || { echo "test_glossary does not see user glossaries"; exit 1; }
printf 'word,pronunciation\nKroog,Kroo-g\n' > "$TMP/book.csv"
(cd "$TMP/ug" && python "$TMP/scripts/update_glossary.py" "$TMP/book.csv" newseries --user >/dev/null)
grep -q "^Kroog,Kroo-g$" "$UG/newseries.csv" && ! test -e "$TMP/ug/glossaries/newseries.csv" || { echo "--user did not write to the user folder"; exit 1; }
rm "$UG/series.csv"; cp "$TMP/ug/glossaries/series.csv" "$TMP/series.before"
(cd "$TMP/ug" && python "$TMP/scripts/update_glossary.py" "$TMP/book.csv" series --user >/dev/null)
grep -q "^Urza,Er-zuh$" "$UG/series.csv" && grep -q "^Kroog,Kroo-g$" "$UG/series.csv" || { echo "--user should start from the local glossary"; exit 1; }
cmp -s "$TMP/series.before" "$TMP/ug/glossaries/series.csv" || { echo "--user must not modify the local glossary"; exit 1; }
(cd "$TMP/ug" && "$TMP/scripts/bardoro" user-dir | grep -q "$UG") || { echo "bardoro user-dir failed"; exit 1; }
export BARDORO_HOME="$TMP/no-user-glossaries"

echo "== bardoro command: help, dispatch, symlinked install, plugin manifests"
B="$TMP/scripts/bardoro"
"$B" help | grep -q "^  make " || { echo "bardoro help does not list make"; exit 1; }
"$B" make --help | grep -q "Two-phase wrapper" || { echo "bardoro make --help failed"; exit 1; }
"$B" words --help | grep -q -- "--out" || { echo "bardoro words did not reach find_unknown_words.py"; exit 1; }
"$B" no-such-command >/dev/null 2>&1 && { echo "unknown command must fail"; exit 1; } || true
mkdir -p "$TMP/bin" "$TMP/viacli"; ln -s "$B" "$TMP/bin/bardoro"
(cd "$TMP/viacli" && "$TMP/bin/bardoro" make "$EPUB" cli >/dev/null 2>&1) || true
test -f "$TMP/viacli/cli_work/words.csv" || { echo "bardoro make (through a symlink) did not run phase 1"; exit 1; }
python - "$ROOT" <<'EOF6'
import json, re, sys
from pathlib import Path
root = Path(sys.argv[1])
market = json.loads((root / ".claude-plugin/marketplace.json").read_text())
plugin = json.loads((root / ".claude-plugin/plugin.json").read_text())
entry = {p["name"]: p for p in market["plugins"]}.get(plugin["name"])
assert entry and entry["source"] == "./", "marketplace must list the plugin at the repository root"
skill = re.search(r"^name:\s*(\S+)", (root / "SKILL.md").read_text(), re.M).group(1)
assert skill == plugin["name"], f"SKILL.md name {skill} != plugin name {plugin['name']}"
versions = {
    "plugin.json": plugin["version"],
    "pyproject.toml": re.search(r'^version\s*=\s*"([^"]+)"', (root / "pyproject.toml").read_text(), re.M).group(1),
    "bardoro.py": re.search(r'^VERSION\s*=\s*"([^"]+)"', (root / "scripts/bardoro.py").read_text(), re.M).group(1),
}
assert len(set(versions.values())) == 1, f"versions differ: {versions}"
assert not (root / "bin").exists(), "a top-level bin/ stops claude.ai from installing the plugin"
assert not (root / "glossaries").exists(), "glossaries are not shipped with the skill (users keep their own)"
EOF6

echo "ALL OK"
