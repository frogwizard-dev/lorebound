local _, ns = ...

-- The world map's "!": every quest you can pick up now, where its giver stands, on the map shown (the giver's own
-- zone or city map, wherever the quest is filed in the journal). A quest an item starts has its "!" in the middle of
-- where the item drops; one given by several NPCs, or by one NPC in several places, has one at each. One "!" per
-- spot: its tooltip lists the quests given there, and a click opens the journal on one (the next one at each click).
--
-- Settings in the journal: the "!" at all, dungeon and raid quests, PvP quests and grey ones (far below your level).
-- Like the tracked quests' markers (Track.lua), the pins are FrogLib MapPins: frames of ours on the map's canvas,
-- never the map's own pins, and the map is never opened, moved or changed from here. The quest list loads the first
-- time the map opens with the "!" on; nothing is made before.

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

local function Put(mapID, x, y, id)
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

local function Index()
    byMap = {}
    local Lore = ns.Lore
    for id, row in pairs(Lore.All()) do
        if Lore.IsLearned(id) then
            local learned = ns.db.learned[id]
            local i = type(learned) == "table" and learned.i
            if type(i) == "table" then Put(i.map, i.x, i.y, id) end
        else
            Put(row[F.map], row[F.x], row[F.y], id)
            for _, spot in ipairs(row[F.spots] or {}) do Put(spot[1], spot[2], spot[3], id) end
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
local function Shown(id, row, level, grey)
    if ns.Lore.StatusOf(id) ~= ns.Lore.AVAILABLE then return false end
    local name, group = ns.Lore.Zone(row[F.zone])
    if DUNGEON_GROUPS[group] and not ns.db.mapDungeons then return false end
    if not ns.db.mapPvP and IsPvP(row, name, group) then return false end
    if not ns.db.mapGrey and row[F.level] and row[F.level] > 0 and level - row[F.level] > grey then return false end
    -- A tracked quest has its own marker there already.
    if ns.db.trackMap and ns.Track.IsTracked(id) then return false end
    return true
end

local function Sorted(a, b)
    local Lore = ns.Lore
    local la, lb = Lore.Row(a)[F.level] or 0, Lore.Row(b)[F.level] or 0
    if la ~= lb then return la < lb end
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
    if not indexed then Index() end
    local spots = byMap[mapID]
    if not spots then return end
    local level, grey = UnitLevel("player") or 0, GreyRange()
    for key, spot in pairs(spots) do
        local list
        for i = 1, #spot do
            local id = spot[i]
            local row = Lore.Row(id)
            if row and Shown(id, row, level, grey) then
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

local function Colored(id)
    local Lore = ns.Lore
    local row = Lore.Row(id)
    local level = row[F.level]
    local color = level and level > 0 and GetQuestDifficultyColor and GetQuestDifficultyColor(level)
    local text = (level and level > 0 and ("[%d] "):format(level) or "") .. (Lore.Name(id) or ("Quest " .. id))
    local name, group = Lore.Zone(row[F.zone])
    if DUNGEON_GROUPS[group] or group == PVP_GROUP then text = text .. " |cff9a9a9a(" .. name .. ")|r" end
    if color then
        return ("|cff%02x%02x%02x%s|r"):format(color.r * 255, color.g * 255, color.b * 255, text)
    end
    return text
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

local function Next(pin)
    local list = pin.quests
    local at = nextAt[list.key]
    if type(at) ~= "number" or at > #list then at = 1 end
    return at
end

local function Enter(pin)
    local list = pin.quests
    if not list then return end
    local lines, at = {}, Next(pin)
    local giver = Giver(list[1])
    if giver then lines[1] = "|cffffffff" .. giver .. "|r" end
    local title
    if #list == 1 then
        title = Colored(list[1])
    else
        title = ("%d quests to pick up"):format(#list)
        for i = 1, math.min(#list, LISTED) do
            lines[#lines + 1] = (i == at and "> " or "   ") .. Colored(list[i])
        end
        if #list > LISTED then
            if at > LISTED then lines[#lines + 1] = "> " .. Colored(list[at]) end
            lines[#lines + 1] = ("   and %d more"):format(#list - LISTED - (at > LISTED and 1 or 0))
        end
    end
    lines[#lines + 1] = #list == 1 and "|cff9a9a9aClick: its page in Lorebound|r"
        or "|cff9a9a9aClick: the page of the one marked >, then the next|r"
    FrogLib.MapPins.Tip(pin, title, lines)
end

local function Click(pin)
    local list = pin.quests
    if not list then return end
    local at = Next(pin)
    nextAt[list.key] = at % #list + 1
    Map.Open(list[at])
    -- The marker moves on, if the pin still shows that spot (opening the journal can draw the pins again).
    if #list > 1 and pin.quests == list and pin:IsShown() then Enter(pin) end
end

local function MakePin(parent)
    local pin = CreateFrame("Button", nil, parent)
    pin:SetSize(SIZE, SIZE)
    pin.texture = pin:CreateTexture(nil, "OVERLAY")
    pin.texture:SetAllPoints()
    pin.texture:SetTexture(ICON)
    pin:SetScript("OnEnter", Enter)
    pin:SetScript("OnLeave", function(self) FrogLib.MapPins.HideTip(self) end)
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

-- Drawn again (soon, for a burst of quest log changes) if the map is open, else the next time it opens.
local function Later()
    stale = true
    ns.Lore.fresh = false
    if not pins or refreshTimer then return end
    refreshTimer = C_Timer.NewTimer(0.3, function()
        refreshTimer = nil
        pins:Refresh()
    end)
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

-- A quest learned in game, or tracked or untracked: drawn again.
function Map.Changed()
    indexed = false
    if pins then pins:Refresh() end
end

events:RegisterEvent("PLAYER_LOGIN")
events:SetScript("OnEvent", function(_, event)
    if event == "PLAYER_LOGIN" then
        events:UnregisterEvent("PLAYER_LOGIN")
        Map.Settings()
    else
        Later()
    end
end)
