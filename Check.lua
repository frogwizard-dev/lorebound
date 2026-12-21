local ADDON, ns = ...

-- What quest givers really offer, against what the list says. When a giver's quests show (its gossip, its greeting
-- list, or the one quest it gives), they're compared with the quests the list has that giver giving:
-- - offered, though the list has it as coming up, locked out, skipped or not for you;
-- - missing from the giver's whole list, though the list has it as available now (a grey quest only where the list
--   shows grey ones: the game may leave them out).
-- This character's own view follows what its givers said (Lore.lua's Seen), with a line in chat when the journal
-- changes, and each difference waits in the share code (Share.lua) for the player to send at lb.frogwizard.net/report,
-- so the list can be fixed for everyone. Nothing is sent by itself. A difference the same giver later says otherwise
-- about is taken back if it isn't shared yet. Only the givers' quest lists are read: nothing is clicked or changed in
-- Blizzard's windows.
--
--   LC1^version^kind^quest^giver^state^code^arg^level^race^class^side^list^context
--
-- kind: o offered though the list says otherwise, m missing though the list says available, g offered by a giver
-- the list doesn't name for it. state, code, arg: the list's status and why (Lore.lua's numbers). side: A or H.
-- list: the quest list's version. context: the related quests done or in your log (Lore.Context: "991d,1010a").
--
-- A giver's list is read when it shows and compared a moment later (SETTLE), once the game has caught up with a
-- quest just turned in (its flag, your level, your standing): if any of those change in between, the list was the
-- old one and the compare is dropped.

local F = ns.F
local Check = {}
ns.Check = Check

local GIVER_IDS = 6  -- make_lore.py's: a quest's givers are listed up to this many, so a full list may lack one
local LIST_MOST = 20 -- a giver's list this long may be cut short by the game: not taken as all it has
local SETTLE = 1.5   -- seconds from a giver's list showing to its compare
local REP_SETTLE = 3 -- a standing changed this soon before the list showed may not be the giver's yet
local MAX_LINE = 390 -- a report line's length: the report page takes 400 (site/functions/api/report.js)
local KEEP_MOST = 300 -- differences kept for the share code: past this the oldest shared one goes, or a new one waits
local getMeta = C_AddOns and C_AddOns.GetAddOnMetadata or GetAddOnMetadata
local VERSION = getMeta and getMeta(ADDON, "Version") or ""
Check.VERSION = VERSION

local changedAt, factionAt = -100, -100 -- GetTime() of the last quest or level change, and standing change
local gossipWith                         -- the NPC whose gossip is open (a second page of it isn't its whole list)
local told = {}                          -- [quest] = the state last said in chat this session (said once a change)
local hinted                             -- the way to share said this session

local function Givers(row)
    local givers = row[F.starterIDs]
    if type(givers) == "number" then return { givers } end
    return givers
end

local function Lists(list, wanted)
    for _, value in ipairs(list) do
        if value == wanted then return true end
    end
    return false
end

-- This character, the same in every one of its reports: level, race, class and side.
local function Me()
    local _, _, race = UnitRace("player")
    local _, _, class = UnitClass("player")
    return UnitLevel("player") or 0, race or "", class or "", UnitFactionGroup("player") == "Horde" and "H" or "A"
end

-- Whether a kept difference has had its time: not in the shape this version keeps, or from another version of
-- Lorebound or its list that now agrees with it (o: it says available, m: not available, g: it names the giver or
-- can't, being full). One the new list still disagrees with is kept, its line as it was. Share.lua drops these too.
function Check.Stale(entry)
    if type(entry) ~= "table" or type(entry.q) ~= "number" or type(entry.l) ~= "string" then return true end
    if not ns.data or (entry.a == VERSION and entry.v == ns.data.version) then return false end
    local _, _, kind, _, giver = strsplit("^", entry.l)
    local Lore = ns.Lore
    if kind == "g" then
        local row = Lore.Row(entry.q)
        local givers = row and Givers(row)
        return givers ~= nil and (#givers >= GIVER_IDS or Lists(givers, tonumber(giver)))
    end
    local state = Lore.RawStatus(entry.q)
    if kind == "o" then return state == Lore.AVAILABLE or state == Lore.ACTIVE end
    return state == Lore.LATER or state == Lore.LOCKED or state == Lore.HIDDEN
end

-- Whether a quest is grey for you (the game calls it trivial): a giver's list may leave those out. The range is the
-- game's (Forever's own UI asks UnitQuestTrivialLevelRange; Classic's GetQuestGreenRange), else 5.
local function Grey(row)
    local ok, range = pcall(UnitQuestTrivialLevelRange, "player")
    if not ok or type(range) ~= "number" then ok, range = pcall(GetQuestGreenRange) end
    if not ok or type(range) ~= "number" then range = 5 end
    return (UnitLevel("player") or 0) - (row[F.level] or 0) > range
end

-- A difference, kept for the share code; true if it's new. The same one seen again is kept again only if it says
-- something new (your level and the related quests aside), so one already shared isn't offered again until Lorebound
-- or its list changes.
local function Report(kind, id, giver, state, code, arg)
    local level, race, class, side = Me()
    local list = ns.data.version or ""
    local fields = { "LC1", VERSION, kind, id, giver, state or "", code or "", type(arg) == "number" and arg or "",
        level, race, class, side, list, ns.Lore.Context(id) }
    local line = table.concat(fields, "^")
    local cut = #line > MAX_LINE or nil
    if cut then -- the related quests cut short, whole ones only
        local room = #fields[14] - (#line - MAX_LINE)
        fields[14] = room > 0 and (fields[14] .. ","):sub(1, room + 1):match("^(.*),") or ""
        line = table.concat(fields, "^")
    end
    local same = table.concat(fields, "^", 1, 8) .. "^" .. table.concat(fields, "^", 10, 13)
    local key = ("C%s%d:%d"):format(kind, id, giver)
    local checks = ns.db.checks
    local old = checks[key]
    if old ~= nil and Check.Stale(old) then old = nil end
    if old and old.s == same then return false end
    if not old then
        local count, oldest = 0, nil
        for other, entry in pairs(checks) do
            if Check.Stale(entry) then
                checks[other] = nil
            else
                count = count + 1
                if entry.d and (not oldest or (entry.t or 0) < (checks[oldest].t or 0)) then oldest = other end
            end
        end
        if count >= KEEP_MOST then
            if not oldest then return false end -- full of differences not shared yet: they go first
            checks[oldest] = nil
        end
    end
    checks[key] = { q = id, l = line, s = same, v = list, a = VERSION, t = time(), c = cut }
    ns.shareStale = true
    return true
end

-- A difference the same giver now says otherwise about, taken back if it isn't shared yet; true if it was. Only where
-- nothing else could be why: the same level and the same related quests done or in your log, and the quest neither in
-- your log nor done (a giver leaves out what you have or did). Else both stay: the change is worth knowing.
local function Withdraw(kind, id, giver)
    local key = ("C%s%d:%d"):format(kind, id, giver)
    local entry = ns.db.checks[key]
    if type(entry) ~= "table" or entry.d or Check.Stale(entry) then return false end
    if ns.Lore.RawStatus(id) == ns.Lore.ACTIVE or C_QuestLog.IsQuestFlaggedCompleted(id) then return false end
    local fields = { strsplit("^", entry.l) }
    local context, kept = ns.Lore.Context(id), fields[14] or ""
    if fields[9] ~= tostring(UnitLevel("player") or 0)
        or (context ~= kept and not (entry.c and context:sub(1, #kept + 1) == kept .. ",")) then -- (c: kept cut short)
        return false
    end
    ns.db.checks[key] = nil
    ns.shareStale = true
    return true
end

-- Whether a difference about a quest waits to be shared.
local function Waiting(id)
    for _, entry in pairs(ns.db.checks) do
        if not Check.Stale(entry) and entry.q == id and not entry.d then return true end
    end
    return false
end

-- A line in chat for a quest whose state in the journal a giver just changed (once a change a session), with the way
-- to share the first time there's something to share.
local function Tell(id, giverName, offered)
    local Lore = ns.Lore
    local state = Lore.StatusOf(id)
    if told[id] == state then return end
    told[id] = state
    local text
    local code, past = Lore.Reason(id)
    if not offered and code == Lore.GIVER_PAST then
        text = ("%s didn't offer you %s, and you've done %s, which comes after it, so your journal shows it as out of"
            .. " reach for now."):format(giverName, Lore.Name(id), Lore.Name(past) or "a later quest")
    else
        local words = ({ [Lore.AVAILABLE] = "available now",
            [Lore.LATER] = Lore.IsHeld(id) and "out of reach for now" or "coming up for now",
            [Lore.LOCKED] = "locked out", [Lore.HIDDEN] = "not for you" })[state]
        if not words then return end
        text = ("%s %s %s, so your journal shows it as %s."):format(giverName,
            offered and "offers you" or "didn't offer you", Lore.Name(id), words)
    end
    if not hinted and Waiting(id) then
        hinted = true
        text = text .. " To fix it for everyone, press Share quests on the journal's overview (/lb)."
    end
    ns.Say(text)
end

-- What this character's view keeps from a giver: offered or not, until a related quest changes (Lore.lua), and only
-- until the next level where a level may be why: offered past the list's highest level for it (the real one may be a
-- level or two on); not offered near the quest's level. Not offered once you'd done a quest that comes after it (p):
-- you went past it; by the list's links until a related quest changes, by a breadcrumb's shape (a guess) also only
-- until the next level while you're below the quest's own level.
local function Keep(id, row, offered, giver, giverName, code)
    local seen = ns.charDB.seen
    local old = seen[id]
    local signature, version, level = ns.Lore.Signature(id), ns.data.version, UnitLevel("player") or 0
    local gated, past, guessed
    if offered then
        gated = code == ns.Lore.MAX_LEVEL or nil
    else
        past, guessed = ns.Lore.DoneAfter(id)
        if past then
            gated = (guessed and level < (row[F.level] or 0)) or nil
        else
            gated = level <= math.max(row[F.minLevel] or 0, row[F.level] or 0) + 3 or nil
        end
    end
    if type(old) == "table" and old.o == offered and old.g == giver and old.s == signature and old.v == version
        and old.l == level and old.a == VERSION and old.p == past then
        return false
    end
    seen[id] = { o = offered, g = giver, n = giverName, l = level, s = signature, v = version, a = VERSION, u = gated,
        p = past }
    return true
end

local function Forget(id)
    if ns.charDB.seen[id] == nil then return false end
    ns.charDB.seen[id] = nil
    return true
end

-- offered: { [questID] = true } the giver showed; whole: that's every quest it has for you (gossip, greeting);
-- greyShown: it showed a grey quest (else grey ones may just be left out of its list); repShaky: a standing changed
-- about when the list showed (quests that need one are left alone).
local function Compare(giver, giverName, offered, whole, greyShown, repShaky)
    local Lore = ns.Lore
    if not ns.data then -- loaded for a giver with quests to offer (a vendor alone isn't worth a 1 MB load)
        if ns.data == false or not next(offered) or not ns.LoadData() then return end
    elseif not next(offered) and not (whole and next(Lore.QuestsFrom(giver))) then
        return
    end
    local stale = not Lore.fresh -- the journal's own recount still to come (it records badges then)
    Lore.Refresh()
    local changed, reported, before, said = false, false, {}, {}
    -- What the journal showed before, and the quests whose own word this giver changed (only those are told of: a
    -- quest that changes because another did follows from that one).
    local function Word(id, saidOffered, changedNow)
        if changedNow then
            said[#said + 1] = id
            before[id] = { Lore.StatusOf(id), saidOffered }
            changed = true
        end
    end
    for id in pairs(offered) do
        local row = Lore.Row(id)
        if row and not Lore.IsLearned(id) and not (repShaky and (row[F.minRep] or row[F.maxRep])) then
            local state, code, arg = Lore.RawStatus(id)
            Lore.StatusOf(id) -- (worked out before any word changes)
            reported = Withdraw("m", id, giver) or reported
            if state == Lore.ACTIVE or state == Lore.AVAILABLE then
                Word(id, true, Forget(id)) -- the list was right
            elseif code ~= Lore.OTHER_HOME and (state ~= Lore.DONE or code) then
                -- (done by the game's own flag: a repeatable quest, left alone; another home's copy of yours too)
                -- Counted done by the list (skipped, the pair's other quest): kept to share, but it stays done here.
                if state ~= Lore.DONE then Word(id, true, Keep(id, row, true, giver, giverName, code)) end
                reported = Report("o", id, giver, state, code, arg) or reported
            end
            local givers = Givers(row)
            if givers and #givers < GIVER_IDS and not Lists(givers, giver) then
                reported = Report("g", id, giver) or reported
            end
        end
    end
    if whole then
        for _, id in ipairs(Lore.QuestsFrom(giver)) do
            local row = Lore.Row(id)
            if not offered[id] and row and not (repShaky and (row[F.minRep] or row[F.maxRep]))
                and (greyShown or not Grey(row)) then
                local state, code, arg = Lore.RawStatus(id)
                local givers = Givers(row)
                local several = givers and #givers > 1 -- another of them may give it (the list's view stays)
                Lore.StatusOf(id)
                reported = Withdraw("o", id, giver) or reported
                if state == Lore.AVAILABLE then
                    if not several then Word(id, false, Keep(id, row, false, giver, giverName)) end
                    reported = Report("m", id, giver, state, code, arg) or reported
                elseif state ~= Lore.ACTIVE then
                    -- Not offered, and the list agrees: the word goes, unless another giver of the quest gave it.
                    local seen = ns.charDB.seen[id]
                    if not several or (type(seen) == "table" and seen.g == giver) then
                        Word(id, false, Forget(id))
                    end
                end
            end
        end
    end
    if changed then Lore.Refresh() end
    if changed or reported then ns.Journal:Schedule() end
    table.sort(said)
    for _, id in ipairs(said) do
        if Lore.StatusOf(id) ~= before[id][1] then Tell(id, giverName, before[id][2]) end
    end
    if stale then Lore.fresh = false end
end

local function Look(event, itemID)
    local giver, giverName = ns.Who()
    if type(giver) ~= "number" then return end -- an object, a player sharing a quest, or nothing
    local offered, whole, greyShown = {}, false, false
    if event == "GOSSIP_SHOW" then
        local npc = UnitGUID("npc")
        whole = npc ~= nil and npc ~= gossipWith -- a second page of the same gossip isn't its whole list
        gossipWith = npc
        local ok, list = pcall(C_GossipInfo.GetAvailableQuests)
        if not ok or type(list) ~= "table" then return end
        for _, info in ipairs(list) do
            if type(info) == "table" and type(info.questID) == "number" and info.questID > 0 then
                offered[info.questID] = true
                greyShown = greyShown or info.isTrivial == true
            else
                whole = false -- a quest not read (not loaded yet): the rest isn't all it has
            end
        end
    elseif event == "QUEST_GREETING" then
        for i = 1, GetNumAvailableQuests and GetNumAvailableQuests() or 0 do
            local ok, trivial, _, _, _, questID = pcall(GetAvailableQuestInfo, i)
            if not ok or type(questID) ~= "number" or questID <= 0 then return end -- read only in part: not the whole
            offered[questID] = true
            greyShown = greyShown or trivial == true
        end
        whole = true
    else
        if itemID and itemID ~= 0 then return end -- an item's quest
        local questID = GetQuestID and GetQuestID()
        if type(questID) ~= "number" or questID <= 0 then return end
        offered[questID] = true
    end
    local count = 0
    for _ in pairs(offered) do count = count + 1 end
    whole = whole and count < LIST_MOST
    local shown = GetTime()
    C_Timer.After(SETTLE, function()
        if changedAt >= shown then return end -- the game moved on while we waited: that list was the old one
        local ok, problem = pcall(Compare, giver, giverName or ("NPC " .. giver), offered, whole, greyShown,
            factionAt >= shown - REP_SETTLE)
        if not ok and not Check.told then
            Check.told = true
            geterrorhandler()(problem)
        end
    end)
end

local LOOKS = { GOSSIP_SHOW = true, QUEST_GREETING = true, QUEST_DETAIL = true }
local frame = CreateFrame("Frame")
for _, event in ipairs({ "GOSSIP_SHOW", "GOSSIP_CLOSED", "QUEST_GREETING", "QUEST_DETAIL", "QUEST_ACCEPTED",
    "QUEST_REMOVED", "QUEST_TURNED_IN", "PLAYER_LEVEL_UP", "UPDATE_FACTION" }) do
    frame:RegisterEvent(event)
end
frame:SetScript("OnEvent", function(_, event, arg1)
    if event == "GOSSIP_CLOSED" then
        gossipWith = nil
        return
    elseif event == "UPDATE_FACTION" then
        factionAt = GetTime()
        return
    elseif not LOOKS[event] then
        changedAt = GetTime()
        return
    end
    if not ns.db then return end
    local ok, problem = pcall(Look, event, arg1)
    if not ok and not Check.told then -- said once: a broken check mustn't stop the quest window's own handlers
        Check.told = true
        geterrorhandler()(problem)
    end
end)
