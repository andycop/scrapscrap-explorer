# SPDX-License-Identifier: GPL-3.0-or-later
"""What the editor calls its foundations on screen (editor/static/js/foundationnames.js). The names are the editor's
own choice; nothing here is a rule of the game.

  one table       foundationnames.js names exactly the values the editor stores (editor/foundations.py FOUNDATIONS),
                  "rest" as the Improved foundation, marked recommended in the Level settings list, and "original" as
                  the Original foundation; Level settings, the offer bar, the build report and the problems list take
                  their names from it
  stored values   the stored words did not change: the page still writes and compares "rest", "original", "surface"
                  and "conform", and the world file format lists the same four
  no bare word    no text of the page, the manual, the README or the 1.5.0 release notes shows "rest" (or another
                  stored word) to the reader as the name of a foundation. Allowed: the stored value given as code
                  (`rest`), code and JSON samples, and code itself (comparisons, keys, comments)

Needs nothing from the game. Run: python -I editor/tests/test_foundation_names.py
"""
import re
import sys
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1]
REPO = EDITOR.parent
JS = EDITOR / "static" / "js"
WORDS = ("rest", "original", "surface", "conform")
ALT = "|".join(WORDS)

passed, failures = 0, []


def check(name, ok, detail=""):
    global passed
    print(f"  {'ok  ' if ok else 'FAIL'}  {name}" + (f"   [{detail}]" if not ok and detail != "" else ""))
    if ok:
        passed += 1
    else:
        failures.append(name)


def read(p):
    return p.read_text(encoding="utf-8")


print("one table")
names = read(JS / "foundationnames.js")
table = {m.group(1): (m.group(2), m.group(3), m.group(4))
         for m in re.finditer(r'^  (\w+): \{ name: "([^"]+)", tag: "([^"]*)",\s*does: "([^"]+)" \},', names, re.M)}
none = ("", "", "")
stored = re.search(r'^FOUNDATIONS = \(([^)]*)\)', read(EDITOR / "foundations.py"), re.M)
stored = sorted(re.findall(r'"(\w+)"', stored.group(1))) if stored else []
check("the table names exactly the foundations the editor stores", sorted(table) == stored == sorted(WORDS), f"{sorted(table)} / {stored}")
check("rest is the Improved foundation, recommended; original is the Original foundation",
      table.get("rest", none)[:2] == ("Improved foundation", "recommended") and table.get("original", none)[:2] == ("Original foundation", ""), table)
check("every name ends in \"foundation\" and none shows the stored word rest, surface or conform",
      all(n.endswith(" foundation") and not re.search(r"\b(rest|surface|conform)\b", n + " " + tag, re.I) for n, tag, _ in table.values()), table)
check("each has one or two short sentences saying what it does, without a stored word",
      all(20 <= len(d) <= 120 and d.endswith(".") and not re.search(r"\b(rest|surface|conform)\b|\"", d, re.I) for _, _, d in table.values()), table)
check("only rest is recommended; surface and conform carry their warnings", [v for v in table if table[v][1] == "recommended"] == ["rest"]
      and table.get("surface", none)[1] == "not recommended" and table.get("conform", none)[1] == "experimental")
users = {f: read(JS / f) for f in ("panels.js", "main.js", "problems.js")}
check("Level settings, the offer bar, the build report and the problems list take the names from it",
      all('from "./foundationnames.js"' in t for t in users.values())
      and "foundationListName(v)" in users["panels.js"] and "FOUNDATION_NAMES[v].does" in users["panels.js"]
      and 'theFoundation("rest")' in users["main.js"] and "foundationName(s.foundation)" in users["main.js"]
      and "theFoundation(m[1])" in users["problems.js"] and 'foundationStep("original")' in users["problems.js"])

print("stored values")
check("the page still stores and compares the same words", 'setFoundation("rest")' in users["main.js"] and 'foundation: "original"' in users["main.js"]
      and 'redo: () => apply("original")' in users["problems.js"] and "{ value: v," in users["panels.js"]
      and re.search(r'FOUNDATION_ORDER = \["rest", "original", "surface", "conform"\]', names) is not None)
core = read(REPO / "scrapworld" / "src" / "scrapworld" / "core.py")
check("the world file format lists the same four", re.search(r'^FOUNDATIONS = \("original", "surface", "conform", "rest"\)', core, re.M) is not None)

print("no bare word")


def js_text(t):
    """A script without its comments (/* */, and // where it starts a line or follows a space)."""
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return "\n".join(re.sub(r"(^|\s)//.*$", "", line) for line in t.split("\n"))


# What a reader would see, in the page's strings: a stored word in quotes inside a text (\"rest\" in a "..." string,
# "rest" beside the word foundation in a '...' or `...` one), "rest foundation", "to rest" as a choice, "rest:" or
# "Rest is" opening a label or a sentence.
PAGE = [r'\\"(?:%s)\\"' % ALT,
        r'[Ff]oundation,? "(?:%s)"' % ALT, r'"(?:%s)" foundation' % ALT, r'\$\{m\[1\]\}" foundation',
        r'\b(?:rest|surface|conform) foundation\b', r'[Ff]oundation (?:to|is|of) (?:rest|original|surface|conform)\b',
        r'(?:[Ss]witch\w*|level|it|[Ss]ets?|[Uu]se|[Cc]hoose|[Pp]ick) (?:this level |it |Foundation )?(?:to |on )?(?:rest|surface|conform)\b(?! of| on (?:top|and))',
        r'["`\'>](?:%s): [a-z]' % ALT, r'\bRest (?:is|makes|sets)\b', r'\b(?:Conform|Surface) (?:is|makes)\b',
        r'"Use original"', r'Foundation: original']
page_files = sorted(p for p in (EDITOR / "static").rglob("*") if p.suffix in (".js", ".html") and "vendor" not in p.parts)
hits = []
for p in page_files:
    t = js_text(read(p)) if p.suffix == ".js" else read(p)
    for n, line in enumerate(t.split("\n"), 1):
        for rx in PAGE:
            m = re.search(rx, line)
            if m:
                hits.append(f"{p.relative_to(EDITOR)}:{n}: {m.group(0)}")
check(f"no text of the page ({len(page_files)} files) shows a stored word as a foundation's name", not hits and len(page_files) > 30, hits[:6])
earlier = ['"The newer one, \\"rest\\", makes"', '`now uses the foundation "rest".`', '"Switch this level to rest"', '["rest", "rest: pads from the level\'s own ground"]',
           '"How moved buildings meet the ground. Rest is the editor\'s default"', '`With the "${m[1]}" foundation a building`', '{ label: "Use original",',
           'title: "Sets Foundation to rest in Level settings."']
missed = [s for s in earlier if not any(re.search(rx, s) for rx in PAGE)]
check("  the check finds each of the earlier wordings", not missed, missed)
fine = ['"Letting the scrap come to rest"', "the load falls the rest of the way", 'S.level.settings.foundation === "rest"', 'setFoundation("rest")', "pieces come to rest as rigid bodies",
        '"the rest went back where it came from"', 'if (key === "original") {', "`${n} poured pieces rest on top`"]
wrong = [s for s in fine if any(re.search(rx, s) for rx in PAGE)]
check("  and leaves code and the plain word alone", not wrong, wrong)


def md_text(t):
    """A document without its fenced blocks, its code spans and its links' targets (what is left is read as prose)."""
    t = re.sub(r"^```.*?^```", "", t, flags=re.S | re.M)
    t = re.sub(r"`[^`\n]*`", "`code`", t)
    return re.sub(r"\]\([^)\n]*\)", "]()", t)


DOCS = [r'"(?:%s)"' % ALT, r'\*\*(?:%s)\*\*' % ALT, r'\*\*Rest\.\*\*', r'\b(?:rest|surface|conform) foundation\b', r'[Ff]oundation (?:to |is |mode )?(?:rest|surface|conform)\b',
        r'(?:[Ss]witch\w*|level|[Ss]ets?|[Cc]hoose) (?:this level |Foundation )?(?:to |on )(?:rest|surface|conform)\b(?! of| on (?:top|and))',
        r'(?:^|[-:] )(?:rest|original|surface|conform)(?: \([^)]*\))?, (?:rest|original|surface|conform)\b']
for rel in ("docs/manual.md", "README.md", "docs/release-notes/1.5.0.md", "docs/release-notes/1.5.2.md", "CONTRIBUTING.md"):
    t = md_text(read(REPO / rel))
    hits = [f"{n}: {m.group(0)}" for n, line in enumerate(t.split("\n"), 1) for rx in DOCS for m in [re.search(rx, line)] if m]
    check(f"{rel}: no stored word shown as a foundation's name", not hits, hits[:6])
old_docs = ['a new level starts with the Foundation "rest".', "- **rest**: the building rests on the level's own ground", "**Switch this level to rest** sets", '**Rest.** With',
            "- **Foundation**: rest (the default for a new level), original, surface or conform, see"]
missed = [s for s in old_docs if not any(re.search(rx, md_text(s)) for rx in DOCS)]
check("  the check finds each of the earlier wordings", not missed, missed)
ok_docs = ["Improved foundation (stored as `rest`)", "lets every piece it moved come to rest as a solid body", "gives, under `rest`, how far each pad cuts", "the rest goes back where it came from",
           "the original scrap", "the level alone, and the rest of the level"]
wrong = [s for s in ok_docs if any(re.search(rx, md_text(s)) for rx in DOCS)]
check("  and allows the stored value as code and the plain word", not wrong, wrong)
manual = " ".join(read(REPO / "docs" / "manual.md").split())
check("the manual gives each name with its stored value once, for a reader of level.json",
      all(re.search(r"\*\*" + re.escape(table[v][0]) + r"[^*]*\*\*:[^-]*?\(Stored as `" + v + r"`\.\)", manual) for v in table)
      and "Improved foundation (stored as `rest`)" in manual, sorted(table))
notes = " ".join(read(REPO / "docs" / "release-notes" / "1.5.0.md").split())
check("the release notes name it and keep the sentence that older editors refuse such a level",
      "### The Improved foundation" in notes and "A level on the Improved foundation cannot be opened by editors before 1.5.0.** They refuse its file." in notes)

print(f"\n{passed}/{passed + len(failures)} passed" + (f"; FAILED: {failures}" if failures else ""))
sys.exit(1 if failures else 0)
