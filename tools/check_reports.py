"""Lists where quest givers differed from Lorebound's list, from the reports players sent (the LC1 lines in
lore_reports/*.txt: the approved report issues `make_lore.py --pull` saves), for you to review:

    python check_reports.py                 # writes lore_reports/review/game-checks.txt (not read by the build)
    python check_reports.py --out DIR [report.txt ...]   # other reports, written into DIR (tests)

game-checks.txt goes quest by quest, with what the reports have in common and, where they point one way, a possible
OWN_FIXES entry (make_lore.py). Agreed means two or more reports said it on the current list. Nothing here changes
the list: you decide, and add the entry. Two reports can be one player, so agreement only raises the bar.

Each line must read as Check.lua writes it:

    LC1^version^kind^quest^giver^state^code^arg^level^race^class^side^list^context

The quest list (Lorebound_Data/Data.lua, written by make_lore.py) is ours, and is run to read it, as check_lore.py
does.
"""
import glob
import os
import re
import sys
from collections import defaultdict

import lupa

from make_lore import OWN_FIXES, QUEST_ID

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..")
DATA = os.path.join(REPO, "Lorebound_Data", "Data.lua")
REPORTS = os.path.join(HERE, "lore_reports")
REVIEW = os.path.join(REPORTS, "review")  # a folder: make_lore.py reads only lore_reports/*.txt
AGREE = 2  # reports that must say the same

# Lore.lua's states and reason codes (its WHY table), for reading the reports.
STATES = {1: "done", 2: "in the log", 3: "available", 4: "coming up", 5: "locked out", 6: "not for them"}
REASONS = {1: "needs a quest gone for good", 2: "did the other of a pair", 3: "holds the other of a pair",
           4: "its target is in the log", 5: "the next step is in the log", 7: "past its highest level",
           8: "past its highest reputation", 9: "only while its parent is in the log", 10: "after another quest",
           11: "while another quest is in the log", 12: "below its level", 13: "below the reputation",
           14: "below the skill", 15: "skipped: went straight to its target", 16: "skipped: did the next step",
           17: "no longer needed", 18: "shut off while another quest is in the log", 19: "needs a spell",
           20: "knows what it teaches", 21: "needs another quest picked up"}
RACES = {1: "Human", 2: "Orc", 3: "Dwarf", 4: "Night Elf", 5: "Undead", 6: "Tauren", 7: "Gnome", 8: "Troll",
         95: "Skyborne", 96: "Skyborne"}
CLASSES = {1: "Warrior", 2: "Paladin", 3: "Hunter", 4: "Rogue", 5: "Priest", 7: "Shaman", 8: "Mage", 9: "Warlock",
           11: "Druid"}
# Row fields, as Core.lua's ns.F numbers them (1-based).
F_MIN_LEVEL, F_NAME, F_STARTER, F_STARTER_KIND = 3, 4, 6, 7
F_NEEDS_ALL, F_NEEDS_ANY, F_FINISHER = 10, 11, 22

NUMBER = re.compile(r"[0-9]{1,9}")


def quest_list():
    """The list's version and its quests (the Alliance view and the Horde one)."""
    lua = lupa.LuaRuntime()
    lua.execute(open(DATA, encoding="utf-8").read())
    data = lua.globals().LoreboundData

    def plain(value):
        if value is None or not hasattr(value, "items"):
            return value
        return [plain(v) for _, v in sorted(value.items())]

    alliance = {}
    for qid, row in data.quests.items():
        alliance[int(qid)] = {i: plain(row[i]) for i in range(1, 33) if row[i] is not None}
    horde = {qid: dict(row) for qid, row in alliance.items()}
    for qid, diff in (data.horde or {}).items():
        row = horde.get(int(qid))
        for field, value in (diff.items() if row is not None else []):
            if value is False:
                row.pop(int(field), None)
            else:
                row[int(field)] = plain(value)
    return data.version, {"A": alliance, "H": horde}


def name(quests, qid):
    row = quests.get(qid)
    return "%s (%d)" % (row.get(F_NAME, "?"), qid) if row else "quest %d" % qid


def context(field):
    """{quest: "d" done or "a" in the log} from a report's context field ("991d,1010a")."""
    out = {}
    for part in field.split(","):
        m = re.fullmatch(r"([0-9]{1,7})([da])", part)
        if m:
            out[int(m.group(1))] = m.group(2)
    return out


def number(text):
    return int(text) if NUMBER.fullmatch(text) else None


def read_checks(paths):
    """LC1 lines by (quest, kind): each a dict of its fields, with the report (file) it came in. A line sent twice
    in one report counts once."""
    groups, seen = defaultdict(list), set()
    for path in paths:
        report = os.path.basename(path)
        for line in open(path, encoding="utf-8", errors="replace", newline="\n"):
            f = line.strip().split("^")
            if f[0] != "LC1" or len(f) != 14 or f[2] not in ("o", "m", "g") or not QUEST_ID.fullmatch(f[3]):
                continue
            giver, level = number(f[4]), number(f[8])
            if giver is None or level is None or f[11] not in ("A", "H") or len(f[12]) > 40 or (report, line) in seen:
                continue
            seen.add((report, line))
            groups[(int(f[3]), f[2])].append({
                "report": report, "version": f[1], "giver": giver, "state": number(f[5]), "code": number(f[6]),
                "arg": number(f[7]), "level": level, "race": number(f[9]), "class": number(f[10]), "side": f[11],
                "list": f[12], "context": context(f[13]),
            })
    return groups


def lowest_agreed(reports):
    """The lowest level two reports were offered it at or below (one odd report can't set it), or None."""
    lows = sorted(min(r["level"] for r in reports if r["report"] == s) for s in {r["report"] for r in reports})
    return lows[AGREE - 1] if len(lows) >= AGREE else None


def suggest(views, qid, kind, reports):
    """What the reports have in common, and an OWN_FIXES entry where they point one way (or None). Judged by the
    side most of them are from."""
    side = "H" if sum(r["side"] == "H" for r in reports) * 2 > len(reports) else "A"
    quests = views[side]
    row = quests.get(qid, {})
    if kind == "g":
        givers = sorted({r["giver"] for r in reports})
        return ("offered by creature %s, which the list doesn't name as its giver" % ", ".join(map(str, givers)),
                "add the giver (QuestieDB's startedBy) and its spawn, if it's the same NPC elsewhere")
    if kind == "m":
        # The quests done or held in every report (its own prerequisites aside: those are meant to be done).
        common = None
        for r in reports:
            common = set(r["context"]) if common is None else common & set(r["context"])
        needs = {abs(q) for q in (row.get(F_NEEDS_ALL) or []) + (row.get(F_NEEDS_ANY) or [])}
        common = sorted((common or set()) - needs)
        if not common:
            return ("not offered, and nothing done in common (lowest level %d; the list says from level %s): a"
                    " prerequisite the list lacks, or a higher level?" % (min(r["level"] for r in reports),
                                                                          row.get(F_MIN_LEVEL) or "-"), None)
        finisher = row.get(F_FINISHER)
        crumbs = [q for q in common if finisher and quests.get(q, {}).get(F_STARTER) == finisher
                  and not quests.get(q, {}).get(F_STARTER_KIND)]
        namesakes = [q for q in common if row.get(F_NAME) and quests.get(q, {}).get(F_NAME) == row.get(F_NAME)]
        held = "; every report has %s done or held" % ", ".join(name(quests, q) for q in common[:6])
        if len(crumbs) == 1:
            return ("not offered once %s is done or held? Its finisher gives that, so perhaps a breadcrumb (check"
                    " it's offered without)%s" % (name(quests, crumbs[0]), held),
                    "%d: {BREADCRUMB_FOR: %d}," % (qid, crumbs[0]))
        if len(namesakes) == 1:
            return ("not offered once %s, a quest of the same name, is done or held%s"
                    % (name(quests, namesakes[0]), held), "%d: {EXCLUSIVE + ADD: [%d]}," % (qid, namesakes[0]))
        if crumbs:
            held += " (its finisher gives %s: one may be what it leads to)" % ", ".join(map(str, crumbs))
        return ("not offered" + held, None)
    # Offered though the list says otherwise: by the list's reason.
    codes = {r["code"] for r in reports}
    states = {r["state"] for r in reports}
    if codes == {12}:
        low = lowest_agreed(reports)
        return ("offered below the list's level %s (lowest: %s)" % (row.get(F_MIN_LEVEL), ", ".join(
            str(min(r["level"] for r in reports if r["report"] == s)) for s in sorted({r["report"] for r in reports}))),
            "%d: {REQ_LEVEL: %d}," % (qid, low) if low else None)
    if codes == {10}:
        needs = sorted({r["arg"] for r in reports if r["arg"]})
        undone = [q for q in needs if all(r["context"].get(q) != "d" for r in reports)]
        if undone:
            return ("offered before %s is done, which the list needs first"
                    % ", ".join(name(quests, q) for q in undone), None)
    if states == {6}:
        races = sorted({RACES.get(r["race"], str(r["race"])) for r in reports})
        classes = sorted({CLASSES.get(r["class"], str(r["class"])) for r in reports})
        return ("offered to %s %s, whom the list leaves it out for (races, class or side)"
                % ("/".join(races), "/".join(classes)), None)
    words = sorted({REASONS.get(c, STATES.get(s, "?")) for c, s in ((r["code"], r["state"]) for r in reports)})
    return ("offered though the list says: %s" % "; ".join(words), None)


def write_checks(path, version, views, groups):
    agreed, once, older = [], [], []
    for (qid, kind), reports in sorted(groups.items()):
        current = [r for r in reports if r["list"] == version]
        use = current or reports
        sources = {r["report"] for r in use}
        why, fix = suggest(views, qid, kind, use)
        levels = sorted({r["level"] for r in use})
        who = sorted({"%s %s" % (RACES.get(r["race"], "?"), CLASSES.get(r["class"], "?")) for r in use})
        givers = sorted({r["giver"] for r in use})
        versions = sorted({r["version"] or "?" for r in use})
        block = ["%s [%s] %s" % (name(views["A"], qid), {"o": "offered", "m": "missing", "g": "other giver"}[kind], why),
                 "    %d report%s (%s), Lorebound %s, levels %s, %s; giver %s" % (
                     len(sources), "" if len(sources) == 1 else "s", ", ".join(sorted(sources)[:6]),
                     ", ".join(versions[-3:]), ", ".join(map(str, levels[:8])), ", ".join(who[:6]),
                     ", ".join(map(str, givers)))]
        if qid in OWN_FIXES:
            block.append("    OWN_FIXES already has an entry for it: a release since may have fixed this")
        if fix:
            block.append("    possible fix: " + fix)
        if not current:
            older.append("\n".join(block))
        else:
            (agreed if len(sources) >= AGREE else once).append("\n".join(block))
    with open(path, "w", encoding="utf-8", newline="\n") as out:
        out.write("Where quest givers differed from Lorebound's list (tools/check_reports.py). The list's version"
                  " now: %s. A possible fix is a guess from what the reports share: check it in game first.\n\n"
                  % version)
        for title, blocks in (("Agreed: %d reports or more" % AGREE, agreed), ("Seen once", once),
                              ("Only from older lists (fixed since?)", older)):
            out.write("== %s ==\n\n%s\n\n" % (title, "\n\n".join(blocks) or "(none)"))
    return len(agreed), len(once), len(older)


def shown(path):
    try:
        return os.path.relpath(path, REPO)
    except ValueError:  # another drive
        return path


def main():
    args = sys.argv[1:]
    review = REVIEW
    if args[:1] == ["--out"]:
        if len(args) < 2:
            raise SystemExit("--out needs a folder: python check_reports.py --out DIR [report.txt ...]")
        review, args = args[1], args[2:]
    groups = read_checks(args or sorted(glob.glob(os.path.join(REPORTS, "*.txt"))))
    if not groups:
        raise SystemExit("no quest giver reports (LC1 lines) in lore_reports: approve report issues, then"
                         " python make_lore.py --pull")
    os.makedirs(review, exist_ok=True)
    version, views = quest_list()
    checks = os.path.join(review, "game-checks.txt")
    agreed, once, older = write_checks(checks, version, views, groups)
    print("Quest givers that differ from the list: %d agreed, %d seen once, %d only on older lists (%s)."
          % (agreed, once, older, shown(checks)))


if __name__ == "__main__":
    main()
