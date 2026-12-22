local _, ns = ...

-- The world map's "!": one where each quest you can pick up now is given (its giver, each of several givers, or the
-- middle of where its item drops), its tooltip naming the quests given there, a click opening their journal page.
-- The pins are FrogLib MapPins, frames of ours on the map's canvas: never the map's own pins, which taint it. The
-- quest list loads the first time the map opens with them on.

local Map = {}
ns.Map = Map

local F = ns.F
local KIND = "quest" -- MapPins' kind
local SIZE = 17
local ICON = "Interface\\GossipFrame\\AvailableQuestIcon"
local DUNGEON_GROUPS = { [3] = true, [4] = true } -- make_lore.py's GROUPS: Dungeons, Raids
local PVP_GROUP = 7
local PVP_ZONES = { ["Darkspear Islands"] = true } -- Forever's battleground, filed under Other
local LISTED = 8 -- the most quests one tooltip names
local PAD_CHAIN = "PADDLEFT" -- held over a "!" with the gamepad, as Shift: Blizzard's world map binds nothing to it
local PAD_EVERY = 0.1        -- seconds between looks at that button while a "!" is hovered with the gamepad

local NONE = {}
local pins            -- the MapPins set, made the first time it's wanted
local byMap           -- [uiMapID] = { [spot key] = { x, y, questID, ... } }, from the list and learned quests
local indexed = false -- byMap is up to date with the list (a learned quest makes it stale)
local stale = true    -- the statuses may have changed since the last draw (a quest event, a setting)
local nextAt = {}     -- [spot key] = the quest a click there opens next (its place in the spot's list)
local refreshTimer
local STRATA = { BACKGROUND = 1, LOW = 2, MEDIUM = 3, HIGH = 4, DIALOG = 5, FULLSCREEN = 6, FULLSCREEN_DIALOG = 7,
    TOOLTIP = 8 }
local events = CreateFrame("Frame")

------------------------------------------------------------------------------
-- Where the quests are given
------------------------------------------------------------------------------

local function AddSpot(mapID, x, y, id)
    if type(mapID) ~= "number" or type(x) ~= "number" or type(y) ~= "number" then return end
    local spots = byMap[mapID]
    if not spots then
        spots = {}
        byMap[mapID] = spots
    end
    local key = ("%d:%.1f:%.1f"):format(mapID, x, y)
    local spot = spots[key]
    if not spot then
        spot = { x / 100, y / 100, key = key }
        spots[key] = spot
    end
    spot[#spot + 1] = id
end

local function IndexSpots()
    byMap = {}
    local Lore = ns.Lore
    for id, row in pairs(Lore.All()) do
        if Lore.IsLearned(id) then
            local learned = ns.db.learned[id]
            local met = type(learned) == "table" and learned.i -- where it was offered
            if type(met) == "table" then AddSpot(met.map, met.x, met.y, id) end
        else
            AddSpot(row[F.map], row[F.x], row[F.y], id)
            for _, spot in ipairs(row[F.spots] or NONE) do AddSpot(spot[1], spot[2], spot[3], id) end
        end
    end
    indexed = true
end

-- The game's grey range (as Check.lua reads it): a quest more than that below your level is grey.
local function GreyRange()
    local ok, range = pcall(UnitQuestTrivialLevelRange, "player")
    if not ok or type(range) ~= "number" then ok, range = pcall(GetQuestGreenRange) end
    return ok and type(range) == "number" and range or 5
end

-- A PvP quest: filed under PvP or a battleground, or one for battleground marks (filed under a capital).
local function IsPvP(row, name, group)
    if group == PVP_GROUP or PVP_ZONES[name] then return true end
    local objective = row[F.objective]
    return type(objective) == "string" and objective:find("Marks? of Honor") ~= nil
end

-- Whether a quest gets a "!": one you can pick up now, and of a kind the settings show.
local function WantsPin(id, row, level, grey)
    if ns.Lore.StatusOf(id) ~= ns.Lore.AVAILABLE or not ns.Lore.Shown(id) then return false end
    local name, group = ns.Lore.Zone(row[F.zone])
    if DUNGEON_GROUPS[group] and not ns.db.mapDungeons then return false end
    if not ns.db.mapPvP and IsPvP(row, name, group) then return false end
    if not ns.db.mapGrey and row[F.level] and row[F.level] > 0 and level - row[F.level] > grey then return false end
    -- A tracked quest has its own marker there already.
    if ns.db.trackMap and ns.Track.IsTracked(id) then return false end
    return true
end

-- Lowest level first, then by ID.
local function Sorted(a, b)
    local levelA, levelB = ns.Lore.Row(a)[F.level] or 0, ns.Lore.Row(b)[F.level] or 0
    if levelA ~= levelB then return levelA < levelB end
    return a < b
end

local function Draw(set, mapID)
    -- The list isn't loaded in a fight (a 1 MB load): the "!" come the next time the map opens.
    if not ns.db.mapQuests or (ns.data == nil and InCombatLockdown()) or not ns.LoadData() then return end
    local Lore = ns.Lore
    if stale or not Lore.fresh then
        -- Counted here without using up the journal's "stale" (it records badges and untracks on its own count).
        local journalStale = not Lore.fresh
        Lore.Refresh()
        if journalStale then Lore.fresh = false end
        stale = false
    end
    if not indexed then IndexSpots() end
    local spots = byMap[mapID]
    if not spots then return end
    local level, grey = UnitLevel("player") or 0, GreyRange()
    for key, spot in pairs(spots) do
        local list
        for i = 1, #spot do
            local id = spot[i]
            local row = Lore.Row(id)
            if row and WantsPin(id, row, level, grey) then
                list = list or {}
                list[#list + 1] = id
            end
        end
        if list then
            table.sort(list, Sorted)
            list.key = key
            set:Add(KIND, spot[1], spot[2], list)
        end
    end
end

------------------------------------------------------------------------------
-- The pins
------------------------------------------------------------------------------

-- "[25] Message to Freewind Post", and its level.
local function LevelName(id)
    local level = ns.Lore.Row(id)[F.level]
    level = level and level > 0 and level or nil
    return (level and ("[%d] "):format(level) or "") .. (ns.Lore.Name(id) or ("Quest " .. id)), level
end

-- Coloured by its difficulty for you, as the quest log does, with its dungeon or battleground named.
local function ByDifficulty(id)
    local text, level = LevelName(id)
    local name, group = ns.Lore.Zone(ns.Lore.Row(id)[F.zone])
    if DUNGEON_GROUPS[group] or group == PVP_GROUP then text = text .. " |cff9a9a9a(" .. name .. ")|r" end
    local color = level and GetQuestDifficultyColor and GetQuestDifficultyColor(level)
    if not color then return text end
    return ("|cff%02x%02x%02x%s|r"):format(color.r * 255, color.g * 255, color.b * 255, text)
end

-- Who gives it there: the NPC or object, or where its item comes from.
local function Giver(id)
    local row = ns.Lore.Row(id)
    if ns.Lore.IsLearned(id) then
        local learned = ns.db.learned[id]
        return type(learned) == "table" and type(learned.i) == "table" and learned.i.giverName or nil
    end
    if row[F.starterKind] == 3 then return row[F.starterFrom] or row[F.starter] end
    return row[F.starter]
end

-- Which of a spot's quests a click opens next.
local function NextAt(pin)
    local list = pin.quests
    local at = nextAt[list.key]
    if type(at) ~= "number" or at > #list then at = 1 end
    return at
end

-- Coloured by where it stands for you: done green, in your log gold, out of reach grey, locked out red, to pick up by
-- its difficulty.
local function ByStatus(id)
    local Lore = ns.Lore
    local state = Lore.StatusOf(id)
    if state == Lore.AVAILABLE then return ByDifficulty(id) end
    local text = LevelName(id)
    if state == Lore.DONE then return "|cff8cc78c" .. text .. "|r" end
    if state == Lore.ACTIVE then return "|cffffd100" .. text .. " (in your log)|r" end
    if state == Lore.LOCKED then return "|cffc75c5c" .. text .. "|r" end
    return "|cff9e9e9e" .. text .. "|r"
end

local DONE_ICON, HERE_ICON = "|TInterface\\RaidFrame\\ReadyCheck-Ready:12|t ", "|cffffd100>|r "
local SUMMARY_MOST, CHAIN_MOST, OPENS_MOST = 140, 14, 8

-- The quests a quest opens up (those that need it first, and where it's a breadcrumb to), past its chain's own steps.
local function Opens(id, inChain)
    local Lore, out, seen = ns.Lore, {}, {}
    local row = Lore.Row(id)
    local function Add(other)
        other = type(other) == "number" and math.abs(other)
        if other and other ~= id and not seen[other] and not inChain[other] and Lore.Row(other)
            and Lore.StatusOf(other) ~= Lore.HIDDEN then
            seen[other] = true
            out[#out + 1] = other
        end
    end
    Add(row[F.breadcrumbFor])
    for _, other in ipairs(Lore.Followers(id)) do Add(other) end
    table.sort(out, Sorted)
    return out
end

-- Its chain, in order (this character's steps), and the set of them.
local function Chain(id)
    local Lore = ns.Lore
    local first = Lore.ChainOf(id)
    local steps = first and Lore.ChainFor(first) or {}
    local inChain = {}
    for _, step in ipairs(steps) do inChain[step] = true end
    return steps, inChain
end

local GAP = " "                           -- an empty line between the tooltip's parts
local HINT = "|cff40c040%s|r"             -- what a click or Shift does: green, as the game's own hints

-- The short read: what it asks (as the game's quest tooltips show an objective), then where it stands in its chain.
-- tight: straight under a heading of its own (the quest marked > at a spot with several), with no gap.
local function Summary(id, lines, tight, steps, opens)
    local objective = ns.Lore.Row(id)[F.objective]
    if type(objective) == "string" and objective ~= "" then
        if #objective > SUMMARY_MOST then
            objective = objective:sub(1, SUMMARY_MOST):gsub("%s+%S*$", "") .. "..."
        end
        if #lines > 0 and not tight then lines[#lines + 1] = GAP end
        lines[#lines + 1] = "|cffffffff- " .. objective .. "|r"
    end
    if #steps < 2 and #opens == 0 then return end
    lines[#lines + 1] = GAP
    local step = #steps > 1 and tIndexOf(steps, id)
    if step then
        local chain = ns.Lore.Name(steps[1]) or "a chain"
        lines[#lines + 1] = ("|cff9a9a9aStep %d of %d in %s|r"):format(step, #steps, chain)
    end
    if #opens > 0 then
        lines[#lines + 1] = ("|cff9a9a9aOpens up %d more quest%s|r"):format(#opens, #opens == 1 and "" or "s")
    end
end

-- The long read, with Shift: the chain step by step (done ones ticked, this one marked) and what it opens up.
local function Links(id, lines, steps, opens)
    if #steps > 1 then
        lines[#lines + 1] = GAP
        lines[#lines + 1] = "|cffffd100Chain: " .. (ns.Lore.Name(steps[1]) or "?") .. "|r"
        -- A long chain: the steps around this one.
        local from = math.max(1, math.min((tIndexOf(steps, id) or 1) - 4, #steps - CHAIN_MOST + 1))
        local last = math.min(#steps, from + CHAIN_MOST - 1)
        if from > 1 then lines[#lines + 1] = ("   |cff9a9a9a(%d steps before)|r"):format(from - 1) end
        for step = from, last do
            local quest = steps[step]
            local mark = quest == id and HERE_ICON or ns.Lore.StatusOf(quest) == ns.Lore.DONE and DONE_ICON or "   "
            lines[#lines + 1] = ("%s%d. %s"):format(mark, step, ByStatus(quest))
        end
        if last < #steps then lines[#lines + 1] = ("   |cff9a9a9a(%d steps after)|r"):format(#steps - last) end
    end
    if #opens > 0 then
        lines[#lines + 1] = GAP
        lines[#lines + 1] = "|cffffd100Opens up|r"
        for i = 1, math.min(#opens, OPENS_MOST) do lines[#lines + 1] = "   " .. ByStatus(opens[i]) end
        if #opens > OPENS_MOST then lines[#lines + 1] = ("   |cff9a9a9aand %d more|r"):format(#opens - OPENS_MOST) end
    end
end

local hovered -- the pin whose tooltip shows: drawn again when Shift (or the gamepad's PAD_CHAIN) goes down or up
local chainShown, padWait = false, 0
local PadWatch

-- Shift, or with the gamepad PAD_CHAIN: no gamepad event says a button went down, so it's looked at (PadWatch).
local function ChainHeld()
    return IsShiftKeyDown() or (ns.GamepadUI() and IsKeyDown(PAD_CHAIN)) or false
end

local function Enter(pin)
    local quests = pin.quests
    if not quests then return end
    hovered = pin
    events:RegisterEvent("MODIFIER_STATE_CHANGED")
    local pad = ns.GamepadUI()
    if pad then events:SetScript("OnUpdate", PadWatch) end
    local lines, at = {}, NextAt(pin)
    local giver = Giver(quests[1])
    if giver then lines[1] = "|cff9a9a9a" .. giver .. "|r" end
    local title
    if #quests == 1 then
        title = ByDifficulty(quests[1])
    else
        title = ("%d quests to pick up"):format(#quests)
        for i = 1, math.min(#quests, LISTED) do
            lines[#lines + 1] = (i == at and "> " or "   ") .. ByDifficulty(quests[i])
        end
        if #quests > LISTED then
            if at > LISTED then lines[#lines + 1] = "> " .. ByDifficulty(quests[at]) end
            lines[#lines + 1] = ("   and %d more"):format(#quests - LISTED - (at > LISTED and 1 or 0))
        end
        lines[#lines + 1] = GAP
        lines[#lines + 1] = "|cffffd100> " .. (ns.Lore.Name(quests[at]) or "") .. "|r"
    end
    local id = quests[at]
    local steps, inChain = Chain(id)
    local opens = Opens(id, inChain)
    Summary(id, lines, #quests > 1, steps, opens)
    chainShown = ChainHeld()
    if chainShown then Links(id, lines, steps, opens) end
    local hold = not chainShown and (#steps > 1 or #opens > 0)
    if hold or not pad then lines[#lines + 1] = GAP end
    if hold then
        lines[#lines + 1] = HINT:format(("Hold %s: its chain and what it opens up"):format(pad and "D-pad left"
            or "Shift"))
    end
    if not pad then -- (the gamepad's A goes to the map, not to our pins)
        lines[#lines + 1] = HINT:format(#quests == 1 and "Click: its page in Lorebound"
            or "Click: the page of the one marked >, then the next")
    end
    FrogLib.MapPins.Tip(pin, title, lines)
end

PadWatch = function(_, elapsed)
    padWait = padWait + elapsed
    if padWait < PAD_EVERY then return end
    padWait = 0
    if not (hovered and hovered:IsShown() and hovered.quests) then
        events:SetScript("OnUpdate", nil)
    elseif ChainHeld() ~= chainShown then
        Enter(hovered)
    end
end

local function Leave(pin)
    FrogLib.MapPins.HideTip(pin)
    if hovered == pin then
        hovered = nil
        events:UnregisterEvent("MODIFIER_STATE_CHANGED")
        events:SetScript("OnUpdate", nil)
    end
end

local function Click(pin)
    local quests = pin.quests
    if not quests then return end
    local at = NextAt(pin)
    nextAt[quests.key] = at % #quests + 1
    Map.Open(quests[at])
    -- The marker moves on, if the pin still shows that spot (opening the journal can draw the pins again).
    if #quests > 1 and pin.quests == quests and pin:IsShown() then Enter(pin) end
end

local function MakePin(parent)
    local pin = CreateFrame("Button", nil, parent)
    pin:SetSize(SIZE, SIZE)
    pin.texture = pin:CreateTexture(nil, "OVERLAY")
    pin.texture:SetAllPoints()
    pin.texture:SetTexture(ICON)
    pin:SetScript("OnEnter", Enter)
    pin:SetScript("OnLeave", Leave)
    pin:SetScript("OnClick", Click)
    return pin
end

local function Make()
    pins = FrogLib.MapPins.New({
        level = "PIN_FRAME_LEVEL_AREA_POI",
        kinds = {
            [KIND] = {
                Create = MakePin,
                Setup = function(pin, list) pin.quests = list end,
                screen = true,
                pass = "RightButton", -- right-click still zooms the map out
                raise = 0,            -- under the tracked quests' markers
            },
        },
        Draw = Draw,
        pad = true,
    })
end

------------------------------------------------------------------------------
-- Keeping it in step
------------------------------------------------------------------------------

-- The quest's page in the journal, in front of the map.
function Map.Open(id)
    if not (id and ns.LoadData()) then return end
    local row = ns.Lore.Row(id)
    if not row then return end
    ns.Journal:Open(row[F.zone])
    ns.QuestPage.Show(id)
    local journal = ns.Journal.frame
    if not journal then return end
    -- In front of the world map, whatever strata the game gives it (only read): the journal's own strata is
    -- put back when it closes.
    local mapStrata = WorldMapFrame and WorldMapFrame:IsShown() and WorldMapFrame:GetFrameStrata()
    if mapStrata and (STRATA[mapStrata] or 0) >= STRATA.HIGH then
        journal:SetFrameStrata(mapStrata == "HIGH" and "DIALOG" or "FULLSCREEN_DIALOG")
    end
    journal:Raise()
end

local function RefreshSoon()
    refreshTimer = nil
    pins:Refresh()
end

-- A quest, level, spell, skill or standing changed: counted again at the next draw, and drawn again soon if the map
-- is open (one draw for a burst; reputation and skill-ups come often, so nothing waits while it's closed).
local function QuestsChanged()
    stale = true
    ns.Lore.fresh = false
    if pins and not refreshTimer and pins:Shown() then refreshTimer = C_Timer.NewTimer(0.3, RefreshSoon) end
end

-- The settings changed (or the game started): the pins on or off the map, and the events they need.
function Map.Settings()
    if not ns.db then return end
    local on = ns.db.mapQuests
    stale = true -- what happened while it was off went unheard
    if on and not pins then Make() end
    if pins then
        pins:Enable(on)
        if on then pins:Refresh() end
    end
    for _, event in ipairs({ "QUEST_ACCEPTED", "QUEST_REMOVED", "QUEST_TURNED_IN", "PLAYER_LEVEL_UP",
        "LEARNED_SPELL_IN_SKILL_LINE", "LEARNED_SPELL_IN_TAB", "SKILL_LINES_CHANGED", "UPDATE_FACTION" }) do
        -- (whichever of the spell events this client knows)
        if on then pcall(events.RegisterEvent, events, event) else pcall(events.UnregisterEvent, events, event) end
    end
end

-- Drawn again (a quest tracked or untracked: its "!" gives way to its marker).
function Map.Redraw()
    if pins and ns.data then pins:Refresh() end
end

-- A quest learned in game: its giver's spot joins the index. Not while the list is loading (Lore.Init learns the saved
-- ones): a draw from inside it would load the list again.
function Map.Learned()
    indexed = false
    Map.Redraw()
end

events:RegisterEvent("PLAYER_LOGIN")
events:SetScript("OnEvent", function(_, event)
    if event == "PLAYER_LOGIN" then
        events:UnregisterEvent("PLAYER_LOGIN")
        Map.Settings()
    elseif event == "MODIFIER_STATE_CHANGED" then
        -- Shift down or up over a pin: its tooltip with or without the chain.
        if hovered and hovered:IsShown() and hovered.quests then Enter(hovered) end
    else
        QuestsChanged()
    end
end)
