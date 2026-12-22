"""Builds Lorebound's quest list: Lorebound_Data/Data.lua (every quest on WoW Forever that Lorebound counts, with
its zone, levels, who may take it, what it needs first, what shuts it off and where its quest giver stands),
the quest pages' text (lore_pages.py; Lorebound_Text, Lorebound_Text_EasternKingdoms and Lorebound_Text_Kalimdor) and
the site's copy (site/public/data).

    python make_lore.py                  # in tools/
    python make_lore.py --pull           # first saves the open quest reports you've approved into lore_reports (gh)
    python make_lore.py --pull --close   # and closes those issues afterwards, with a thank-you
    python make_lore.py --close-pulled   # only closes the issues lore_reports/issue-<n>.txt came from (the weekly
                                         # update runs it once the build is committed)
    python make_lore.py --trust          # takes reported quests without checking them online

Sources (the addons' files are copied into sources/ by refresh_sources.py; the weekly update builds from those):
- Zquest's Data folder (an export of QuestieDB's Forever database, GPL-3.0): quests with their chains,
  breadcrumbs and exclusive groups, the Horde view's differences, and the NPCs, objects and items
  that start and end them (names and spawn points, with Zquest's zone-to-map table).
- QuestieDB's Forever corrections (GPL-3.0, fetched fresh on GitHub each week with the names they use): laid
  over Zquest's rows in QuestieDB's own order (the Classic baseline, the generated Forever base, the play
  traces and the quest links found in them, then Questie's hand-written Forever fixes), and the side-only
  ones over each side's view, so the list follows QuestieDB as it is now and not as it was at Zquest's
  export (Zquest isn't updated any more). Quests Zquest hasn't got start from QuestieDB's raw Forever row
  (data/Forever/foreverQuestDB.lua) where it has one, and join the list once the corrections make them whole
  (a name and a level; Forever's own Dungeon Set quests among them). Read as data: the Lua is parsed, never run. A
  build that would drop quests the list has, with no reason, stops before writing anything. Lorebound's
  own corrections (OWN_FIXES: what the game does that no source has, such as an unmarked breadcrumb) go
  on last.
- Quest Completist's Forever data: quests the first hasn't got (name, level, zone, faction, classes,
  one prerequisite, minimum level). Its holiday and profession quests are left out.
- Questie's quest blacklist: quests it hides on Forever (those of content phases not out yet, "Welcome!" in each
  starting zone, duplicates, flags), which Zquest leaves out and Quest Completist doesn't.
- ForeverDungeonJournal's dungeon list: which quests belong to which dungeon (each wing's quests on its
  dungeon's page), and the dungeon quests the others haven't got (Forever's new dungeons). Without it, a
  quest moves to a dungeon when what it's about is inside one (Zquest's rule, stricter).
- Players' reports (lore_reports/*.txt): the codes Lorebound's "Share new quests" box makes, for
  quests none of the above has. Each LM1 line adds its quest (name, zone, level, sides that met it,
  quest giver and where, who takes it in); "before" (the quest turned in just before at the same giver)
  is a hint for a person, not a prerequisite. A reported quest is only taken when its ID is in the
  game's own quest list and its name matches Wowhead's (Forever section, through the tooltip endpoint
  its embed script uses; answers cached in lore_reports/.verified.json); the rest go to
  lore_reports/needs-a-look.txt with the reason. LT1 lines carry a quest's Forever text as players read
  it, and LR1 lines its rewards as the game showed them (lore_pages.py puts both on the quest's page where
  Classic's don't apply). ForeverDungeonJournal's rewards fill its dungeon quests' pages the same way.
- The game's files (game_files.py: this PC's client, else wago.tools's copy of Forever's newest build):
  the dungeon journal's art (interface/encounterjournal/ui-ej-background-*, named in the listfile) for each
  dungeon's and raid's badge, row and page; the WorldMapOverlay tables, so the journal shows each zone's map
  fully revealed; QuestV2 (the quest IDs Forever has; anything missing from it is left out) and AreaTable
  (zone names in Forever's spelling, continent, parent zone). Map.csv from wago_classic says which instance
  maps are dungeons and which raids.

Also left out: repeatable quests, quests needing a world event, seasonal categories (holidays, the
Darkmoon Faire, invasions) and unused ones, because none of those is something you finish once.
"""
import csv
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request

import lupa
import numpy as np
from luaparser import ast as lua_ast, astnodes as lua_nodes
from PIL import Image

import db2
import lore_pages
from game_files import AGENT, GameFiles, wago_csv

HERE = os.path.dirname(os.path.abspath(__file__))
# The quest addons' data, copied into the repository (refresh_sources.py copies them from the AddOns folder).
ADDON_SOURCES = os.path.join(HERE, "..", "sources")
ZQUEST = os.path.join(ADDON_SOURCES, "Zquest", "Data")
COMPLETIST = os.path.join(ADDON_SOURCES, "QuestCompletist", "qcQuestData.lua")
BLACKLIST = os.path.join(ADDON_SOURCES, "Questie", "QuestieQuestBlacklist.lua")
# Questie's content phases (which phase Forever is in, and the quests of each phase still to come): its blacklist
# leaves out the quests of phases not out yet, so they join the list by themselves once Questie moves Forever on.
CONTENT_PHASES = [os.path.join(ADDON_SOURCES, "Questie", "ContentPhases", name) for name in ("ContentPhases.lua",
                                                                                              "Forever.lua")]
QUESTIEDB = os.path.join(ADDON_SOURCES, "QuestieDB")  # its src/corrections/Forever files, and enum/ (the names used)
# QuestieDB's Forever corrections, in the order it lays them over its raw data (its docs/forever.md): the Classic
# baseline, the generated Forever base, the play traces, the quest links found in them, then the hand-written fixes.
# Each is (file under QUESTIEDB, the function whose `return { ... }` holds them).
QUESTIEDB_STATIC = [("legacy/classicQuestFixes.lua", "Load"), ("generated/foreverBaseQuest.lua", "Load"),
                    ("traces/foreverQuestTraces.lua", "Load"), ("traces/foreverQuestRelationTraces.lua", "Load"),
                    ("foreverQuestFixes.lua", "Load")]
# Its side-only corrections, which outrank all of the above: each function holds a questFixesHorde and a
# questFixesAlliance table.
QUESTIEDB_DYNAMIC = [("legacy/classicQuestFixes.lua", "LoadFactionFixes"),
                     ("traces/foreverQuestDynamicTraces.lua", "LoadDynamic"), ("foreverQuestFixes.lua", "LoadDynamic")]
QUESTIEDB_AUTHORED = "foreverQuestFixes.lua"  # the hand-written fixes: their whole quests show the files kept shape
# Its raw Forever quests (data/Forever/foreverQuestDB.lua, `[quest] = { ... },` a line each): what a quest Zquest hasn't
# got starts from before the corrections go on, as in QuestieDB itself.
QUESTIEDB_RAW = os.path.join(QUESTIEDB, "data", "foreverQuestDB.lua")
QUESTIEDB_RAW_LEAST = 3000  # rows it must hold (4,244 on 2026-12-17): fewer means the file changed shape
ADD, REMOVE = 1000, 2000  # a fix's field_add and field_remove keys, read as the field's number plus these
JOURNAL = os.path.join(ADDON_SOURCES, "ForeverDungeonJournal", "Dungeons.lua")
ONE_FOR_ALL = os.path.join(ADDON_SOURCES, "OneForAll", "QuestRewards.lua")  # GPL-3: gear rewards by quest
GAME_REWARDS = os.path.join(ADDON_SOURCES, "Game", "rewards.json")  # the game server's own answers (tools/harvest)
REPORTS = os.path.join(HERE, "lore_reports")
REPORT_REPO = "frogwizard-dev/loremaster-reports"  # where lb.frogwizard.net files reports (site/)
APPROVED = "approved"  # the label you add to a report issue once you've read it and it's right
OUT = os.path.join(HERE, "..", "Lorebound_Data", "Data.lua")
NEWLINE, BLANK_LINE = chr(10), chr(10) * 2
SITE_DATA = os.path.join(HERE, "..", "site", "public", "data")  # the site's copy (lb.frogwizard.net)

QUEST_V2, AREA_TABLE = 1139443, 1353545  # community listfile IDs
WORLD_MAP_OVERLAY, WORLD_MAP_OVERLAY_TILE = 1134579, 1957212

# QuestieDB's quest fields (its questKeys).
NAME, STARTED_BY, FINISHED_BY, REQ_LEVEL, QUEST_LEVEL, RACES, CLASSES, OBJ_TEXT = 1, 2, 3, 4, 5, 6, 7, 8
OBJECTIVES = 10  # { creatures, objects, items, ... }, each { { id, text }, ... }
PRE_GROUP, PRE_SINGLE, EXCLUSIVE, ZONE_OR_SORT, REQ_SKILL, MIN_REP, MAX_REP = 12, 13, 16, 17, 18, 19, 20
NEXT_IN_CHAIN, SPECIAL_FLAGS, PARENT, REP_REWARD, BREADCRUMB_FOR = 22, 24, 25, 26, 27
REQ_SPELL, REQ_MAX_LEVEL, UNTIL_COMPLETED, STARTING_WITH, DISABLED_BY = 30, 32, 33, 34, 36
REPEATABLE = 1  # specialFlags bit 2 is exploration or a scripted objective, not an event: kept
NPC_NAME, NPC_SPAWNS, NPC_ZONE, NPC_FRIENDLY = 1, 7, 9, 13
ITEM_NPC_DROPS, ITEM_OBJECT_DROPS, ITEM_ITEM_DROPS, ITEM_VENDORS = 2, 3, 4, 14
OBJECT_NAME, OBJECT_SPAWNS, OBJECT_ZONE = 1, 4, 5

# Lorebound's own corrections, in QuestieDB's shape ({ quest: { field: value } }), laid over both views after all of
# QuestieDB's: each one is something the game does that no source has, with the evidence for it. The build says so
# once the sources agree, and the entry can go.
OWN_FIXES = {
    # Trek to Ashenvale: a breadcrumb for Raene's Cleansing. Sentinel Selarin stops offering it once that's done (a
    # player's report, 2026-12-17; Wowhead's Classic Era comments say the same). QuestieDB, the classic server
    # database, AzerothCore and Wowhead's pages all leave it out.
    990: {BREADCRUMB_FOR: 991},
}

# Lorebound's own spawn corrections, in Zquest's shape ({ (kind, id): { area: [[x, y], ...] } }, kind "N" an NPC, "O"
# an object): where the game has moved something since the sources were made, with the evidence. Each replaces all
# of that NPC's or object's spawns; the build says so once the sources agree, and the entry can go.
OWN_SPAWNS = {
    # Henrig Lonebrow's Journal (starts Lonebrow's Journal, 1100): Forever's 2026-11-11 hotfix moved it from the body
    # by the Great Lift (30.7, 24.4) to another body to the south, at 31.3, 28.1 (a player's report, 2026-12-21, and
    # Wowhead's comments of 13 and 14 Nov 2026).
    ("O", 19861): {400: [[31.3, 28.1]]},
}

# QuestSort IDs (stored negated), named by Forever's own QuestSort table.
SEASONAL = {22, 364, 365, 366, 368, 369}  # Seasonal, Darkmoon Faire, AQ war, Lunar Festival, Invasion, Midsummer
CLASS_IDS = {"Warrior": 1, "Paladin": 2, "Hunter": 3, "Rogue": 4, "Priest": 5, "Shaman": 7, "Mage": 8,
             "Warlock": 9, "Druid": 11}
CLASS_SORTS = {61: "Warlock", 81: "Warrior", 82: "Shaman", 141: "Paladin", 161: "Mage", 162: "Rogue",
               261: "Hunter", 262: "Priest", 263: "Druid"}
PROFESSION_SORTS = {24: "Herbalism", 101: "Fishing", 121: "Blacksmithing", 181: "Alchemy",
                    182: "Leatherworking", 201: "Engineering", 264: "Tailoring", 304: "Cooking",
                    324: "First Aid"}
OTHER_SORTS = {1: "Epic", 221: "Treasure Maps", 284: "Special", 344: "Legendary", 367: "Reputation",
               641: "Nightmare Incursions", 644: "Blackrock Eruption", 660: "The High Order",
               676: "Night Elf"}

# Areas the game's area table files under the wrong zone: their quests go where their giver stands. Timbermaw Hold
# (Forever: Blackmaw Hold), the tunnel between Felwood and Winterspring, is Azshara's in the table; QuestieDB files
# the Timbermaw quests given at either end there.
BY_GIVER_AREAS = {1216}
# The capitals by map, and whose they are (1 Alliance, 2 Horde): the other side's guards attack on sight.
CAPITALS = {1453: 1, 1455: 1, 1457: 1, 1454: 2, 1456: 2, 1458: 2}
GROUPS = ["Eastern Kingdoms", "Kalimdor", "Dungeons", "Raids", "Class", "Professions", "PvP", "Other"]
EK, KALIMDOR, DUNGEONS, RAIDS, CLASS, PROFESSIONS, PVP, OTHER = range(1, 9)
# Professions and PvP aren't in the Lorebound total (Core.lua's IN_TOTAL), so they hold what one
# character can't finish: a quest per profession or per craftable item.
PROFESSION_SORTS[666] = "Camping"                                   # Camping 101: one per profession
RENAMED = {"Crafting": ("Craftsman's Writs", PROFESSIONS)}          # one writ per craftable item
# Riding quests (level 40 and 60) get a zone of their own, so they don't hold back the starting zones they're in.
RIDING_ZONE = "Riding"
RIDING_NAMES = {"An Epic Ride", "Swift as the Wind"}  # some have no objective to know them by
CONTINENT_MAPS = {1414, 1415}  # Kalimdor, Eastern Kingdoms
RIDING_OBJECTIVE = re.compile(r"Riding skill|choose your first mount")
# A quest-starting item's page: how many of what has it are named, and how many spawns its map shows.
MAX_HOLDERS, MAX_DROP_SPOTS = 12, 40

# Race masks: classic races' bits, plus the playable-race bits of Forever's Skyborne (race 95 is
# bit 32, Alliance; race 96 is bit 33, Horde). Quest Completist marks both with bit 26 instead.
ALLIANCE_CLASSIC, HORDE_CLASSIC = 77, 178
SKYBORNE_A, SKYBORNE_H, COMPLETIST_NEW = 2 ** 32, 2 ** 33, 2 ** 26

# Our row: the field positions Lorebound reads (Core.lua's F table matches these, 1-based in Lua). chain is filled
# last (lore_pages' chains); mine is only ever set in game (a learned quest's row), never here.
ROW = ["zone", "level", "minLevel", "name", "objective", "starter", "starterKind", "races", "classes",
       "needsAll", "needsAny", "exclusiveTo", "nextInChain", "breadcrumbFor", "parent", "skill",
       "minRep", "maxRep", "maxLevel", "untilDone", "faction", "finisher", "map", "x", "y", "starterIDs",
       "starterFrom", "chain", "mine", "startingWith", "disabledBy", "spell", "spots"]
I = {name: i for i, name in enumerate(ROW)}
LINKS_MANY = ("needsAll", "needsAny", "exclusiveTo")
LINKS_ONE = ("nextInChain", "breadcrumbFor", "parent", "untilDone", "startingWith", "disabledBy")


def run_addon_file(lua, path, ns):
    """Runs a Zquest data file (`local _, ns = ...`) against our own ns table."""
    src = open(path, encoding="utf-8").read()
    lua.eval("function(src, ns) return assert(load(src))('Zquest', ns) end")(src, ns)


# QuestieDB's quest fields in order (its src/meta/questMeta.lua): Zquest's rows number them the same way.
QUESTIE_FIELDS = ("name startedBy finishedBy requiredLevel questLevel requiredRaces requiredClasses objectivesText "
                  "triggerEnd objectives sourceItemId preQuestGroup preQuestSingle childQuests inGroupWith exclusiveTo "
                  "zoneOrSort requiredSkill requiredMinRep requiredMaxRep requiredSourceItems nextQuestInChain "
                  "questFlags specialFlags parentQuest reputationReward breadcrumbForQuestId breadcrumbs "
                  "extraObjectives requiredSpell requiredSpecialization requiredMaxLevel availableUntilCompleted "
                  "availableStartingWith requiredRanks disabledByQuest").split()
RACE_NAMES = {"NONE": 0, "HUMAN": 1, "ORC": 2, "DWARF": 4, "NIGHT_ELF": 8, "UNDEAD": 16, "TAUREN": 32, "GNOME": 64,
              "TROLL": 128, "SKYBORNE_ALLIANCE": SKYBORNE_A, "ALL_ALLIANCE": ALLIANCE_CLASSIC + SKYBORNE_A,
              "SKYBORNE_HORDE": SKYBORNE_H, "ALL_HORDE": HORDE_CLASSIC + SKYBORNE_H}
CLASS_NAMES = {"NONE": 0, "WARRIOR": 1, "PALADIN": 2, "HUNTER": 4, "ROGUE": 8, "PRIEST": 16, "SHAMAN": 64,
               "MAGE": 128, "WARLOCK": 256, "DRUID": 1024}


class NotData(Exception):
    pass


def lua_data(node, names):
    """A parsed Lua expression's value when it's plain data: tables, numbers, strings, nil, true and false, sums and
    negatives, NAME.KEY constants from names, and l10n("text"). Anything else raises NotData."""
    if isinstance(node, lua_nodes.Number):
        return node.n
    if isinstance(node, lua_nodes.String):
        return node.s.decode("utf-8") if isinstance(node.s, bytes) else node.s
    if isinstance(node, (lua_nodes.Nil, lua_nodes.TrueExpr, lua_nodes.FalseExpr)):
        return {lua_nodes.Nil: None, lua_nodes.TrueExpr: True, lua_nodes.FalseExpr: False}[type(node)]
    if isinstance(node, lua_nodes.UMinusOp):
        return -lua_data(node.operand, names)
    if isinstance(node, lua_nodes.AddOp):
        return lua_data(node.left, names) + lua_data(node.right, names)
    if isinstance(node, lua_nodes.SubOp):  # a race mask less one race (raceIDs.ALL_HORDE - raceIDs.UNDEAD)
        return lua_data(node.left, names) - lua_data(node.right, names)
    if (isinstance(node, lua_nodes.Index) and node.notation == lua_nodes.IndexNotation.DOT
            and isinstance(node.value, lua_nodes.Name) and node.idx.id in names.get(node.value.id, {})):
        return names[node.value.id][node.idx.id]
    if (isinstance(node, lua_nodes.Call) and isinstance(node.func, lua_nodes.Name) and node.func.id == "l10n"
            and len(node.args) == 1):
        return lua_data(node.args[0], names)
    if isinstance(node, lua_nodes.Table):
        out, position = {}, 0
        for field in node.fields:
            if field.key is None:  # positional
                position += 1
                key = position
            else:
                key = lua_data(field.key, names) if field.between_brackets else field.key.id
            value = lua_data(field.value, names)
            if value is not None:
                out[key] = value
        return out
    raise NotData(type(node).__name__)


LOST_MOST = 15  # quests one build may drop from the list, each for a reason, before it stops to be checked
GIVER_IDS = 6  # the most creature IDs kept for one quest's giver (the same NPC in several places or phases)
GIVER_SPOTS = 6  # the most other places kept where a quest's givers stand (the world map's pins for it)
SPOTS_APART = 3.0  # how far apart (map percent) two givers' places must be on one map to count as two
SPOTS_APART_SAME = 10.0  # and two places of one NPC (one that wanders, or has spawn points close together)
# The maps only one side walks safely, for a giver's other places: its capitals and its races' starting zones.
SIDE_MAPS = {**CAPITALS, 1429: 1, 1426: 1, 1438: 1, 1411: 2, 1412: 2, 1420: 2}
QUESTIEDB_LEAST = 100  # whole quests the hand-written fixes must hold (144 on 2026-12-07): fewer means its files changed
QUESTIEDB_LEAST_FIXES = 100  # quests each corrections table must touch (the smallest, the links, had 216 on 2026-12-14)
QUESTIEDB_LEAST_SIDE = 20  # and each side-only table (the smallest, the Classic baseline's Alliance one, had 83)
NESTED = (STARTED_BY, FINISHED_BY)  # { creatures, objects, items }: an addition or removal goes kind by kind


def questiedb_names():
    """The names QuestieDB's correction files use (questKeys, raceIDs, zoneIDs...), from its enum files. A field's
    _add and _remove keys read as the field's number plus ADD or REMOVE."""
    enum = {}
    for name in ("quests", "zones", "factions", "professions", "icons"):
        tree = lua_ast.parse(open(os.path.join(QUESTIEDB, "enum", name + ".lua"), encoding="utf-8").read())
        for node in lua_ast.walk(tree):  # constants.<table> = { NAME = value, ... }
            if (isinstance(node, lua_nodes.Assign) and isinstance(node.targets[0], lua_nodes.Index)
                    and getattr(node.targets[0].value, "id", None) == "constants"
                    and isinstance(node.values[0], lua_nodes.Table)):
                table = enum[node.targets[0].idx.id] = {}
                for field in node.values[0].fields:
                    if isinstance(field.key, lua_nodes.Name) and not field.between_brackets:
                        try:
                            table[field.key.id] = lua_data(field.value, {})
                        except (NotData, TypeError):
                            pass  # worked out from other names: a fix that uses it isn't read
    keys = {}
    for i, field in enumerate(QUESTIE_FIELDS, 1):
        keys[field], keys[field + "_add"], keys[field + "_remove"] = i, ADD + i, REMOVE + i
    return {"questKeys": keys, "raceIDs": RACE_NAMES, "classIDs": CLASS_NAMES, "zoneIDs": enum["zoneIDs"],
            "sortKeys": enum["sortKeys"], "specialFlags": enum["specialFlags"], "factionIDs": enum["factionIDs"],
            "questFlags": enum["questFlags"], "profKeys": enum["professionKeys"],
            "specKeys": enum["specializationKeys"], "rankKeys": enum["rankNames"], "Questie": enum["iconTypes"]}


def questiedb_body(tree, name, path):
    """The statements of `function Module:name()` in a parsed QuestieDB file."""
    for node in lua_ast.walk(tree):
        if isinstance(node, lua_nodes.Method) and node.name.id == name:
            return node.body.body
    sys.exit("QuestieDB's %s has no %s() any more: its files changed shape, so questiedb_layers() needs a look"
             " before the list can be built" % (path, name))


def questiedb_fixes(table, names, path, least=QUESTIEDB_LEAST_FIXES):
    """A corrections table as { quest: { key: value } } (key: the field's number, plus ADD or REMOVE for _add and
    _remove), and per quest the fields that couldn't be read (a name or an expression this doesn't know). A field
    set to nil changes nothing (Lua drops it), so it's left out."""
    fixes, unread = {}, {}
    for entry in table.fields:
        try:
            qid = lua_data(entry.key, names)
        except (NotData, TypeError):
            print("QuestieDB %s: a quest named by something this can't read, left out" % path)
            continue
        fix = fixes[qid] = {}  # a quest named twice: the later entry replaces the earlier, as in Lua
        for inner in getattr(entry.value, "fields", []):
            try:
                key, value = lua_data(inner.key, names), lua_data(inner.value, names)
            except (NotData, TypeError, KeyError):
                unread.setdefault(qid, []).append(getattr(getattr(inner.key, "idx", None), "id", "?"))
                continue
            if value is not None:
                fix[key] = value
    if len(fixes) < least:
        sys.exit("QuestieDB's %s holds fixes for %d quests, not the %d+ it had: its files changed shape, so"
                 " questiedb_layers() needs a look before the list can be built" % (path, len(fixes), least))
    return fixes, unread


def questiedb_layers():
    """QuestieDB's Forever corrections, read as data (the files are parsed, never run): the static ones in order
    ([(file, fixes)]), the side-only ones ({"Alliance": [fixes, ...], "Horde": [...]}) and per file the fields it
    couldn't read ({file: {quest: [field names]}}; a side-only table's under "file (side-only)"). Stops the build
    when the files have changed shape."""
    names, trees = questiedb_names(), {}

    def tree(path):
        if path not in trees:
            trees[path] = lua_ast.parse(open(os.path.join(QUESTIEDB, *path.split("/")), encoding="utf-8").read())
        return trees[path]
    static, dynamic, unread = [], {"Alliance": [], "Horde": []}, {}
    for path, function in QUESTIEDB_STATIC:  # Load()'s `return { [quest] = { ... }, ... }`
        table = next((statement.values[0] for statement in questiedb_body(tree(path), function, path)
                      if isinstance(statement, lua_nodes.Return) and statement.values
                      and isinstance(statement.values[0], lua_nodes.Table)), None)
        if table is None:
            sys.exit("QuestieDB's %s:%s() returns no table any more: questiedb_layers() needs a look" % (path, function))
        fixes, missed = questiedb_fixes(table, names, path)
        static.append((path, fixes))
        unread[path] = missed
    for path, function in QUESTIEDB_DYNAMIC:  # local questFixesHorde = { ... }, local questFixesAlliance = { ... }
        tables = {statement.targets[0].id: statement.values[0]
                  for statement in questiedb_body(tree(path), function, path)
                  if isinstance(statement, lua_nodes.LocalAssign) and len(statement.targets) == 1
                  and statement.values and isinstance(statement.values[0], lua_nodes.Table)}
        for side in ("Alliance", "Horde"):
            if "questFixes" + side not in tables:
                sys.exit("QuestieDB's %s:%s() has no questFixes%s any more: questiedb_layers() needs a look"
                         % (path, function, side))
            fixes, missed = questiedb_fixes(tables["questFixes" + side], names, "%s (%s)" % (path, side),
                                            QUESTIEDB_LEAST_SIDE)
            dynamic[side].append(fixes)
            for qid, fields in missed.items():
                unread.setdefault(path + " (side-only)", {}).setdefault(qid, []).extend(fields)
    authored = dict(static)[QUESTIEDB_AUTHORED]
    whole = sum(1 for fix in authored.values() if NAME in fix and QUEST_LEVEL in fix)
    if whole < QUESTIEDB_LEAST:
        sys.exit("QuestieDB's Forever fixes hold %d whole quests, not the %d+ they had: its files changed shape, so"
                 " questiedb_layers() needs a look before the list can be built" % (whole, QUESTIEDB_LEAST))
    return static, dynamic, unread


def positions(value):
    """A Lua list read as data ({ position: value }, maybe with holes) as a Python list of its values."""
    if isinstance(value, dict):
        return [value[key] for key in sorted(value) if isinstance(key, int)]
    return [] if value is None else [value]


def fixed(field, current, how, value):
    """A field's value after one fix: set (how 0), added to (ADD: values it hasn't got join the end) or taken from
    (REMOVE). A giver's or ender's field adds and takes kind by kind (creatures, objects, items)."""
    if how == 0:
        return value
    if field in NESTED:
        out = dict(current) if isinstance(current, dict) else {}
        for kind, ids in value.items():
            out[kind] = fixed(None, out.get(kind), how, ids)
        return out
    have, change = positions(current), positions(value)
    if how == ADD:
        have = have + [x for x in change if x not in have]
    else:
        have = [x for x in have if x not in change]
    return {i: x for i, x in enumerate(have, 1)}


def apply_fixes(rows, fixes):
    """Lays one corrections table over the rows it names ({ quest: { field: value } }); quests not in rows are
    left alone."""
    for qid, fix in fixes.items():
        row = rows.get(qid)
        if row is None:
            continue
        for key, value in fix.items():
            field, how = key % ADD, key - key % ADD
            if how == 0 and value == {}:
                row.pop(field, None)  # QuestieDB's way to delete a field, whatever its kind
            else:
                row[field] = fixed(field, row.get(field), how, value)


def questiedb_raw(wanted):
    """QuestieDB's raw Forever rows for the quests in wanted ({ quest: { field: value } }), read as data (each row is
    parsed, never run). A row that isn't plain data is left out, and the quest starts empty as before."""
    lines = re.findall(r"^\[(\d+)\] = (\{.*\}),$", open(QUESTIEDB_RAW, encoding="utf-8").read(), re.M)
    if len(lines) < QUESTIEDB_RAW_LEAST:
        sys.exit("QuestieDB's raw Forever quests hold %d rows, not the %d+ they had: the file changed shape, so"
                 " questiedb_raw() needs a look" % (len(lines), QUESTIEDB_RAW_LEAST))
    rows = {}
    for qid, body in lines:
        qid = int(qid)
        if qid not in wanted:
            continue
        try:
            rows[qid] = lua_data(lua_ast.parse("return " + body).body.body[0].values[0], {})
        except (NotData, lua_ast.SyntaxException) as e:
            print("QuestieDB's raw row for quest %d isn't plain data (%s): left out" % (qid, e))
    return rows


def from_lua(value):
    if lupa.lua_type(value) == "table":
        return {key: from_lua(inner) for key, inner in value.items()}
    return value


def questiedb_overlay(lua, zquest, zquest_horde, completist_quests):
    """Zquest's quests (the Alliance view) and its Horde view's differences, with QuestieDB's Forever corrections laid
    over them as QuestieDB lays them over its own raw data: each static table in order, over both views, then each
    side's own tables over that side's view (they outrank the rest). A field no correction touches keeps Zquest's
    value. Quests Zquest hasn't got start from QuestieDB's raw Forever row (if it has one) and join where the layers
    make them whole (a name and a quest level) and every field of theirs could be read: Quest Completist's quests
    (completist_quests) among them
    would otherwise come with only Completist's few fields (one prerequisite, no givers). The build's own checks
    (on Forever, not repeatable, a zone) still decide whether a quest is listed. Returns lupa tables in Zquest's
    shapes ({ quest: row }, { quest: { field: Horde value or false } }) and how many quests joined each way."""
    static, dynamic, unread = questiedb_layers()
    rows = {qid: from_lua(row) for qid, row in zquest.items()}
    horde = {}
    for qid, fix in zquest_horde.items():
        if qid in rows:
            view = dict(rows[qid])
            for field, value in fix.items():
                if value is False:
                    view.pop(field, None)
                else:
                    view[field] = from_lua(value)
            horde[qid] = view
    zquest_ids = set(rows)
    joining = set(completist_quests) - zquest_ids
    for _, fixes in static:
        joining |= set(fixes) - zquest_ids
    raw = questiedb_raw(joining)
    for qid in joining:
        rows[qid] = raw.get(qid, {})
    print("QuestieDB raw Forever rows for %d of the %d quests Zquest hasn't got" % (len(raw), len(joining)))
    for path, fixes in static:
        apply_fixes(rows, fixes)
        apply_fixes(horde, fixes)
        touched = sum(1 for qid in fixes if qid in zquest_ids)
        print("QuestieDB %s: fixes for %d quests, %d of them on Zquest's list" % (path, len(fixes), touched))
    unreadable = set().union(*(set(qids) for qids in unread.values()))
    for qid in joining:
        if not (rows[qid].get(NAME) and rows[qid].get(QUEST_LEVEL)) or qid in unreadable:
            del rows[qid]  # not whole (a Completist quest stays Completist's), or a field of it unread
    joined = set(rows) - zquest_ids
    added = sorted(joined - set(completist_quests))
    taken = sorted(joined & set(completist_quests))
    # A view of its own for every quest a side-only table names, before either side's tables go on: an Alliance-only
    # fix mustn't reach the Horde through the rows the Horde view would otherwise share.
    for side in ("Horde", "Alliance"):
        for fixes in dynamic[side]:
            for qid in fixes:
                if qid in rows and qid not in horde:
                    horde[qid] = dict(rows[qid])
    for fixes in dynamic["Horde"]:
        apply_fixes(horde, fixes)
    for fixes in dynamic["Alliance"]:
        apply_fixes(rows, fixes)
    for qid, fix in OWN_FIXES.items():
        if qid not in rows:
            print("own fix for quest %d: not on the list any more" % qid)
        elif all(rows[qid].get(key % ADD) == value for key, value in fix.items()):
            print("own fix for quest %d: the sources have it now, so OWN_FIXES needn't" % qid)
    apply_fixes(rows, OWN_FIXES)
    apply_fixes(horde, OWN_FIXES)
    horde_fix = {}
    for qid, view in horde.items():
        base = rows[qid]
        diff = {field: view.get(field, False) for field in set(view) | set(base) if view.get(field) != base.get(field)}
        diff = {field: (False if value is None else value) for field, value in diff.items()}
        if diff:
            horde_fix[qid] = diff
    missed = {path: sorted(qids) for path, qids in unread.items() if qids}
    if missed:
        print("QuestieDB fields not read (a name or expression this doesn't know; Zquest's value kept, a quest"
              " Zquest hasn't got left out):", {path: "%d quests, %s" % (len(qids), qids[:8])
                                                for path, qids in missed.items()})
    return (lua.table_from(rows, recursive=True), lua.table_from(horde_fix, recursive=True), added, taken,
            questiedb_reputation(static, dynamic))


def top_level_field(body, field):
    """The source text of a raw row's field (1-based) when it holds a table, else None: the row's commas counted
    outside its strings and inner tables, so only that one field is parsed."""
    depth, start, number, quoted, i = 0, None, 1, None, 0
    while i < len(body):
        char = body[i]
        if quoted:
            if char == "\\":
                i += 1
            elif char == quoted:
                quoted = None
        elif char in "\"'":
            quoted = char
        elif char == "{":
            depth += 1
            if depth == 2 and number == field:
                start = i
        elif char == "}":
            depth -= 1
            if depth == 1 and start is not None:
                return body[start:i + 1]
        elif char == "," and depth == 1:
            number += 1
            if number > field:
                return None
        i += 1
    return None


def questiedb_reputation(static, dynamic):
    """Each quest's reputation rewards as QuestieDB has them on Forever, for the Alliance and for the Horde
    ({ quest: { position: { 1: faction, 2: amount } } }): its raw Forever row's, then every correction to that field in
    the order QuestieDB lays them. Not Zquest's values: they aren't Forever's (Seek Redemption! 200 against 500)."""
    rows = {}
    for qid, body in re.findall(r"^\[(\d+)\] = (\{.*\}),$", open(QUESTIEDB_RAW, encoding="utf-8").read(), re.M):
        text = top_level_field(body, REP_REWARD)
        if text:
            rows[int(qid)] = {REP_REWARD: lua_data(lua_ast.parse("return " + text).body.body[0].values[0], {})}

    def rep_only(fixes):
        out = {}
        for qid, fix in fixes.items():
            kept = {key: value for key, value in fix.items() if key % ADD == REP_REWARD}
            if kept:
                out[qid] = kept
        return out
    for _, fixes in static:
        fixes = rep_only(fixes)
        for qid in fixes:
            rows.setdefault(qid, {})
        apply_fixes(rows, fixes)
    horde = {qid: dict(row) for qid, row in rows.items()}
    for side, view in (("Alliance", rows), ("Horde", horde)):
        for fixes in dynamic[side]:
            fixes = rep_only(fixes)
            for qid in fixes:
                view.setdefault(qid, {})
            apply_fixes(view, fixes)
    return ({qid: row.get(REP_REWARD) for qid, row in rows.items()},
            {qid: row.get(REP_REWARD) for qid, row in horde.items()})


def reputation_gains(listed, reputation):
    """{ quest: ((faction, amount), ...) } for the listed quests that raise a reputation (losses are left out: the
    filter is for gaining standing)."""
    gains = {}
    for qid in sorted(listed):
        pairs = tuple((int(pair[1]), int(pair[2])) for pair in positions(reputation.get(qid)) if int(pair[2]) > 0)
        if pairs:
            gains[qid] = pairs
    return gains


def reputation_lines(rows, reputation):
    """Data.lua's rep, repHorde and repNames lines: the Alliance's gains by faction ("quest:amount,..."), the Horde's
    whole gains for each quest where they differ ("faction:amount,...", "" for none), and every faction's name."""
    alliance, horde = reputation_gains(rows, reputation[0]), reputation_gains(rows, reputation[1])
    by_faction = {}
    for qid, pairs in alliance.items():
        for faction, amount in pairs:
            by_faction.setdefault(faction, []).append("%d:%d" % (qid, amount))
    differ = sorted(qid for qid in set(alliance) | set(horde) if alliance.get(qid) != horde.get(qid))
    factions = set(by_faction) | {faction for qid in differ for faction, _ in horde.get(qid, ())}
    table = wago_csv("Faction")
    names = {int(row["ID"]): row["Name_lang"] for row in table}
    sides = faction_sides(table)
    print("reputation: %d factions, %d quests; the Horde's differ on %d" % (len(factions), len(alliance), len(differ)))
    return [
        "rep = {" + ",".join("[%d]=%s" % (faction, lua_string(",".join(by_faction[faction])))
                             for faction in sorted(by_faction)) + "},",
        "repHorde = {" + ",".join("[%d]=%s" % (qid, lua_string(",".join("%d:%d" % pair for pair in horde.get(qid, ()))))
                                  for qid in differ) + "},",
        "repNames = {" + ",".join("[%d]=%s" % (faction, lua_string(names.get(faction, "Faction %d" % faction)))
                                  for faction in sorted(factions)) + "},",
        "repSides = {" + ",".join("[%d]=%d" % (faction, sides[faction]) for faction in sorted(factions)
                                  if faction in sides) + "},",
    ]


def faction_sides(table):
    """{ faction: 1 (only the Alliance can raise it) or 2 (only the Horde) } from the game's Faction table: the
    other side's races start it at Hated for good (ReputationBase -42000). QuestieDB credits some neutral quests to
    both sides' cities (Luck Be With You, Orgrimmar too)."""
    sides = {}
    for row in table:
        for i in range(4):
            if row.get("ReputationBase_%d" % i) != "-42000":
                continue
            races = int(row.get("ReputationRaceMasks%d_0" % i) or 0) & 0xFFFFFFFF
            if races & ALLIANCE_CLASSIC:
                sides[int(row["ID"])] = 2
            elif races & HORDE_CLASSIC:
                sides[int(row["ID"])] = 1
    return sides


def seq(value):
    if value is None:
        return []
    return [value[i] for i in range(1, len(value) + 1) if value[i] is not None]


def lua_string(text):
    out = text.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")
    return '"' + out + '"'


def lua_value(value):
    if value is None:
        return "nil"
    if value is False:
        return "false"
    if value is True:
        return "true"
    if isinstance(value, str):
        return lua_string(value)
    if isinstance(value, (list, tuple)):
        return "{" + ",".join(lua_value(v) for v in value) + "}"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else ("%.1f" % value)
    return str(value)


class Zones:
    def __init__(self, casc):
        self.areas, _ = db2.read(casc.read_fdid(AREA_TABLE), string_fields=(0, 1))
        self.instance = {}
        # A zone's name decides its group when areas disagree: Blackrock Depths' outdoor entrance is
        # on the Eastern Kingdoms map but its quests belong with the dungeon; a stray Ashenvale area on
        # some other map belongs with Kalimdor's. Dungeon and raid names are their maps' own names (an
        # instance map can hold an area called Westfall).
        self.instance_names, self.continent_names = {}, {}
        for row in csv.DictReader(open(os.path.join(HERE, "wago_classic", "Map.csv"), encoding="utf-8")):
            kind = int(row["InstanceType"] or 0)
            self.instance[int(row["ID"])] = kind
            if kind in (1, 2):
                self.instance_names[row["MapName_lang"]] = DUNGEONS if kind == 1 else RAIDS
        self.list, self.index = [], {}  # list: [name, group, uiMapID]
        self.area_to_map = {}
        for row in self.areas.values():
            if not row[3] and row[2] in (0, 1) and row[1] not in self.instance_names:
                self.continent_names[row[1]] = EK if row[2] == 0 else KALIMDOR

    def top(self, area):
        seen = set()
        while area in self.areas and self.areas[area][3] and self.areas[area][3] in self.areas and area not in seen:
            seen.add(area)
            area = self.areas[area][3]
        return area

    def of(self, sort):
        """The zone index for a quest's zoneOrSort, or None when Lorebound doesn't count it."""
        if not sort:
            return None
        ui_map = None
        if sort < 0:
            sort = -sort
            if sort in SEASONAL:
                return None
            if sort in CLASS_SORTS:
                name, group = CLASS_SORTS[sort], CLASS
            elif sort in PROFESSION_SORTS:
                name, group = PROFESSION_SORTS[sort], PROFESSIONS
            else:
                name, group = OTHER_SORTS.get(sort, "Other"), OTHER
        else:
            area = self.top(sort)
            row = self.areas.get(area)
            if not row:
                return None
            name, continent = row[1], row[2]
            if continent == 0:
                group = EK
            elif continent == 1:
                group = KALIMDOR
            else:
                kind = self.instance.get(continent, 0)
                group = DUNGEONS if kind == 1 else RAIDS if kind == 2 else PVP if kind in (3, 4) else OTHER
            if name in self.instance_names:
                group = self.instance_names[name]
            elif group == OTHER and name in self.continent_names:
                group = self.continent_names[name]
            if name in RENAMED:
                name, group = RENAMED[name]
            ui_map = self.area_to_map.get(area) or self.area_to_map.get(sort)
        key = (name, group)
        if key not in self.index:
            self.list.append([name, group, ui_map])
            self.index[key] = len(self.list)
        elif ui_map and not self.list[self.index[key] - 1][2]:
            self.list[self.index[key] - 1][2] = ui_map
        return self.index[key]


EJ_PREFIX = "interface/encounterjournal/ui-ej-background-"
# Where the journal's name differs from the zone's; a zone outside Dungeons and Raids listed here gets its painting
# too (Blackrock Mountain has no map of its own).
EJ_NAMES = {"Ahn'Qiraj": "templeofahnqiraj", "Blackrock Mountain": "blackrockdepths"}
SCREEN_DIR = os.path.join(HERE, "..", "Lorebound_Data", "Media")  # Forever dungeons' paintings, packaged
SCREEN_PATH = r"Interface\AddOns\Lorebound_Data\Media\Screen%d"
SCREEN_SIZE = (512, 256)
# Zones with no map of their own, painted with the game's art instead: { file ID, width, height, top row, rows }
# (the shape it's shown at; Classic's loading screens are 512 x 512 files the game stretches to 4:3).
TALENT_ART = {"Warrior": 136983, "Paladin": 136918, "Hunter": 136890, "Rogue": 136942, "Priest": 136930,
              "Shaman": 136950, "Mage": 136902, "Warlock": 136967, "Druid": 136878}  # talentframe/<tree>-topleft
ZONE_ART = {name: [fid, 256, 256, 0, 256, fid] for name, fid in TALENT_ART.items()}
ZONE_ART["Deeprun Tram"] = [131834, 683, 512, 0, 512, 131834]  # glues/loadingscreens/loadscreendeepruntram


def blp_bytes(raw):
    """A BLP texture as a Pillow image (Pillow can't read the uncompressed BGRA kind)."""
    if raw[8] == 3:
        width, height = struct.unpack_from("<II", raw, 12)
        offset = struct.unpack_from("<I", raw, 20)[0]
        return Image.frombytes("RGBA", (width, height), raw[offset:offset + width * height * 4], "raw", "BGRA")
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def painted_rows(image):
    """The rows a loading screen's painting fills: the grey letterbox bands above and below are flat."""
    spread = np.asarray(image.convert("L"), dtype=float).std(axis=1)
    rows = np.where(spread > 8)[0]
    return (int(rows.min()), int(rows.max()) + 1) if len(rows) else (0, image.height)


def packaged_screen(casc, fid):
    """A loading screen's painting packaged with Lorebound_Data (Media/Screen<fid>.tga, 512 x 256, the painting
    in its top rows), since a client without the content's key holds it encrypted and would show nothing.
    Returns the zone's painting entry: { texture path, file width and height, painting's top row and height,
    the game's file ID (for the site's copy) }."""
    image = blp_bytes(casc.read_fdid(fid)).convert("RGB")
    top, bottom = painted_rows(image)
    band = image.crop((0, top, image.width, bottom))
    height = round(SCREEN_SIZE[0] * band.height / band.width)
    page = Image.new("RGB", SCREEN_SIZE)
    page.paste(band.resize((SCREEN_SIZE[0], height), Image.LANCZOS), (0, 0))
    os.makedirs(SCREEN_DIR, exist_ok=True)
    page.save(os.path.join(SCREEN_DIR, "Screen%d.tga" % fid), compression="tga_rle")  # Pillow's BLPs show green
    return [SCREEN_PATH % fid, SCREEN_SIZE[0], SCREEN_SIZE[1], 0, height, fid]


def journal_art(casc, zone_rows):
    """Each dungeon's and raid's painting, by zone row: the dungeon journal's (a file ID; it fills 394 x 425 of
    its file), else, for Forever's new dungeons, its loading screen's painting, packaged (packaged_screen), found through the game's Map and LoadingScreens tables."""
    files = {path[len(EJ_PREFIX):-4]: fid for path, fid in casc.paths().items()
             if path.startswith(EJ_PREFIX) and path.endswith(".blp")}
    plain = lambda name: "".join(ch for ch in name.lower() if ch.isalnum()).removeprefix("the")
    screens = {row["ID"]: row for row in wago_csv("LoadingScreens")}
    screen_of = {}
    for map_row in wago_csv("Map"):
        screen = screens.get(map_row["LoadingScreenID"])
        fid = screen and int(screen["MainImageFileDataID"] or 0)
        if fid and map_row["InstanceType"] in ("1", "2"):
            screen_of.setdefault(plain(map_row["MapName_lang"]), fid)
    found = 0
    for row in zone_rows:
        while len(row) < 4:
            row.append(None)
        if row[0] in ZONE_ART:
            row[3] = ZONE_ART[row[0]]
            found += 1
            continue
        if row[1] not in (DUNGEONS, RAIDS) and row[0] not in EJ_NAMES:
            continue
        token = EJ_NAMES.get(row[0]) or "".join(ch for ch in row[0].lower() if ch.isalnum())
        fid = files.get(token) or (token.startswith("the") and files.get(token[3:]))
        if fid and casc.read_fdid(fid):
            row[3] = fid
            found += 1
        elif plain(row[0]) in screen_of:
            fid = screen_of[plain(row[0])]
            row[3] = packaged_screen(casc, fid)
            found += 1
    return found


def reveal(casc):
    """{ uiMapArtID: [ (width, height, offsetX, offsetY, tile files row by row), ... ] }."""
    overlays, _ = db2.read(casc.read_fdid(WORLD_MAP_OVERLAY))
    tiles, _ = db2.read(casc.read_fdid(WORLD_MAP_OVERLAY_TILE))
    files = {}
    for row in tiles.values():
        tile_row, tile_col, layer, file_id, ref = row[0], row[1], row[2], row[3], row[-1]
        if layer == 0 and isinstance(ref, tuple):
            files.setdefault(ref[1], []).append((tile_row, tile_col, file_id))
    out = {}
    for oid, row in sorted(overlays.items()):
        art, width, height, x, y = row[1], row[2], row[3], row[4], row[5]
        parts = sorted(files.get(oid, []))
        if not parts or not width or not height:
            continue
        out.setdefault(art, []).append([width, height, x, y] + [file_id for _, _, file_id in parts])
    return out


VERIFIED = os.path.join(REPORTS, ".verified.json")
TEXT_FIELDS = {"d": "description", "o": "objective", "c": "completion", "p": "progress"}  # an LT1 line's field
QUEST_ID = re.compile(r"[1-9][0-9]{0,6}")  # ASCII digits only ("²".isdigit() is True)
# The game fills in $c (class) and $r (race) before the quest window shows the text, always in lower case, so a
# player's copy says "My time is short, druid, for..." where Classic has "$c". Where a lower-case class or race
# is how the reader is addressed, it was theirs, and the markup goes back in: after a comma ("Well done, young
# druid.") or opening a sentence ("druid, listen"). A race word before a comma is left alone ("demons, undead,
# and other monstrosities": "tauren" and "undead" are their own plurals). Measured on Classic's text, where every
# one is marked, this finds four classes in five and two races in three; the words it changes that Classic didn't
# mark are nearly all in class quests ("Greetings, warrior."), where the reader's class is that word anyway.
CLASS_WORDS = "warrior|paladin|hunter|rogue|priest|shaman|mage|warlock|druid"
RACE_WORDS = "human|dwarf|night elf|gnome|orc|undead|tauren|troll|skyborne"
ADDRESS_WORDS = ["young", "noble", "brave", "mighty", "great", "fellow", "dear", "my", "little"]
ADDRESSED = [rule for words, mark, after in ((CLASS_WORDS, "$c", "[.,!?;:]"), (RACE_WORDS, "$r", "[.!?;:]"))
             for rule in (
    (re.compile(r"(, (?:(?:%s) )?)(?:%s)(?=%s)" % ("|".join(ADDRESS_WORDS), words, after)), r"\1" + mark),
    (re.compile(r"((?:^|\$B|[.!?] +)\"?(?:(?:%s) )?)(?:%s)(?=, )"
                % ("|".join(w.capitalize() for w in ADDRESS_WORDS), words)), r"\1" + mark))]


def readers_markup(text):
    for pattern, by in ADDRESSED:
        text = pattern.sub(by, text)
    return text


REWARD_ITEMS = re.compile(r"([1-9][0-9]{0,6}:[1-9][0-9]{0,3}(,[1-9][0-9]{0,6}:[1-9][0-9]{0,3}){0,9})?")


def gear_rewards():
    """OneForAll's gear rewards by quest ({ quest: [(item, name)] }): only the gear a quest can give, not whether it's
    a choice or what else comes with it, so it's used only where nothing better is known."""
    found = {}
    if not os.path.exists(ONE_FOR_ALL):
        return found
    for line in open(ONE_FOR_ALL, encoding="utf-8"):
        match = re.fullmatch(r"([0-9]+),[0-9]+,([0-9/]+),(.+)", line.strip())
        if match:
            for qid in match.group(2).split("/"):
                found.setdefault(int(qid), []).append((int(match.group(1)), match.group(3)))
    return found


def journal_extras(quest):
    """What ForeverDungeonJournal says of a quest beyond the list: its rewards (items, either-or when rewardChoice;
    money, reputation by faction name and XP read from its reward text and summary), its note, and where it's picked
    up and handed in, described ("inside the dungeon, near the sewer entrance")."""
    def listed(found):  # { { item, name, quality, count }, ... } as (item, name, quality, count)
        return [(found[i][1], found[i][2], found[i][3], found[i][4] or 1) for i in range(1, (len(found) if found else 0) + 1)
                if found[i] and isinstance(found[i][1], int)]
    items, extra = listed(quest.rewardItems), listed(quest.additionalRewardItems)
    money, xp, rep = 0, 0, {}
    for line in "\n".join(text for text in (quest.rewards, quest.rewardSummary) if text).split("\n"):
        for piece in (part.strip() for part in line.split("\u2022")):
            if re.fullmatch(r"[0-9,]+ XP", piece):
                xp = int(piece[:-3].replace(",", ""))
            elif re.fullmatch(r"([0-9]+g)? ?([0-9]+s)? ?([0-9]+c)?", piece) and piece:
                coins = dict((unit, int(amount)) for amount, unit in re.findall(r"([0-9]+)([gsc])", piece))
                money = coins.get("g", 0) * 10000 + coins.get("s", 0) * 100 + coins.get("c", 0)
            else:
                match = re.fullmatch(r"(.+?) \+([0-9]+)", piece)
                if match and not piece.startswith(("Choose:", "Also:")):
                    rep[match.group(1)] = int(match.group(2))
    return {"choice": bool(quest.rewardChoice), "items": items, "extra": extra, "money": money, "xp": xp,
            "rep": [[name, value] for name, value in rep.items()], "note": quest.note or None,
            "pickup": quest.pickup or None, "turnin": quest.turnin or None}


def reward_line(parts):
    """An LR1 line's rewards ("LR1^quest^choose^items^money", choose and items as item:count,item:count), or None
    when it doesn't read or holds nothing."""
    _, _, choose, items, money = parts
    if not (REWARD_ITEMS.fullmatch(choose) and REWARD_ITEMS.fullmatch(items) and re.fullmatch(r"[0-9]{0,9}", money)):
        return None
    def read(text):
        return [[int(item), int(count)] for item, count in (pair.split(":") for pair in text.split(",") if pair)]
    found = {"choose": read(choose), "items": read(items), "money": int(money or 0)}
    return found if found["choose"] or found["items"] or found["money"] else None


def report_order(name):
    """Report files oldest first (issue-9 before issue-10), so a later report's text wins."""
    number = "".join(ch for ch in name if ch.isdigit())
    return (int(number) if number else 0, name)
WOWHEAD_TOOLTIP = "https://nether.wowhead.com/forever/tooltip/quest/%d"


def same_name(a, b):
    def norm(text):
        return "".join(ch for ch in (text or "").lower() if ch.isalnum())
    return norm(a) == norm(b) and norm(a) != ""


def wowhead_names(ids):
    """{quest: Wowhead's name or None}, from the cache, else one gentle lookup each."""
    cache = json.load(open(VERIFIED, encoding="utf-8")) if os.path.exists(VERIFIED) else {}
    for qid in ids:
        if str(qid) in cache:
            continue
        name = None
        try:
            req = urllib.request.Request(WOWHEAD_TOOLTIP % qid, headers=AGENT)
            with urllib.request.urlopen(req, timeout=20) as res:
                name = json.loads(res.read().decode("utf-8")).get("name")
        except Exception as error:  # not found, or Wowhead unreachable: left unconfirmed
            print("  wowhead: quest %d: %s" % (qid, error))
        cache[str(qid)] = name
        time.sleep(0.6)
    os.makedirs(REPORTS, exist_ok=True)
    with open(VERIFIED, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=0, sort_keys=True)
    return {qid: cache.get(str(qid)) for qid in ids}


# The quest pages' text, in three load-on-demand parts by the quest's group, so a page loads only its third.
TEXT_PARTS = {EK: "Lorebound_Text_EasternKingdoms", KALIMDOR: "Lorebound_Text_Kalimdor"}
TEXT_REST = "Lorebound_Text"  # dungeons, raids, class, professions, PvP and the rest


def text_parts(rows, zone_rows, horde):
    """{ quest: the text parts that hold its page }: its zone's group's, and the Horde view's too when that differs."""
    out = {}
    for qid, row in rows.items():
        seen = {row[I["zone"]], horde.get(qid, {}).get(I["zone"] + 1) or row[I["zone"]]}
        out[qid] = {TEXT_PARTS.get(zone_rows[zone - 1][1], TEXT_REST) for zone in seen}
    return out


def write_text(pages, part_of):
    """The journal's quest pages, the same as the site's (lore_pages), in the parts text_parts names:
    <part>/Text.lua adds LoreboundText[id] = the page as Lua source, made into a table only when that page is shown
    (Core.lua's ns.QuestText), so only the strings stay in memory. The page: { o = Forever's objective,
    n = { { what, count } }, d, p, c = description, progress and completion text (Classic's, only where Forever's
    objective matches Classic's or isn't checked yet; k is true once checked; s is true when it's players' text from
    Forever instead), nt = a note, ws and we = where it's picked up and handed in (ForeverDungeonJournal's), r = {
    xp, so = some of them (gear only, choice or not unknown), ch = choose one, it = receive
    ({ item, count, name, quality, icon }), m = money, rep = { { faction ID or name, value } }, sp = a spell },
    sd = where a quest-starting item comes from: { i = item ID, by = { { label, { names }, how many } }, m = uiMap,
    at = { x, y, x, y, ... } spawns of what has it } }."""
    def text(paragraphs):
        return BLANK_LINE.join(paragraphs) if paragraphs else None
    parts = {name: [] for name in list(TEXT_PARTS.values()) + [TEXT_REST]}
    for qid in sorted(pages):
        page = pages[qid]
        entry = {}
        if page["same"] is not None and page["objective"]:
            entry["o"] = text(page["objective"])
        if page["needs"]:
            entry["n"] = page["needs"]
        words = page.get("text") or {}
        for key, field in (("d", "description"), ("p", "progress"), ("c", "completion")):
            if words.get(field):
                entry[key] = text(words[field])
        rewards = page.get("rewards")
        if rewards:
            entry["r"] = {k: v for k, v in (("ch", rewards["choose"]), ("it", rewards["items"]), ("m", rewards["money"]),
                                             ("rep", rewards["rep"]), ("sp", rewards["spell"]), ("xp", rewards.get("xp")),
                                             ("so", rewards.get("some")))
                          if v}
        for key, field in (("nt", "note"), ("ws", "pickup"), ("we", "turnin")):
            if page.get(field):
                entry[key] = page[field]
        drops = page.get("drops")
        if drops:
            entry["sd"] = {k: v for k, v in (("i", drops["item"]), ("by", drops["by"]), ("m", drops["map"]),
                                             ("at", [c for point in drops["at"] or [] for c in point])) if v}
        if not entry:
            continue
        entry["k"] = page["same"] is True
        if page.get("shared"):
            entry["s"] = True  # Forever's own text, as players read it
        fields = []
        for key, value in entry.items():
            if isinstance(value, dict):
                value_text = "{" + ",".join("%s=%s" % (k, lua_value(v)) for k, v in value.items()) + "}"
            else:
                value_text = lua_value(value)
            fields.append("%s=%s" % (key, value_text))
        source = "{%s}" % ",".join(fields)
        level = "="
        while "]" + level + "]" in source:
            level += "="
        for name in part_of[qid]:
            parts[name].append("[%d]=[%s[%s]%s]," % (qid, level, source, level))
    for name, entries in parts.items():
        path = os.path.join(HERE, "..", name, "Text.lua")
        lines = ["-- Generated by tools/make_lore.py (lore_pages.py: Wowhead's tooltips for Forever's objectives, CMaNGOS's",
                 "-- classic-db (GPL-3.0) for the text and rewards). Each page is Lua source, read when it's shown.",
                 "-- Don't edit by hand.",
                 "local pages = {"] + entries + ["}",
                 "LoreboundText = LoreboundText or {} -- every part adds its pages; Core.lua takes them",
                 "for id, source in pairs(pages) do LoreboundText[id] = source end"]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline=NEWLINE) as f:
            f.write(NEWLINE.join(lines) + NEWLINE)
        print("quest pages in %s: %d quests, %d KB" % (name, len(entries), os.path.getsize(path) // 1024))


def chain_field(qid, chain_of):
    """A quest's chain field: [its first quest, this one's step, steps in all], or None (a branch off a chain
    stands alone)."""
    chain = chain_of.get(qid)
    return [chain[0], chain.index(qid) + 1, len(chain)] if chain and qid in chain else None


def write_site_data(version, rows, zone_rows, horde, chain_of):
    """The site's quest list (data/quests-<version>.json) and pointer (data/latest.json). Each version's file
    stays, so a progress code made with an older Lorebound still reads against its own quest order. Zones
    carry their map and journal painting (make_lore_site_art.py draws them); horde holds the Horde view's
    differences by the site's field numbers (null: none for the Horde)."""
    os.makedirs(SITE_DATA, exist_ok=True)
    fields = ["zone", "level", "minLevel", "name", "objective", "starter", "starterKind", "races", "classes",
              "needsAll", "needsAny", "breadcrumbFor", "faction", "finisher", "map", "x", "y", "exclusiveTo",
              "minRep", "starterFrom", "chain"]
    quests = {}
    for qid in sorted(rows):
        row = rows[qid]
        entry = [row[I[field]] for field in fields[:-1]] + [chain_field(qid, chain_of)]
        while entry and entry[-1] is None:
            entry.pop()
        quests[qid] = entry
    site_horde = {}
    for qid, diff in sorted(horde.items()):
        changes = {fields.index(ROW[i - 1]): (None if v is False else v) for i, v in diff.items() if ROW[i - 1] in fields}
        if changes:
            site_horde[qid] = changes
    zones = [[z[0], z[1], z[2] if len(z) > 2 else None, z[3] if len(z) > 3 else None] for z in zone_rows]
    site = {"version": version, "groups": GROUPS, "zones": zones, "fields": fields, "ids": sorted(rows),
            "quests": quests, "horde": site_horde}
    name = "quests-%s.json" % version
    with open(os.path.join(SITE_DATA, name), "w", encoding="utf-8", newline="\n") as f:
        json.dump(site, f, separators=(",", ":"), ensure_ascii=False)
    with open(os.path.join(SITE_DATA, "latest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": version, "file": name}, f)
    print("site data", name, os.path.getsize(os.path.join(SITE_DATA, name)) // 1024, "KB")


def pull_reports():
    """Saves each open quest-report issue you've approved (labelled "approved" on GitHub, after reading it) as
    lore_reports/issue-<number>.txt; returns their numbers. Reports only pass the automatic checks (a real quest
    ID, Wowhead's name) after that; the details a player sends (zone, level, giver, place) are yours to judge."""
    out = subprocess.run(["gh", "issue", "list", "--repo", REPORT_REPO, "--label", "quest-report", "--label",
                          APPROVED, "--state", "open",
                          "--limit", "500", "--json", "number,body"], capture_output=True, text=True, check=True)
    issues = json.loads(out.stdout)
    os.makedirs(REPORTS, exist_ok=True)
    for issue in issues:
        # Split as the report page does (line feeds only): splitlines() would also break on U+2028 and the like.
        lines = [line.rstrip("\r") for line in issue["body"].split("\n")
                 if line.startswith(("LM1^", "LT1^", "LR1^", "LC1^"))]  # LC1: quest givers, for check_reports.py
        with open(os.path.join(REPORTS, "issue-%d.txt" % issue["number"]), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
    print("pulled", len(issues), "approved report issues from", REPORT_REPO)
    return [issue["number"] for issue in issues]


def close_reports(numbers):
    for number in numbers:
        path = os.path.join(REPORTS, "issue-%d.txt" % number)
        lines = open(path, encoding="utf-8").read().split("\n") if os.path.exists(path) else []
        if lines and all(line.startswith("LC1^") for line in lines if line.strip()):  # quest givers alone
            comment = ("Thank you. What quest givers told you is saved with Lorebound's reports, and each difference"
                       " is checked in game before the quest list changes.")
        else:
            comment = ("Thank you. This report is in Lorebound's data now and ships with its next version (a quest"
                       " that doesn't check out against the game's list and Wowhead waits for a look first).")
        subprocess.run(["gh", "issue", "close", str(number), "--repo", REPORT_REPO, "--comment", comment], check=True)
    print("closed", len(numbers), "report issues")


def pulled_numbers():
    """The issue numbers of the reports pulled into lore_reports (issue-<number>.txt)."""
    names = os.listdir(REPORTS) if os.path.isdir(REPORTS) else []
    return sorted(int(name[6:-4]) for name in names if re.fullmatch(r"issue-[0-9]+\.txt", name))


WOWHEAD_CACHE = os.path.join(HERE, "lore_sources", "wowhead_quests.json")  # lore_wowhead.py's
# Quests in the game's list that no one can finish: Forever's unfinished ones (Wowhead's objective still holds the
# game's unfilled "$1oa" count, or it has no objective at all and the sources had only a name) and the Collector's
# Edition gift ("Welcome!", hidden by Questie in the other starting zones). Left in, they would keep a zone's
# badge out of reach.
NOT_FINISHABLE = {92454}  # Welcome! (Zephras Isle's Collector's Edition gift)


def placeholders():
    found = set(NOT_FINISHABLE)
    if not os.path.exists(WOWHEAD_CACHE):
        return found
    with open(WOWHEAD_CACHE, encoding="utf-8") as f:
        cache = json.load(f)
    for qid, entry in cache.items():
        if not entry or not qid.isdigit():  # also its bookkeeping (_missing_at)
            continue
        objective = " ".join(entry.get("objective") or [])
        empty = not objective.strip() and not entry.get("needs")
        if re.search(r"\$\d", objective) or empty or "DISABLED" in (entry.get("name") or "").upper():
            found.add(int(qid))
    return found


def main():
    if "--close-pulled" in sys.argv:
        close_reports(pulled_numbers())
        return
    pulled = pull_reports() if "--pull" in sys.argv else []
    build()
    if pulled and "--close" in sys.argv:
        close_reports(pulled)


def build():
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    ns = lua.eval("{ Data = { Q = {}, N = {}, O = {}, I = {}, HordeFix = {} } }")
    for name in ("Quests", "Npcs1", "Npcs2", "Objects", "Items", "FactionFixes", "Zones"):
        run_addon_file(lua, os.path.join(ZQUEST, name + ".lua"), ns)
    data = ns.Data
    npcs, objects, items = data.N, data.O, data.I
    for (kind, spawner), spawns in OWN_SPAWNS.items():
        table, field = (npcs, NPC_SPAWNS) if kind == "N" else (objects, OBJECT_SPAWNS)
        row = table[spawner]
        if row is None:
            print("own spawns for %s %d: the sources haven't got it" % (kind, spawner))
            continue
        sources_say = row[field]
        if sources_say is not None:
            sources_say = {area: [[p[1], p[2]] for p in seq(places)] for area, places in sources_say.items()}
        if sources_say == spawns:
            print("own spawns for %s %d: the sources have them now, so OWN_SPAWNS needn't" % (kind, spawner))
        row[field] = lua.table_from({area: lua.table_from([lua.table_from(p) for p in places])
                                     for area, places in spawns.items()})
    completist = lua.eval("function(src) local env = {} ; assert(load(src, 'qc', 't', env))() ; return env end")(
        open(COMPLETIST, encoding="utf-8").read())
    # The quests Quest Completist's step below would add (Zquest hasn't got them; not holiday, profession or
    # repeatable ones): built from QuestieDB instead where it has the whole quest, for its links and givers.
    qc_unavailable = completist.qcUnavailableQuests or lua.eval("{}")
    completist_quests = {qid for qid, entry in completist.qcQuestDatabase.items()
                         if data.Q[qid] is None and qc_unavailable[qid] is None and entry[4] == 1
                         and completist.qcQuestHoliday[qid] is None and completist.qcQuestProfession[qid] is None}
    quests, horde_fix, added, taken, reputation = questiedb_overlay(lua, data.Q, data.HordeFix.Q or lua.eval("{}"),
                                                        completist_quests)
    print("quests from QuestieDB's Forever corrections that Zquest hasn't got", len(added),
          "and Quest Completist's quests built from QuestieDB", len(taken))

    lua.execute('''
        local modules = {}
        local function Module(_, name) modules[name] = modules[name] or {} return modules[name] end
        QuestieLoader = { CreateModule = Module, ImportModule = Module }
        local expansions = Module(nil, "Expansions")
        expansions.Era, expansions.Tbc, expansions.Wotlk, expansions.Cata, expansions.MoP, expansions.Current = 1, 2, 3, 4, 5, 1
        Questie = { IsForever = true, Debug = function() end, DEBUG_CRITICAL = 1 }
    ''')
    for path in CONTENT_PHASES:
        lua.execute(open(path, encoding="utf-8").read())
    phases = lua.eval('QuestieLoader:ImportModule("ContentPhases")')
    to_come = phases.BlacklistForeverQuestsByPhase(lua.eval("{}"), phases.activePhases.Forever)
    print("Questie's Forever content phase", phases.activePhases.Forever, "- quests of phases still to come:",
          len(list(to_come.keys())))
    lua.execute(open(BLACKLIST, encoding="utf-8").read())
    blacklist = lua.eval('QuestieLoader:ImportModule("QuestieQuestBlacklist"):Load()')
    blacklisted = {qid for qid, flag in blacklist.items() if flag is True}
    blacklisted |= placeholders()

    casc = GameFiles()  # the local client's files, or wago.tools's copy of Forever's newest build
    client, _ = db2.read(casc.read_fdid(QUEST_V2))
    zones = Zones(casc)

    def capital_side(giver_map, zone):
        """1 or 2 when a quest open to both sides can only be had in one side's capital: its giver stands
        there, or (no giver known) the quest itself is set there. The other side's guards attack on sight."""
        if giver_map is not None:
            return CAPITALS.get(giver_map)
        return CAPITALS.get(zones.list[zone - 1][2]) if zone else None
    for area, ui in (data.areaToMap or {}).items():
        if ui:
            zones.area_to_map[area] = ui

    def side(started):
        """1 Alliance or 2 Horde when every NPC that starts it is friendly to that side only, else None."""
        sides = set()
        for i in seq(started[1]) if started is not None else []:
            row = npcs[i]
            friendly = row[NPC_FRIENDLY] if row is not None else None
            sides.add(friendly if friendly in ("A", "H") else "both")
        if len(sides) != 1 or "both" in sides:
            return None
        return 1 if "A" in sides else 2

    def first_spot(spawns, home=None):
        """(uiMap, x, y) of the first spawn on a map we know (in its home zone first, when given), or Nones."""
        ordered = sorted(spawns.items()) if spawns is not None else []
        if home:
            ordered.sort(key=lambda spawn: zones.top(spawn[0]) != zones.top(home))
        for area, points in ordered:
            ui = zones.area_to_map.get(area)
            point = points and points[1]
            if ui and point is not None and point[1] and point[1] > 0:
                return (ui, round(point[1], 1), round(point[2], 1))
        return (None, None, None)

    def in_zones(areas):
        """' in A', ' in A and B' or ' in A, B and elsewhere' (most first), or '' when none is known."""
        counts = {}
        for area in areas:
            row = zones.areas.get(zones.top(area)) if area else None
            if row and row[1]:
                counts[row[1]] = counts.get(row[1], 0) + 1
        names = sorted(counts, key=lambda name: -counts[name])
        if len(names) > 2:
            return " in %s, %s and elsewhere" % tuple(names[:2])
        return " in " + " and ".join(names) if names else ""

    def shared_prefix(names):
        """The leading words two thirds of these names share (Rockjaw, Dark Iron), or None."""
        for words in (2, 1):
            counts = {}
            for name in names:
                if len(name.split()) > words:
                    prefix = " ".join(name.split()[:words])
                    counts[prefix] = counts.get(prefix, 0) + 1
            best = max(counts, key=counts.get, default=None)
            if best and counts[best] * 3 >= len(names) * 2:
                return best
        return None

    def named(names):
        names = list(dict.fromkeys(names))
        if len(names) <= 2:
            return " and ".join(names)
        return "%s, %s and %d more" % (names[0], names[1], len(names) - 2)

    def item_source(item):
        """Where a quest-starting item comes from ("Dropped by Rockjaw mobs in Dun Morogh"), a place to pin for it
        and, for its page, who has it ([[label, names, how many], ...]) and where they are ((uiMap, [[x, y], ...])):
        Nones when the export doesn't say."""
        def rows(table, ids):
            return [table[i] for i in seq(ids) if table[i] is not None and table[i][1]]
        droppers, chests, sellers = (rows(npcs, item[ITEM_NPC_DROPS]), rows(objects, item[ITEM_OBJECT_DROPS]),
                                     rows(npcs, item[ITEM_VENDORS]))
        holders = rows(items, item[ITEM_ITEM_DROPS])
        parts, spot, by, many = [], (None, None, None), [], False
        if droppers:
            names = list(dict.fromkeys(row[1] for row in droppers))
            prefix = len(names) > 2 and shared_prefix(names)
            many = len(names) > 12 and not prefix  # a world drop: no one place to send anyone
            who = prefix + " mobs" if prefix else "many mobs" if many else named(names)
            parts.append("dropped by " + who + in_zones(row[NPC_ZONE] for row in droppers))
            by.append(["Dropped by", names[:MAX_HOLDERS], len(names)])
            for row in droppers if not many else []:
                spot = first_spot(row[NPC_SPAWNS], row[NPC_ZONE])
                if spot[0] is not None:
                    break
        if chests:
            own = [row[1] for row in chests] == [item[1]]  # the item lies about as itself (Chen's Empty Keg)
            parts.append(("picked up" if own else "found in " + named(row[1] for row in chests))
                         + in_zones(row[OBJECT_ZONE] for row in chests))
            names = list(dict.fromkeys(row[1] for row in chests))
            by.append(["Lies on the ground" if own else "Found in", [] if own else names[:MAX_HOLDERS], len(names)])
            for row in chests if spot[0] is None else []:
                spot = first_spot(row[OBJECT_SPAWNS], row[OBJECT_ZONE])
                if spot[0] is not None:
                    break
        if sellers:
            parts.append("sold by " + named(row[1] for row in sellers) + in_zones(row[NPC_ZONE] for row in sellers))
            names = list(dict.fromkeys(row[1] for row in sellers))
            by.append(["Sold by", names[:MAX_HOLDERS], len(names)])
            for row in sellers if spot[0] is None else []:
                spot = first_spot(row[NPC_SPAWNS], row[NPC_ZONE])
                if spot[0] is not None:
                    break
        if holders:
            parts.append("found in " + named(row[1] for row in holders))
            names = list(dict.fromkeys(row[1] for row in holders))
            by.append(["Found in", names[:MAX_HOLDERS], len(names)])
        # Every spawn of what has it, on one zone map: the pinned spot's, else the one with the most. Not for a world
        # drop (dots in one zone would say it drops only there), nor on a continent's map (zone coordinates).
        found = {}
        for row, spawns in ([(row, row[NPC_SPAWNS]) for row in (droppers if not many else [])]
                            + [(row, row[OBJECT_SPAWNS]) for row in chests] + [(row, row[NPC_SPAWNS]) for row in sellers]):
            for area, places in (spawns.items() if spawns is not None else []):
                ui = zones.area_to_map.get(area)
                for place in (seq(places) if ui and ui not in CONTINENT_MAPS else []):
                    if place[1] and place[1] > 0:
                        found.setdefault(ui, {})[(round(place[1], 1), round(place[2], 1))] = True
        where = None
        if spot[0] in found and len(found[spot[0]]) > 1:
            # The pin goes in the middle of where it drops: the place nearest the middle of them all (a real spot,
            # never the empty space between two camps).
            points = list(found[spot[0]])
            mid_x, mid_y = sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)
            x, y = min(points, key=lambda p: ((p[0] - mid_x) ** 2 + (p[1] - mid_y) ** 2, p))
            spot = (spot[0], x, y)
        ui = spot[0] if spot[0] in found else max(found, key=lambda ui: len(found[ui]), default=None)
        if ui:
            points = list(found[ui])
            step = max(1, len(points) / MAX_DROP_SPOTS)
            where = (ui, [list(points[int(k * step)]) for k in range(min(len(points), MAX_DROP_SPOTS))])
        text = "; ".join(parts)
        return (text[:1].upper() + text[1:] or None), spot, by or None, where

    def item_drops(started):
        """A quest-starting item's page entry: { item, by, map, at } (item_source's), or None."""
        for i in seq(started[3]) if started is not None and not seq(started[1]) and not seq(started[2]) else []:
            row = items[i]
            if row is not None and row[1]:
                _, _, by, where = item_source(row)
                return {"item": i, "by": by, "map": where and where[0], "at": where and where[1]}
        return None

    def giver(started):
        """(name, kind, faction, map, x, y, from): kind None NPC, 2 object, 3 item; faction 1 A, 2 H; from: where
        an item comes from."""
        if started is None:
            return (None,) * 7
        for kind, table in ((1, npcs), (2, objects), (3, items)):
            for i in seq(started[kind]):
                row = table[i]
                if row is None or not row[1]:
                    continue
                faction = side(started)
                if kind == 3:
                    source, where, _, _ = item_source(row)
                    return (row[1], kind, faction) + where + (source,)
                where = first_spot(row[NPC_SPAWNS] if kind == 1 else row[OBJECT_SPAWNS])
                return (row[1], None if kind == 1 else kind, faction) + where + (None,)
        return (None,) * 7

    def giver_ids(started):
        """The creature IDs that give a quest (a number for one, a list for several, at most GIVER_IDS), for
        Lorebound to know the giver when it's near: None when an object or item starts it."""
        found = [i for i in seq(started[1]) if npcs[i] is not None and npcs[i][1]] if started is not None else []
        if not found:
            return None
        return found[0] if len(found) == 1 else found[:GIVER_IDS]

    def giver_spots(started, first, side_of):
        """The other places a quest's NPC givers stand ([[uiMap, x, y], ...]: one NPC in several places, or several
        NPCs giving it), past `first` (the row's own spot), for the world map's pins: None when there are none. Two
        places on one map count as two only SPOTS_APART apart (SPOTS_APART_SAME for one NPC's), and none is kept on
        the other side's capitals and starting zones for a quest only one side (side_of, 1 or 2) may take."""
        givers = [npc for npc in (seq(started[1]) if started is not None else [])
                  if npcs[npc] is not None and npcs[npc][1]]
        kept, out = [first + (givers[0] if givers else None,)], []  # (uiMap, x, y, the NPC standing there)

        def apart(here, other):
            gap = SPOTS_APART_SAME if other[3] == here[3] else SPOTS_APART
            return other[0] != here[0] or (other[1] - here[1]) ** 2 + (other[2] - here[2]) ** 2 >= gap ** 2

        for npc in givers:
            spawns = npcs[npc][NPC_SPAWNS]
            for area, places in sorted(spawns.items()) if spawns is not None else []:
                ui = zones.area_to_map.get(area)
                if not ui or ui in CONTINENT_MAPS or (side_of and SIDE_MAPS.get(ui, side_of) != side_of):
                    continue
                for place in seq(places):
                    if not (place[1] and place[1] > 0):
                        continue
                    here = (ui, round(place[1], 1), round(place[2], 1), npc)
                    if all(apart(here, other) for other in kept):
                        kept.append(here)
                        out.append(list(here[:3]))
        return out[:GIVER_SPOTS] or None

    def spots(field):
        """Where a quest's objectives are, for its page's map: { uiMap: [[x, y], ...] } from the spawns of its
        creatures and objects, and of what drops its items."""
        objectives = field(OBJECTIVES)
        points = {}
        if objectives is None:
            return points

        def add(spawns):
            for area, places in (spawns.items() if spawns is not None else []):
                ui = zones.area_to_map.get(area)
                bucket = points.setdefault(ui, []) if ui else None
                for place in (seq(places) if bucket is not None else []):
                    if len(bucket) < 60 and place[1] and place[1] > 0:
                        bucket.append([round(place[1], 1), round(place[2], 1)])

        def npc(i):
            row = npcs[i]
            if row is not None:
                add(row[NPC_SPAWNS])

        def obj(i):
            row = objects[i]
            if row is not None:
                add(row[OBJECT_SPAWNS])

        for entry in seq(objectives[1]):
            npc(entry[1])
        for entry in seq(objectives[2]):
            obj(entry[1])
        for entry in seq(objectives[3]):
            item = items[entry[1]]
            if item is not None:
                for i in seq(item[ITEM_NPC_DROPS])[:6]:
                    npc(i)
                for i in seq(item[ITEM_OBJECT_DROPS])[:6]:
                    obj(i)
        return {ui: found for ui, found in points.items() if found}

    def finisher(finished):
        if finished is None:
            return None
        for kind, table in ((1, npcs), (2, objects)):
            for i in seq(finished[kind]):
                row = table[i]
                if row is not None and row[1]:
                    return row[1]
        return None

    def make_row(field, zone):
        """Our row for a QuestieDB-style quest (q may be a dict of field overrides over a lupa row)."""
        objective = " ".join(text for text in seq(field(OBJ_TEXT)) if isinstance(text, str) and text).strip() or None
        name, kind, faction, ui, x, y, source = giver(field(STARTED_BY))
        row = [None] * len(ROW)
        row[I["zone"]] = zone
        row[I["level"]] = field(QUEST_LEVEL)
        row[I["minLevel"]] = field(REQ_LEVEL)
        row[I["name"]] = field(NAME)
        row[I["objective"]] = objective
        row[I["starter"]], row[I["starterKind"]], row[I["faction"]] = name, kind, faction
        row[I["map"]], row[I["x"]], row[I["y"]] = ui, x, y
        row[I["starterFrom"]] = source
        row[I["starterIDs"]] = giver_ids(field(STARTED_BY)) if ui is not None and kind is None else None
        row[I["races"]] = field(RACES) or None
        if row[I["races"]]:
            row[I["faction"]] = None  # the race mask says who may take it; a giver's side can contradict it
        elif row[I["faction"]] is None:
            row[I["faction"]] = capital_side(None if kind == 3 else ui, zone)  # an item's spot is a drop, not a giver
        row[I["classes"]] = field(CLASSES) or None
        races = row[I["races"]] or 0
        side_by_races = (1 if races & ALLIANCE_CLASSIC and not races & HORDE_CLASSIC else
                         2 if races & HORDE_CLASSIC and not races & ALLIANCE_CLASSIC else None)
        row[I["spots"]] = (giver_spots(field(STARTED_BY), (ui, x, y), row[I["faction"]] or side_by_races)
                           if ui is not None and kind is None else None)
        row[I["needsAll"]] = seq(field(PRE_GROUP)) or None
        row[I["needsAny"]] = seq(field(PRE_SINGLE)) or None
        row[I["exclusiveTo"]] = seq(field(EXCLUSIVE)) or None
        row[I["nextInChain"]] = field(NEXT_IN_CHAIN) or None
        row[I["breadcrumbFor"]] = field(BREADCRUMB_FOR) or None
        row[I["parent"]] = field(PARENT) or None
        row[I["skill"]] = seq(field(REQ_SKILL)) or None
        row[I["minRep"]] = seq(field(MIN_REP)) or None
        row[I["maxRep"]] = seq(field(MAX_REP)) or None
        row[I["maxLevel"]] = field(REQ_MAX_LEVEL) or None
        row[I["untilDone"]] = field(UNTIL_COMPLETED) or None
        row[I["startingWith"]] = field(STARTING_WITH) or None
        row[I["disabledBy"]] = field(DISABLED_BY) or None
        row[I["spell"]] = field(REQ_SPELL) or None  # below 0: only while you don't know the spell
        row[I["finisher"]] = finisher(field(FINISHED_BY))
        return row

    rows, horde = {}, {}
    extras = {}  # per quest, for its page on the site: where it is handed in, where its objectives are
    skip = set()  # quests left out on purpose: Lorebound mustn't learn them back in game
    unplaced = set()  # left out only for a zone the game's tables don't know (a new dungeon's, say)
    dropped = {"not on Forever": 0, "repeatable": 0, "seasonal or no zone": 0, "unused or blacklisted": 0,
               "holiday/profession (Completist)": 0}

    def unused(name):
        upper = (name or "").upper()
        return not name or name.startswith(("[", "<")) or "UNUSED" in upper or "DEPRECATED" in upper

    # A map's zone, for quests the export gives no zone (Forever's newest, like Smuggler's Paradise): the area that
    # map shows, as the quest list files its other quests.
    map_area = {}
    for area, ui in zones.area_to_map.items():
        if ui not in map_area or zones.top(area) == area:
            map_area[ui] = area

    def zone_of_map(ui):
        area = map_area.get(ui)
        return zones.of(area) if area else None

    def zone_for(field):
        """A quest's zone: its zoneOrSort's, but where its giver stands for an area filed under the wrong zone."""
        if field(ZONE_OR_SORT) in BY_GIVER_AREAS:
            started = giver(field(STARTED_BY))
            found = zone_of_map(started[3] if started[1] != 3 else None)
            if found:
                return found
        return zones.of(field(ZONE_OR_SORT))

    placed_by_giver = placed_by_completist = 0
    for qid, quest in quests.items():
        if qid not in client:
            dropped["not on Forever"] += 1
            if (quest[SPECIAL_FLAGS] or 0) & REPEATABLE:
                skip.add(qid)  # in case the game offers it after all
            continue
        if (quest[SPECIAL_FLAGS] or 0) & REPEATABLE:
            dropped["repeatable"] += 1
            skip.add(qid)
            continue
        if unused(quest[NAME]) or qid in blacklisted:
            dropped["unused or blacklisted"] += 1
            skip.add(qid)
            continue
        zone = zone_for(lambda field: quest[field])
        if zone is None and not quest[ZONE_OR_SORT]:
            # The export gives it no zone at all: Quest Completist's, the game's own zone for it (Praise, a level-58
            # breadcrumb to Mount Hyjal, is given in Redridge); else where its giver stands.
            # Only for a normal quest on Forever that isn't a holiday's or a profession's (as for its own quests below).
            listed = completist.qcQuestDatabase[qid]
            usable = (listed is not None and listed[4] == 1 and completist.qcQuestHoliday[qid] is None
                      and completist.qcQuestProfession[qid] is None
                      and (completist.qcUnavailableQuests is None or completist.qcUnavailableQuests[qid] is None))
            zone = zones.of(listed[3]) if usable else None
            placed_by_completist += zone is not None
            if zone is None:
                started = giver(quest[STARTED_BY])
                zone = zone_of_map((started[3] if started[1] != 3 else None) or giver(quest[FINISHED_BY])[3])
                placed_by_giver += zone is not None
        if zone is None:
            dropped["seasonal or no zone"] += 1
            skip.add(qid)
            if (quest[ZONE_OR_SORT] or 0) >= 0:
                unplaced.add(qid)  # no zone, or one the game doesn't know: the dungeon journal may
            continue
        row = make_row(lambda field: quest[field], zone)
        extras[qid] = {"end": giver(quest[FINISHED_BY])[3:6], "spots": spots(lambda field: quest[field]),
                       "drops": item_drops(quest[STARTED_BY])}  # for its page
        rows[qid] = row
        fix = horde_fix[qid]
        if fix is not None:
            overrides = {field: value for field, value in fix.items()}
            def horde_field(field, quest=quest, overrides=overrides):
                if field in overrides:
                    return overrides[field] if overrides[field] is not False else None
                return quest[field]
            horde_zone = zone_for(horde_field) or zone
            horde_row = make_row(horde_field, horde_zone)
            diff = {i + 1: (horde_row[i] if horde_row[i] is not None else False)
                    for i in range(len(ROW)) if horde_row[i] != row[i]}
            if diff:
                horde[qid] = diff

    # Dungeon quests filed under the zone outside (Uldaman's under the Badlands, Gnomeregan's under Dun
    # Morogh): moved to the dungeon when what you kill, use or loot for them is in it. Zquest's dungeon
    # rule, stricter: a creature or object counts only when every place it spawns is in that one dungeon,
    # and an item only when at least half of what drops it is (cloth and other world drops aren't).
    dungeon_zones = {}
    for area in (data.dungeons or {}).keys():
        dungeon_zones[area] = None  # made into a zone only when a quest moves there

    def dungeon_of_area(area):
        if area not in dungeon_zones:
            return None
        if dungeon_zones[area] is None:
            zone = zones.of(area)
            dungeon_zones[area] = zone if zone and zones.list[zone - 1][1] in (DUNGEONS, RAIDS) else False
        return dungeon_zones[area] or None

    def only_dungeon(areas):
        found = {dungeon_of_area(a) for a in areas}
        return found.pop() if len(found) == 1 and None not in found else None

    def npc_dungeon(nid):
        npc = npcs[nid]
        if npc is None:
            return None
        spawns = npc[NPC_SPAWNS]
        areas = list(spawns.keys()) if spawns is not None else []
        return only_dungeon(areas or ([npc[NPC_ZONE]] if npc[NPC_ZONE] else []))

    def object_dungeon(oid):
        obj = objects[oid]
        if obj is None:
            return None
        spawns = obj[OBJECT_SPAWNS]
        areas = list(spawns.keys()) if spawns is not None else []
        return only_dungeon(areas or ([obj[OBJECT_ZONE]] if obj[OBJECT_ZONE] else []))

    def item_dungeon(iid):
        item = items[iid]
        if item is None or item[ITEM_VENDORS]:  # sold by a vendor: not a dungeon item
            return None
        sources = [npc_dungeon(npc) for npc in seq(item[ITEM_NPC_DROPS])] + [object_dungeon(obj) for obj in seq(item[ITEM_OBJECT_DROPS])]
        for zone in {source for source in sources if source}:
            if sources.count(zone) * 2 >= len(sources):
                return zone
        return None

    journal = None
    if os.path.exists(JOURNAL):
        journal = lua.eval("{ Constants = setmetatable({}, { __index = function() return '' end }) }")
        lua.eval("function(src, ns) return assert(load(src))('ForeverDungeonJournal', ns) end")(
            open(JOURNAL, encoding="utf-8").read(), journal)
        journal = journal.DB

    moved = 0
    for qid, row in ([] if journal is not None else rows.items()):
        if zones.list[row[I["zone"]] - 1][1] not in (EK, KALIMDOR, OTHER):
            continue  # already a dungeon's, or a class's, profession's or battleground's
        objectives = quests[qid][OBJECTIVES]
        if objectives is None:
            continue
        target = None
        for kind, find in ((1, npc_dungeon), (2, object_dungeon), (3, item_dungeon)):
            for entry in seq(objectives[kind]):
                target = find(entry[1]) if entry is not None and not isinstance(entry, (int, float)) else None
                if target:
                    break
            if target:
                break
        if target:
            row[I["zone"]] = target
            if qid in horde and I["zone"] + 1 in horde[qid]:
                horde[qid][I["zone"] + 1] = target
            moved += 1
    print("dungeon quests moved from the zone outside to their dungeon", moved)
    print("quests the export gives no zone, placed by Quest Completist's zone", placed_by_completist,
          "and where their giver stands", placed_by_giver)

    # Quest Completist's quests that Zquest hasn't got.
    qc_db = completist.qcQuestDatabase
    holiday, profession = completist.qcQuestHoliday, completist.qcQuestProfession
    prereq, min_level = completist.qcQuestPrereq, completist.qcQuestMinLevel
    unavailable = completist.qcUnavailableQuests or lua.eval("{}")
    added = 0
    for qid, entry in qc_db.items():
        if qid in rows:
            continue
        if quests[qid] is not None:
            # Zquest has it but couldn't place it (no zone, no giver): Completist's zone, with Zquest's links.
            usable = (qid in client and unavailable[qid] is None and holiday[qid] is None and profession[qid] is None
                      and entry[4] == 1)
            zone = qid in unplaced and usable and zones.of(entry[3])
            if zone:
                rows[qid] = make_row(lambda field, zq=quests[qid]: zq[field], zone)
                skip.discard(qid)
                unplaced.discard(qid)
                added += 1
            continue
        if qid not in client or unavailable[qid] is not None:
            dropped["not on Forever"] += 1
            continue
        if holiday[qid] is not None:
            dropped["holiday/profession (Completist)"] += 1
            skip.add(qid)
            continue
        if profession[qid] is not None:  # no skill to check it by: learned in game if you do it
            dropped["holiday/profession (Completist)"] += 1
            continue
        name, level, sort, kind, faction, races, classes = (entry[i] for i in range(1, 8))
        if kind != 1:
            dropped["repeatable"] += 1
            skip.add(qid)
            continue
        if unused(name) or qid in blacklisted:
            dropped["unused or blacklisted"] += 1
            skip.add(qid)
            continue
        zone = zones.of(sort)
        if zone is None:
            dropped["seasonal or no zone"] += 1
            skip.add(qid)
            if (sort or 0) >= 0:
                unplaced.add(qid)  # the dungeon journal may know where it goes
            continue
        mask = None
        if races:
            mask = races % 256
            if races & COMPLETIST_NEW:
                if mask & ALLIANCE_CLASSIC:
                    mask += SKYBORNE_A
                if mask & HORDE_CLASSIC:
                    mask += SKYBORNE_H
                if mask == 0:  # Skyborne only
                    mask = SKYBORNE_A + SKYBORNE_H
        row = [None] * len(ROW)
        row[I["zone"]], row[I["level"]], row[I["name"]] = zone, level, name
        row[I["minLevel"]] = min_level[qid]
        row[I["races"]] = mask or None
        row[I["classes"]] = classes if classes and classes != 8191 else None
        row[I["faction"]] = faction if faction in (1, 2) else (None if mask else capital_side(None, zone))
        if prereq[qid]:
            row[I["needsAll"]] = [prereq[qid]]
        rows[qid] = row
        added += 1

    # Zquest leaves some quests' minimum level out (Forever's newest, most of Mount Hyjal's), and a few levels:
    # Quest Completist's, so a level-58 quest isn't offered at level 1. Where both have one, Zquest's stands.
    min_filled = level_filled = 0
    for qid, row in rows.items():
        if row[I["minLevel"]] is None and min_level[qid]:
            row[I["minLevel"]] = min_level[qid]
            min_filled += 1
        if row[I["level"]] is None and qc_db[qid] is not None and qc_db[qid][2]:
            row[I["level"]] = qc_db[qid][2]
            level_filled += 1
    print("from Quest Completist: minimum levels", min_filled, "levels", level_filled)

    # ForeverDungeonJournal: its dungeons' quests go on their dungeon's page (wings on their dungeon's),
    # and the ones the others haven't got are added from it.
    def journal_zone(name):
        base = name if name.startswith("Excavation Site") else name.split(":")[0]
        base = base.replace("Lower ", "").replace("Upper ", "").strip()
        wanted = {base.lower(), ("the " + base).lower(), base.lower().replace("the ", "", 1)}
        for i, zone_row in enumerate(zones.list, 1):
            if zone_row[0].lower() in wanted:
                if zone_row[1] == OTHER:
                    zone_row[1] = DUNGEONS  # a dungeon the zone list didn't know as one (Forever's new ones)
                return i
        ui_map = None
        for area, dungeon in (data.dungeons or {}).items():
            title = (dungeon[1] or "").lower()
            if title in wanted or title.replace("the ", "", 1) in wanted:
                ui_map = zones.area_to_map.get(area)
                if ui_map:
                    break
        zones.list.append([base, DUNGEONS, ui_map])
        return len(zones.list)

    def first_part(text):
        text = (text or "").split(",")[0].strip()
        return text or None

    journal_moved = journal_added = 0
    journal_rewards = {}  # quest -> what ForeverDungeonJournal says of it beyond the list (journal_extras)
    for name, dungeon in sorted((journal or {}).items()):
        zone = journal_zone(name)
        listed = dungeon.quests
        for index in range(1, (len(listed) if listed else 0) + 1):
            listed_quest = listed[index]
            qid = listed_quest.id
            if qid:
                journal_rewards[qid] = journal_extras(listed_quest)
            if not qid or (qid in skip and qid not in unplaced):
                continue
            if qid in unplaced and qid not in rows:
                # Left out for its zone alone: the journal says which dungeon it is. Zquest's full entry
                # (links and all) on that page where it has one; else the journal's own fields, below.
                skip.discard(qid)
                unplaced.discard(qid)
                if quests[qid] is not None:
                    rows[qid] = make_row(lambda field, quest=quests[qid]: quest[field], zone)
                    journal_added += 1
                    continue
            if qid in rows:
                if rows[qid][I["zone"]] != zone and zones.list[rows[qid][I["zone"]] - 1][1] not in (CLASS, PROFESSIONS):
                    rows[qid][I["zone"]] = zone
                    if qid in horde and I["zone"] + 1 in horde[qid]:
                        horde[qid][I["zone"] + 1] = zone
                    journal_moved += 1
                continue
            if not listed_quest.name:
                continue
            row = [None] * len(ROW)
            row[I["zone"]], row[I["name"]] = zone, listed_quest.name
            row[I["level"]], row[I["minLevel"]] = listed_quest.level, listed_quest.requires
            row[I["objective"]] = listed_quest.objective or None
            row[I["starter"]], row[I["finisher"]] = first_part(listed_quest.pickup), first_part(listed_quest.turnin)
            row[I["faction"]] = {"Alliance": 1, "Horde": 2}.get(listed_quest.faction)
            rows[qid] = row
            journal_added += 1
    if journal is not None:
        print("dungeon journal: quests moved to their dungeon", journal_moved, "added", journal_added)

    # Players' reports of quests none of the sources has.
    reported = 0
    zone_names = {}
    for i, zone_row in enumerate(zones.list, 1):
        zone_names.setdefault(zone_row[0], i)
    reports = {}  # quest -> its first report's fields, with the sides of every report
    shared_text = {}  # quest -> { field: its Forever text as players read it }, the latest report's
    shared_rewards = {}  # quest -> { choose, items: [[item, count]], money } as the game showed them, the latest's
    giver_lines = 0
    for name in sorted(os.listdir(REPORTS), key=report_order) if os.path.isdir(REPORTS) else []:
        if not name.endswith(".txt"):
            continue
        for line in open(os.path.join(REPORTS, name), encoding="utf-8", errors="replace", newline="\n"):
            parts = line.strip().split("^", 3) if line.startswith("LT1^") else line.strip().split("^")
            if len(parts) == 4 and parts[0] == "LT1" and QUEST_ID.fullmatch(parts[1]) and parts[2] in TEXT_FIELDS and parts[3].strip():
                shared_text.setdefault(int(parts[1]), {})[TEXT_FIELDS[parts[2]]] = readers_markup(parts[3].strip())
                continue
            if len(parts) == 5 and parts[0] == "LR1" and QUEST_ID.fullmatch(parts[1]):
                found = reward_line(parts)
                if found:
                    shared_rewards[int(parts[1])] = found
                continue
            if parts[0] == "LC1":  # a quest giver that differed from the list: for you to judge (check_reports.py)
                giver_lines += 1
                continue
            if len(parts) < 15 or parts[0] != "LM1" or not QUEST_ID.fullmatch(parts[1]):
                continue
            qid = int(parts[1])
            sides = int(parts[5]) if parts[5] in ("1", "2", "3") else 0
            if qid in reports:
                reports[qid][0] |= sides
            else:
                reports[qid] = [sides, parts]
    if giver_lines:
        print("%d quest giver line%s in lore_reports: python check_reports.py lists where they differ from the list"
              % (giver_lines, "" if giver_lines == 1 else "s"))
    # Only quests that check out: the game has the ID, and Wowhead calls it by the reported name.
    fresh = [qid for qid, (_, parts) in reports.items() if qid not in rows and qid not in skip]
    names = {} if "--trust" in sys.argv else wowhead_names(sorted(fresh))
    doubtful = []
    for qid, (sides, parts) in sorted(reports.items()):
        title, zone_name = parts[2].strip(), parts[3].strip()
        if qid in rows or qid in skip or not title or not zone_name:
            continue
        if zone_name in PROFESSION_SORTS.values():
            continue  # no skill to check it by: each character learns it in game
        if "--trust" not in sys.argv:
            if qid not in client:
                doubtful.append((qid, title, "not in the game's quest list"))
                continue
            if not same_name(names.get(qid), title):
                found = names.get(qid)
                doubtful.append((qid, title, "Wowhead calls it %r" % found if found else "not found on Wowhead"))
                continue
        zone = zone_names.get(zone_name)
        if zone is None:
            zones.list.append([zone_name, OTHER, None])
            zone = zone_names[zone_name] = len(zones.list)
        row = [None] * len(ROW)
        row[I["zone"]], row[I["name"]] = zone, title
        row[I["level"]] = int(parts[4]) if parts[4].isdigit() else None
        row[I["faction"]] = sides if sides in (1, 2) else None
        row[I["starter"]] = parts[7].strip() or None
        if parts[6].startswith("o"):
            row[I["starterKind"]] = 2  # an object
        if parts[8].isdigit() and parts[9] and parts[10]:
            try:
                row[I["map"]], row[I["x"]], row[I["y"]] = int(parts[8]), float(parts[9]), float(parts[10])
            except ValueError:
                pass
        row[I["finisher"]] = parts[12].strip() or None
        if zones.list[zone - 1][1] == CLASS and parts[14].isdigit():
            row[I["classes"]] = 2 ** (int(parts[14]) - 1)
        rows[qid] = row
        reported += 1
    print("quests from players' reports", reported)
    shared_text = {qid: text for qid, text in shared_text.items() if qid in rows}
    shared_rewards = {qid: found for qid, found in shared_rewards.items() if qid in rows}
    print("quests with players' text", len(shared_text))
    if doubtful:
        with open(os.path.join(REPORTS, "needs-a-look.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("# Reported quests left out until checked by hand (python make_lore.py --trust takes them).\n")
            for qid, title, why in doubtful:
                f.write("%d %s: %s\n" % (qid, title, why))
        print("reported quests needing a look", len(doubtful), "(lore_reports/needs-a-look.txt)")

    # Links to quests left out point nowhere: a prerequisite that isn't on Forever can't hold one back.
    def prune(row):
        for key in LINKS_MANY:
            i = I[key]
            if row[i]:
                row[i] = [x for x in row[i] if abs(x) in rows] or None
        for key in LINKS_ONE:
            i = I[key]
            if row[i] and row[i] not in rows:
                row[i] = None
    for row in rows.values():
        prune(row)
        # Class quests the list gives no class: their category says whose they are.
        zone_name, group, _ = zones.list[row[I["zone"]] - 1]
        if group == CLASS and not row[I["classes"]] and zone_name in CLASS_IDS:
            row[I["classes"]] = 2 ** (CLASS_IDS[zone_name] - 1)
    for qid, diff in horde.items():
        for key in LINKS_MANY:
            i = I[key] + 1
            if diff.get(i):
                diff[i] = [x for x in diff[i] if abs(x) in rows] or False
        for key in LINKS_ONE:
            i = I[key] + 1
            if diff.get(i) and diff[i] not in rows:
                diff[i] = False

    # Riding quests to their own zone: Learning to Ride in Dun Morogh would otherwise keep a level 10 zone from
    # being finished until level 40, and An Epic Ride until 60.
    riding = [qid for qid, row in rows.items()
              if row[I["name"]] in RIDING_NAMES or RIDING_OBJECTIVE.search(row[I["objective"]] or "")]
    if riding:
        zones.list.append([RIDING_ZONE, OTHER, None])
        riding_zone = len(zones.list)
        for qid in riding:
            rows[qid][I["zone"]] = riding_zone
            if horde.get(qid, {}).get(I["zone"] + 1):
                horde[qid][I["zone"] + 1] = riding_zone
    print("riding quests in their own zone", len(riding))

    # Zones in the order you'd meet them: by group, then their quests' middle level.
    levels = {}
    for row in rows.values():
        if row[I["level"]] and row[I["level"]] > 0:
            levels.setdefault(row[I["zone"]], []).append(row[I["level"]])

    def middle(i):
        values = sorted(levels.get(i, [99]))
        return values[len(values) // 2]
    zone_list = zones.list
    order = sorted(range(1, len(zone_list) + 1), key=lambda i: (zone_list[i - 1][1], middle(i), zone_list[i - 1][0]))
    renumber = {old: new for new, old in enumerate(order, 1)}
    zone_rows = [zone_list[old - 1] for old in order]
    art_found = journal_art(casc, zone_rows)
    for row in rows.values():
        row[I["zone"]] = renumber[row[I["zone"]]]
    for diff in horde.values():
        if diff.get(I["zone"] + 1):
            diff[I["zone"] + 1] = renumber[diff[I["zone"] + 1]]

    check_losses(rows, skip)

    # The list's version: progress codes name it, so the site reads them against the same quest order.
    version = hashlib.sha1(json.dumps([sorted(rows), [z[0] for z in zone_rows]]).encode()).hexdigest()[:10]
    chain_of = lore_pages.chains(rows, I)
    write_site_data(version, rows, zone_rows, horde, chain_of)
    game = json.load(open(GAME_REWARDS, encoding="utf-8")) if os.path.exists(GAME_REWARDS) else None
    pages = lore_pages.write(rows, extras, I, chain_of, shared_text, journal_rewards, shared_rewards, gear_rewards(),
                             game)
    write_text(pages, text_parts(rows, zone_rows, horde))
    # Quests whose Forever text isn't known: not Classic's (checked against Forever), and players' text hasn't given
    # both the description and the completion yet (what's missing is still asked for).
    want_text = sorted(qid for qid, page in pages.items() if page["same"] is not True and not (
        page.get("shared") and page["text"]["description"] and page["text"]["completion"]))
    want_rewards = sorted(qid for qid, page in pages.items()
                          if not page.get("rewards") or page.get("rewardsFrom") == "gear")  # gear alone: only part
    want_choices = sorted(qid for qid, page in pages.items()
                          if page.get("choicesUnknown") and qid not in set(want_rewards))

    lines = [
        "-- Generated by tools/make_lore.py from Zquest's QuestieDB export with QuestieDB's Forever corrections over it",
        "-- (GPL-3.0), Quest Completist's Forever data and the game's own quest and zone tables. Don't edit by hand.",
        "-- zones[i] = { name, group, uiMapID, journal art (a dungeon's or raid's painting, a file ID) }",
        "-- quests[id] = { " + ", ".join(ROW) + " } (chain = { first quest, step, steps }; mine is set in game only)",
        "-- horde[id] = { [field] = value or false }: the Horde view's differences.",
        "-- skip = { id, ... }: quests left out on purpose (repeatable, seasonal, blacklisted), never learned.",
        "-- wantText = { id, ... }: quests whose Forever text isn't known yet (Share.lua asks players for it).",
        "-- wantRewards = { id, ... }: quests whose rewards aren't known yet (likewise; Lorebound also asks the game).",
        "-- wantChoices = { id, ... }: quests whose rewards are known but for any choice (the game tells those only",
        "--   for quests in your log, so players' logs share them).",
        "-- reveal[uiMapArtID] = { { width, height, x, y, tile files row by row }, ... }: every sub-zone's overlay.",
        "-- rep[factionID] = \"quest:amount,...\": the reputation each quest gives (the journal's reputation filter);",
        "--   repHorde[questID] = \"faction:amount,...\": a quest's own for the Horde; repNames[factionID] = its name;",
        "--   repSides[factionID] = the one side that can raise it (1 Alliance, 2 Horde).",
        "LoreboundData = {",
        "version = " + lua_string(version) + ",",
        "groups = " + lua_value(GROUPS) + ",",
        "zones = {",
    ]
    lines += [lua_value(z) + "," for z in zone_rows]
    lines += ["},", "quests = {"]
    for qid in sorted(rows):
        row = list(rows[qid])
        row[I["chain"]] = chain_field(qid, chain_of)
        while row and row[-1] is None:
            row.pop()
        lines.append("[%d]=%s," % (qid, lua_value(row)))
    lines += ["},", "horde = {"]
    for qid in sorted(horde):
        parts = ",".join("[%d]=%s" % (i, lua_value(v)) for i, v in sorted(horde[qid].items()))
        lines.append("[%d]={%s}," % (qid, parts))
    lines += ["},", "reveal = {"]
    overlay_sets = reveal(casc)
    for art in sorted(overlay_sets):
        lines.append("[%d]={%s}," % (art, ",".join(lua_value(o) for o in overlay_sets[art])))
    lines += ["},"]
    lines += reputation_lines(rows, reputation)
    skip -= set(rows)
    skip -= unplaced  # no zone anyone knows: learned (and reported) in game with the quest log's zone
    lines.append("skip = {" + ",".join(str(q) for q in sorted(skip)) + "},")
    lines.append("wantText = {" + ",".join(str(q) for q in want_text) + "},")
    lines.append("wantRewards = {" + ",".join(str(q) for q in want_rewards) + "},")
    lines.append("wantChoices = {" + ",".join(str(q) for q in want_choices) + "},")
    lines += ["}"]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("dungeon and raid art", art_found)
    print("quests", len(rows), "(Completist added %d)" % added, "horde fixes", len(horde), "zones", len(zone_rows))
    print("dropped", dropped)
    print("wrote", os.path.normpath(OUT), os.path.getsize(OUT) // 1024, "KB")
    new_in_client(set(client), rows, skip)


def check_losses(rows, skip):
    """Stops the build, before anything is written, when quests the list has now would leave it with no reason (not
    left out on purpose: off Forever, repeatable, unused, no zone), or more than LOST_MOST would go at all: a source
    that changed shape mustn't quietly shrink the weekly release. LOREBOUND_ALLOW_LOSS=1 lets it through once the
    losses are checked."""
    if not os.path.exists(OUT):
        return
    text = open(OUT, encoding="utf-8").read()
    start, end = text.find("\nquests = {\n"), text.find("\n},\nhorde = {")
    if start < 0 or end < 0:
        return
    before = {int(qid) for qid in re.findall(r"^\[(\d+)\]=\{", text[start:end], re.M)}
    lost = sorted(before - set(rows))
    unexplained = [qid for qid in lost if qid not in skip]
    if lost:
        print("quests leaving the list", len(lost), lost[:20], "of them with no reason", unexplained[:20])
    if (unexplained or len(lost) > LOST_MOST) and os.environ.get("LOREBOUND_ALLOW_LOSS") != "1":
        sys.exit("%d quests the list has now would leave it (%d with no reason: %s). Check the sources, then run"
                 " again with LOREBOUND_ALLOW_LOSS=1 if that's right." % (len(lost), len(unexplained), unexplained[:20]))


def new_in_client(client, rows, skip):
    """Quest IDs a patch added to the game that no source has yet: named from Wowhead (cached) into
    lore_reports/new-in-client.txt. Lorebound learns them in game and players report them; this says
    what to expect. The first run only notes the client's list."""
    seen_file = os.path.join(REPORTS, ".client_quests.json")
    seen = set(json.load(open(seen_file, encoding="utf-8"))) if os.path.exists(seen_file) else None
    os.makedirs(REPORTS, exist_ok=True)
    with open(seen_file, "w", encoding="utf-8") as f:
        json.dump(sorted(client), f, separators=(",", ":"))
    if seen is None:
        print("client quest list noted:", len(client), "IDs (the next run lists the new ones)")
        return
    new = sorted(client - seen - set(rows) - skip)
    if not new:
        print("no new quests in the client since the last run")
        return
    names = wowhead_names(new)
    with open(os.path.join(REPORTS, "new-in-client.txt"), "a", encoding="utf-8", newline="\n") as f:
        for qid in new:
            f.write("%d\t%s\n" % (qid, names.get(qid) or "(not on Wowhead yet)"))
    print("new in the client:", len(new), "quests no source has (lore_reports/new-in-client.txt)")


if __name__ == "__main__":
    main()
