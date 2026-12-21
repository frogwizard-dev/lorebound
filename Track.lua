local _, ns = ...

-- Tracked quests: Track on a quest's page keeps it tracked until you pick it up. Each tracked quest gets a raid
-- marker of its own (star, circle, diamond, triangle, moon, square, then round again), and the way to its giver
-- shows with it: an arrow to follow (to the nearest tracked giver), its marker on the minimap (at the rim while out of
-- range) and on the world map, and over the giver's nameplate once it has one. Kept per character with what showing
-- it needs (the giver's name, map, spot and creature IDs), so the quest list never loads for it.
--
-- The giver's marker is a frame of ours over its nameplate, never the game's raid marker: Forever keeps
-- SetRaidTarget for Blizzard's own UI (a keypress on its secure button), and an addon calling it gets the "blocked
-- from an action" box. Nothing of Blizzard's is changed: the arrow is FrogLib's, the minimap markers are frames of
-- ours on the minimap, the world map's are FrogLib MapPins (frames of ours on its canvas, never the map's own pins),
-- and the nameplate one is a child frame of ours with no keys set on the plate. Nothing is made or runs until a quest
-- is tracked.

local Track = {}
ns.Track = Track

local F = ns.F
local MARKERS = 6      -- star to square: cross and skull are for killing
local TICK = 0.05      -- the minimap markers and the arrow's choice of giver, while something's tracked
local EDGE = 7         -- how far in from the minimap's rim a marker out of range sits
local OUTSIDE = 0.8    -- and its size there
local WORLD = "worldmap" -- MapPins' kind
local ICON = 22        -- the marker over a giver's nameplate
local issecret = FrogLib.issecret

local places = {}      -- [questID] = { north, west, instance }: its giver in the world, or false where unknown
local mapInstances = {} -- [uiMapID] = the instance (continent) a map is on, or false
local byCreature = {}  -- [creature ID] = a questID whose giver it is
local byName = {}      -- [name] = a questID, for givers known only by name (learned in game, or reported)
local icons = {}       -- [nameplate unit] = our marker over that plate
local spare = {}       -- markers no plate has now
local arrow, mapPins, ticker
local minimapStars = {}
local pointed          -- the questID the arrow shows
local events = CreateFrame("Frame")

local function Saved() return ns.charDB.tracked end

local function MarkerTexture(index)
    return "Interface\\TargetingFrame\\UI-RaidTargetingIcon_" .. (index or 1)
end

-- A tracked quest's saved entry, if it's sound (the saved file can be damaged or edited by hand).
local function Valid(entry)
    return type(entry) == "table" and type(entry.m) == "number" and type(entry.x) == "number"
        and type(entry.y) == "number"
end

local function MarkerOf(entry)
    local index = entry and entry.r
    return type(index) == "number" and index >= 1 and index <= MARKERS and index or 1
end

-- The marker for a quest tracked now: the first no tracked quest has, else the one fewest have.
local function FreeMarker()
    local used = {}
    for _, entry in pairs(Saved()) do
        local index = MarkerOf(entry)
        used[index] = (used[index] or 0) + 1
    end
    local best
    for index = 1, MARKERS do
        if not used[index] then return index end
        if not best or used[index] < used[best] then best = index end
    end
    return best
end

-- Where the giver stands in the world (UnitPosition's order: north, west, instance), worked out once.
local function Place(id, entry)
    local place = places[id]
    if place == nil then
        place = false
        local ok, instance, position = pcall(C_Map.GetWorldPosFromMapPos, entry.m,
            CreateVector2D(entry.x / 100, entry.y / 100))
        if ok and position then
            local north, west = position:GetXY()
            if north and west then place = { north, west, instance } end
        end
        places[id] = place
    end
    return place or nil
end

local function MapName(mapID)
    local info = C_Map.GetMapInfo(mapID)
    return info and info.name or "?"
end

------------------------------------------------------------------------------
-- What can be tracked
------------------------------------------------------------------------------

-- A quest's giver as a tracked entry would keep it: { q = quest, n = giver, m = map, x, y (percent), ids = { creature
-- IDs } }, or nil when there's no one spot to send anyone (an item starts it, or the list has no place).
function Track.Giver(id)
    local Lore = ns.Lore
    local row = Lore.Row(id)
    if not row then return nil end
    if Lore.IsLearned(id) then
        local learned = ns.db.learned[id]
        local i = type(learned) == "table" and learned.i
        if type(i) ~= "table" or not (i.map and i.x and i.y) then return nil end
        return { q = row[F.name], n = i.giverName, m = i.map, x = i.x, y = i.y,
            ids = type(i.giver) == "number" and { i.giver } or nil }
    end
    if row[F.starterKind] == 3 or not (row[F.map] and row[F.x] and row[F.y]) then return nil end
    local ids = row[F.starterIDs]
    if type(ids) == "number" then
        ids = { ids }
    elseif type(ids) == "table" then
        ids = { unpack(ids) }
    else
        ids = nil
    end
    return { q = row[F.name], n = row[F.starter], m = row[F.map], x = row[F.x], y = row[F.y], ids = ids }
end

function Track.IsTracked(id)
    return ns.charDB ~= nil and id ~= nil and Saved()[id] ~= nil
end

-- Whether Track is offered for a quest: one with a giver's spot that's still to pick up (now or later).
function Track.CanTrack(id)
    local state = ns.Lore.StatusOf(id)
    return (state == ns.Lore.AVAILABLE or state == ns.Lore.LATER) and Track.Giver(id) ~= nil
end

------------------------------------------------------------------------------
-- The marker over the giver's nameplate
------------------------------------------------------------------------------

-- The tracked quest a unit gives, if it's a giver of one.
local function QuestOf(unit)
    local guid = UnitGUID(unit)
    if not guid or issecret(guid) then return nil end
    local kind, _, _, _, _, creature = strsplit("-", guid)
    if kind ~= "Creature" and kind ~= "Vehicle" then return nil end
    local quest = byCreature[tonumber(creature)]
    if not quest and next(byName) then
        local name = UnitName(unit)
        if name and not issecret(name) then quest = byName[name] end
    end
    return quest
end

local function Unmark(unit)
    local icon = icons[unit]
    if not icon then return end
    icons[unit] = nil
    icon:Hide()
    icon:ClearAllPoints()
    icon:SetParent(nil)
    spare[#spare + 1] = icon
end

-- A nameplate that came into view: our marker over it when its unit gives a tracked quest.
local function MarkPlate(unit)
    local quest = QuestOf(unit)
    local base = quest and C_NamePlate.GetNamePlateForUnit(unit)
    if not base or base:IsForbidden() then
        Unmark(unit)
        return
    end
    local icon = icons[unit] or table.remove(spare)
    if not icon then
        icon = CreateFrame("Frame")
        icon:SetSize(ICON, ICON)
        icon.texture = icon:CreateTexture(nil, "OVERLAY")
        icon.texture:SetAllPoints()
    end
    icons[unit] = icon
    icon:SetParent(base)
    icon:ClearAllPoints()
    -- Above the giver's name (read, never changed), else above the plate: no plate sizes are read (they can be secret).
    local name = base.UnitFrame and base.UnitFrame.name
    icon:SetPoint("BOTTOM", name or base, "TOP", 0, 2)
    icon.texture:SetTexture(MarkerTexture(MarkerOf(Saved()[quest])))
    icon:Show()
end

-- Every nameplate in view looked at again (what's tracked or the setting changed); on false, every marker off.
local function MarkPlates(on)
    for unit in pairs(icons) do Unmark(unit) end
    events:UnregisterEvent("NAME_PLATE_UNIT_ADDED")
    events:UnregisterEvent("NAME_PLATE_UNIT_REMOVED")
    if not on then return end
    events:RegisterEvent("NAME_PLATE_UNIT_ADDED")
    events:RegisterEvent("NAME_PLATE_UNIT_REMOVED")
    for i = 1, 40 do
        local unit = "nameplate" .. i
        if UnitExists(unit) then MarkPlate(unit) end
    end
end

------------------------------------------------------------------------------
-- The arrow, and the markers on the minimap
------------------------------------------------------------------------------

local function ArrowEnter(frame)
    local entry = pointed and Saved()[pointed]
    if not entry then return end
    GameTooltip:SetOwner(frame, "ANCHOR_RIGHT")
    GameTooltip:SetText(entry.q or ("Quest " .. pointed))
    GameTooltip:AddLine(("%s, %s"):format(entry.n or "Quest giver", MapName(entry.m)), 1, 1, 1)
    GameTooltip:AddLine("Drag to move it. Shift-right-click: stop tracking this quest.", 0.7, 0.7, 0.7, true)
    GameTooltip:Show()
end

local function MakeArrow()
    arrow = FrogLib.Arrow.New("LoreboundArrow", {
        point = function() return ns.db.arrowPoint end,
        save = function(point) ns.db.arrowPoint = point end,
    })
    arrow.frame:SetScript("OnMouseUp", function(_, button)
        if button == "RightButton" and IsShiftKeyDown() and pointed then
            GameTooltip:Hide()
            Track.Set(pointed, false)
        end
    end)
    arrow.frame:SetScript("OnEnter", ArrowEnter)
    arrow.frame:SetScript("OnLeave", GameTooltip_Hide)
end

-- The arrow on a tracked quest's giver (the nearest on your continent, else any, as "in <zone>"); hidden where
-- there's nothing to show, so it doesn't take the mouse there either.
local function Point(id, here)
    pointed = id
    local entry = id and Saved()[id]
    local place = entry and Place(id, entry)
    if not (place and here) then
        arrow:SetTarget(nil)
        arrow.frame:Hide()
        return
    end
    arrow:Elsewhere(("%s is in %s"):format(entry.n or "The giver", MapName(entry.m)))
    arrow:SetTarget(place[1], place[2], place[3], ("%s: %s"):format(entry.n or "Quest giver", entry.q or "?"))
    arrow.frame:Show()
end

local function StarEnter(star)
    local entry = star.quest and Saved()[star.quest]
    if not entry then return end
    GameTooltip:SetOwner(star, "ANCHOR_RIGHT")
    GameTooltip:SetText(entry.q or ("Quest " .. star.quest))
    GameTooltip:AddLine(entry.n or "Quest giver", 1, 1, 1)
    GameTooltip:Show()
end

local function MinimapStar(i)
    local star = minimapStars[i]
    if not star then
        star = CreateFrame("Frame", nil, Minimap)
        star:SetSize(14, 14)
        star:SetFrameLevel(Minimap:GetFrameLevel() + 6)
        star.texture = star:CreateTexture(nil, "OVERLAY")
        star.texture:SetAllPoints()
        star:SetMouseMotionEnabled(true) -- its tooltip on hover; clicks go on to the minimap (pings)
        if star.SetMouseClickEnabled then star:SetMouseClickEnabled(false) end
        star:SetScript("OnEnter", StarEnter)
        star:SetScript("OnLeave", GameTooltip_Hide)
        minimapStars[i] = star
    end
    return star
end

local function HideStars(from)
    for i = from, #minimapStars do minimapStars[i]:Hide() end
end

local last = {} -- where you were, which way you faced and the minimap's scale at the last tick
local stale = true

local function Tick()
    local View = FrogLib.MinimapView
    local north, west, instance = View.Player()
    local showStars = ns.db.trackMinimap
    local scale, radius, rotating, facing, square
    if showStars and north then scale, radius, rotating, facing, square = View.Read() end
    if not stale and north == last[1] and west == last[2] and instance == last[3] and scale == last[4]
        and facing == last[5] then
        return
    end
    stale = false
    last[1], last[2], last[3], last[4], last[5] = north, west, instance, scale, facing
    local nearest, nearestDistance, anyID
    local shown = 0
    for id, entry in pairs(Saved()) do
        anyID = anyID or id
        local place = Place(id, entry)
        if place and north and place[3] == instance then
            local ahead, across = place[1] - north, place[2] - west
            local distance = ahead * ahead + across * across
            if not nearestDistance or distance < nearestDistance then nearest, nearestDistance = id, distance end
            if scale then
                local x, y = View.Offset(ahead, across, scale, rotating, facing)
                local room = radius - EDGE
                local far
                if square then
                    far = math.max(math.abs(x), math.abs(y))
                else
                    far = math.sqrt(x * x + y * y)
                end
                local outside = far > room
                if outside and far > 0 then x, y = x * room / far, y * room / far end
                local size = outside and OUTSIDE or 1
                shown = shown + 1
                local star = MinimapStar(shown)
                star.quest = id
                star.texture:SetTexture(MarkerTexture(MarkerOf(entry)))
                star:SetScale(size)
                star:SetAlpha(outside and 0.7 or 1)
                star:ClearAllPoints()
                star:SetPoint("CENTER", Minimap, "CENTER", x / size, y / size) -- offsets are in its own scale
                star:Show()
            end
        end
    end
    HideStars(shown + 1)
    if arrow and ns.db.trackArrow then
        local want = nearest or (pointed and Saved()[pointed] and pointed) or anyID
        if want ~= pointed or not north or not arrow.frame:IsShown() then Point(want, north ~= nil) end
    end
end

------------------------------------------------------------------------------
-- The world map
------------------------------------------------------------------------------

-- The instance (continent) a map is on, or nil.
local function MapInstance(mapID)
    local known = mapInstances[mapID]
    if known == nil then
        local ok, instance = pcall(C_Map.GetWorldPosFromMapPos, mapID, CreateVector2D(0.5, 0.5))
        known = ok and instance or false
        mapInstances[mapID] = known
    end
    return known or nil
end

-- A tracked giver's spot on the map shown (0-1), or nil when it isn't on it.
local function OnMap(id, entry, mapID)
    if entry.m == mapID then return entry.x / 100, entry.y / 100 end
    local place = Place(id, entry)
    if not place or MapInstance(mapID) ~= place[3] then return end
    local ok, _, position = pcall(C_Map.GetMapPosFromWorldPos, place[3], CreateVector2D(place[1], place[2]), mapID)
    if not ok or not position then return end
    local x, y = position:GetXY()
    if x and y and x >= 0 and x <= 1 and y >= 0 and y <= 1 then return x, y end
end

local function MapPinEnter(pin)
    local entry = pin.quest and Saved()[pin.quest]
    if not entry then return end
    FrogLib.MapPins.Tip(pin, entry.q or ("Quest " .. pin.quest),
        { entry.n or "Quest giver", "|cff9a9a9aClick: its page in Lorebound|r" })
end

local function MakeMapPin(parent)
    local pin = CreateFrame("Button", nil, parent)
    pin:SetSize(18, 18)
    pin.texture = pin:CreateTexture(nil, "OVERLAY")
    pin.texture:SetAllPoints()
    pin:SetScript("OnEnter", MapPinEnter)
    pin:SetScript("OnLeave", function(self) FrogLib.MapPins.HideTip(self) end)
    pin:SetScript("OnClick", function(self) Track.Open(self.quest) end)
    return pin
end

local function MakeMapPins()
    mapPins = FrogLib.MapPins.New({
        level = "PIN_FRAME_LEVEL_AREA_POI",
        kinds = {
            [WORLD] = {
                Create = MakeMapPin,
                Setup = function(pin, id)
                    pin.quest = id
                    pin.texture:SetTexture(MarkerTexture(MarkerOf(Saved()[id])))
                end,
                screen = true,
                pass = "RightButton", -- right-click still zooms the map out
            },
        },
        Draw = function(set, mapID)
            for id, entry in pairs(Saved()) do
                local x, y = OnMap(id, entry, mapID)
                if x then set:Add(WORLD, x, y, id) end
            end
        end,
        pad = true,
    })
end

------------------------------------------------------------------------------
-- Keeping it all in step
------------------------------------------------------------------------------

-- Indexes, the arrow, the markers and the events for what's tracked and the settings: run after any change.
function Track.Update()
    if not ns.charDB then return end
    wipe(places)
    wipe(byCreature)
    wipe(byName)
    local saved, any = Saved(), false
    for id, entry in pairs(saved) do
        if type(id) ~= "number" or not Valid(entry) then
            saved[id] = nil
        else
            any = true
            local ids = type(entry.ids) == "table" and entry.ids or nil
            if ids and #ids > 0 then
                for _, creature in ipairs(ids) do
                    if type(creature) == "number" then byCreature[creature] = id end
                end
            elseif type(entry.n) == "string" then
                byName[entry.n] = id
            end
        end
    end
    MarkPlates(any and ns.db.trackMarker)
    if any then
        events:RegisterEvent("QUEST_ACCEPTED")
    else
        events:UnregisterEvent("QUEST_ACCEPTED")
    end
    -- The arrow and the minimap markers, on one ticker.
    local wantArrow = any and ns.db.trackArrow
    if wantArrow and not arrow then MakeArrow() end
    if arrow then
        if pointed and not saved[pointed] then pointed = nil end
        if not wantArrow then arrow.frame:Hide() end
    end
    stale = true
    if any and (wantArrow or ns.db.trackMinimap) then
        ticker = ticker or C_Timer.NewTicker(TICK, Tick)
        Tick()
    else
        if ticker then ticker:Cancel() end
        ticker = nil
    end
    if not (any and ns.db.trackMinimap) then HideStars(1) end
    -- The world map's markers.
    local wantMap = any and ns.db.trackMap
    if wantMap and not mapPins then MakeMapPins() end
    if mapPins then
        mapPins:Enable(wantMap)
        if wantMap then mapPins:Refresh() end
    end
    if ns.Journal.frame then ns.Journal:Schedule() end -- the list's markers and the buttons
    ns.Map.Changed() -- a tracked quest's "!" gives way to its marker
end

-- Tracked (on true: a quest still to pick up) or not; returns whether it's tracked now.
function Track.Set(id, on)
    if not (ns.charDB and id) then return false end
    if on then
        if not Track.CanTrack(id) then return Track.IsTracked(id) end
        local entry = Track.Giver(id)
        if not entry then return false end
        entry.r = Saved()[id] and Saved()[id].r or FreeMarker()
        Saved()[id] = entry
    else
        Saved()[id] = nil
    end
    Track.Update()
    return on and true or false
end

function Track.Toggle(id)
    return Track.Set(id, not Track.IsTracked(id))
end

-- A setting changed (the journal's settings).
function Track.Settings()
    Track.Update()
end

-- Nothing tracked any more (/lb untrack).
function Track.Clear()
    if not ns.charDB then return end
    wipe(Saved())
    Track.Update()
end

-- The arrow back where its saved place says (Journal:ResetWindow).
function Track.PlaceArrow()
    if arrow then arrow:Place() end
end

-- The quest's page in the journal (a world map marker's click).
function Track.Open(id)
    ns.Map.Open(id)
end

-- Tracked quests the journal finds done, in your log, locked out or not yours any more: untracked.
function Track.Prune()
    if not ns.charDB or not next(Saved()) then return end
    local Lore, gone = ns.Lore, false
    for id in pairs(Saved()) do
        local state = Lore.Row(id) and Lore.StatusOf(id)
        if state and state ~= Lore.AVAILABLE and state ~= Lore.LATER then
            Saved()[id] = nil
            gone = true
        end
    end
    if gone then Track.Update() end
end

-- The quest name with its marker before it, for the journal's rows of tracked quests.
function Track.Starred(id, text)
    local entry = ns.charDB and Saved()[id]
    if entry then return ("|T%s:0|t %s"):format(MarkerTexture(MarkerOf(entry)), text) end
    return text
end

events:RegisterEvent("PLAYER_ENTERING_WORLD")
events:SetScript("OnEvent", function(_, event, arg1, arg2)
    if event == "NAME_PLATE_UNIT_ADDED" then
        MarkPlate(arg1)
    elseif event == "NAME_PLATE_UNIT_REMOVED" then
        Unmark(arg1)
    elseif event == "QUEST_ACCEPTED" then
        local id = arg2 or arg1 -- (questID), or (logIndex, questID) on older clients
        if Track.IsTracked(id) then
            Saved()[id] = nil
            Track.Update()
        end
    elseif event == "PLAYER_ENTERING_WORLD" then
        events:UnregisterEvent("PLAYER_ENTERING_WORLD")
        -- Done or picked up since (another addon's window, another login): untracked without loading the list.
        local saved = Saved()
        for id in pairs(saved) do
            if type(id) == "number" and (C_QuestLog.IsQuestFlaggedCompleted(id)
                or (C_QuestLog.GetLogIndexForQuestID and C_QuestLog.GetLogIndexForQuestID(id))) then
                saved[id] = nil
            end
        end
        if next(saved) then Track.Update() end
    end
end)
