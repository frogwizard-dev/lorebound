# Lorebound

## 0.3.27

- Quest list update: 12 quests added, 0 removed (4691 in all).

## 0.3.26

- **Quests for one reputation**: pick a faction under the search box (or in the settings, on a gamepad) and the zone
  list, each zone's quests, the search and the world map's "!" keep to the quests that raise it, with each one's
  amount beside it. The zone list counts that faction's quests done in each zone; your rings and badges still count
  every quest. Pick "Any reputation" for everything again. Thanks to the player who asked for it.

## 0.3.25

- **What quest givers told your journal now lasts through updates.** Each weekly quest list update used to forget
  it, along with the differences waiting in your Share quests code. Now each stays until a new list agrees with what
  the giver said, so nothing you haven't shared is lost however often you update.
- **On a gamepad, hold D-pad left over a "!"** on the world map to see its chain and what it opens up, as Shift does
  with a mouse. The tooltip no longer says to click on a gamepad, as A moves the map instead.

## 0.3.24

- **The world map's "!" and tracked quests' markers show over OpenMap's map.** With OpenMap installed, its stitched
  world map covered them. Thanks to the player who reported it.
- **A "!" on the world map tells you more**: point at one for the quest's objective, its step in its chain and how
  many quests it opens up. Hold Shift for the whole chain (steps you've done ticked, this one marked) and the quests
  that need it first. Thanks to the player who asked for it.
- The What's new box now shows the weekly quest list updates too.
- Escape closes the journal and the share window with a key handler of their own instead of the game's list of
  windows to close, which ran Blizzard's other windows' closing as Lorebound's and could leave them blocked later.
  Escape still closes them, but not in a fight, and the journal stays open when a Blizzard window opens.

## 0.3.23

- Quest list update: 11 quests added, 233 removed (4679 in all).
- Quests from content phases Forever hasn't opened yet (Molten Core, Blackwing Lair, Zul'Gurub, Ahn'Qiraj and more) leave the list for now, as Questie hides them too. They come back by themselves once Forever opens their phase.

## 0.3.22

- **Quests to pick up, on the world map**: open the map on any zone and a "!" shows where each quest you can pick up
  now is given, whichever zone the journal files it under (Dun Morogh's map shows the quests given in Dun Morogh,
  even ones that send you elsewhere). A quest an item starts has its "!" in the middle of where the item drops. Point
  at a "!" to see the quest, or every quest given there. Click it to open that quest's page in Lorebound; where a
  giver has several, each click opens the next. Turn it off, or choose whether dungeon and raid quests, PvP quests and
  grey quests (far below your level) show, in the journal's settings. `/lb map` turns it on or off. PvP and grey quests
  are hidden to start with. Thanks to the player who asked for it.
- **Quest givers in more than one place** (one NPC standing in several spots, or several NPCs giving the same quest)
  now get a "!" at each spot on the world map.
- **Lonebrow's Journal** (Thousand Needles) shows where the journal is now: on the body at 31.3, 28.1, south of the
  Great Lift. Forever moved it there in November. Thanks to the player who reported it.

## 0.3.21

- **No more "Lorebound has been blocked" box when you reach a tracked quest's giver.** Lorebound put the quest's
  raid marker on the giver once it was near, but Forever only lets Blizzard's own UI place raid markers, so the game
  stopped it and showed that box. Lorebound now draws the marker itself, over the giver's nameplate, so it shows the
  same but no real raid marker is placed. You only see it while the giver has a nameplate: turn on friendly NPC
  nameplates in the game's Nameplates options if you don't see one. Thanks to the player who reported it.

## 0.3.20

- **Quest givers keep the list honest**: when you talk to a quest giver, Lorebound checks what it offers you against
  its list, and your journal corrects itself on the spot. A quest it offers shows as available ("Offered to you by
  ..."), even where the list said you were locked out. A quest only that giver gives, missing from what it offers,
  moves to Out of reach for now ("Not offered by ... when you spoke to them", or "... once you'd done ..., so you've
  gone past it" where you've done a quest that comes after it). Like the quests there that need a higher level, it
  counts toward a zone's silver badge but not its gold. A line in chat tells you when your journal changes. Each
  correction holds until a quest linked to it changes, and one for a quest a giver left out also ends when Lorebound
  updates.
- **Out of reach for now** is the new name for the journal's At a higher level, as it also holds quests a giver left
  out. Rings, banners and the website say it too.
- **Share what quest givers said**: where a giver and the list disagree, it joins Share quests on the journal's
  overview, to paste at lb.frogwizard.net/report like the rest, so the list gets fixed for everyone. Nothing is sent
  by itself. The line holds the quest, the giver, your level, race, class and faction, and the linked quests you've
  done or have in your log, never your name.
- **Assisting Arch Druid Runetotem** from Orgrimmar now works like its Thunder Bluff and Undercity copies. It shows
  for orcs and trolls only, with its giver (Innkeeper Gryshka) on the map. It counts as done once you've done Un'Goro
  Soil or another city's copy. Before, it had no giver, showed for every Horde race, and stayed available after
  Un'Goro Soil.

## 0.3.19

- **Trek to Ashenvale** no longer shows as available once you've done Raene's Cleansing. It only sends you to
  Raene, so Sentinel Selarin stops offering it after that. It now counts as done, and as locked out while Raene's
  Cleansing is in your log. Thanks to the player who reported it.

## 0.3.18

- **Track a quest**: a Track button on a quest's page (and on its giver's map; Y with a controller) shows the way to
  its giver until you pick the quest up. Each tracked quest gets a raid marker of its own (star, circle, diamond...),
  and shows it in four places:
  - an arrow to follow, which you can drag anywhere (Shift-right-click it to stop tracking);
  - the minimap, at the edge while the giver is out of range;
  - the world map, where clicking the marker opens the quest's page;
  - the giver itself once it's near: your target, under the mouse, or its nameplate. A marker already on something
    else in view (a mob your group marked) is left alone.

  Each can be turned off in the settings. Tracked quests show their marker in the quest list, and /lb untrack stops
  them all.
- **Which quests lock each other out, and which come first, as Questie knows them now**: Lorebound's quest links came
  from a copy of QuestieDB's Forever data from November. They now follow QuestieDB's current Forever corrections,
  checked every week: which quests shut each other out, which come first, chains, breadcrumbs, races, classes and
  levels, on hundreds of quests.
- **New reasons a quest waits**: "Once you've picked up..." (a quest you only need in your log, not done), "Once ...
  is out of your log" (a quest that's off while another is in your log), and the riding quests wait until you know
  riding. A Camping 101 quest counts as done once you know what it teaches. The quest page lists these links too.
- **27 quests added**: An Epic Ride for Humans and Trolls, Field of Honor weeks 3, 5 and 6, Conquering the Isles,
  Brawl at the Maul, You're Hired! and Special Deliveries, three rogue quests from level 45 and more. In Demand -
  Ancient Elven Curiosities is left out now that it's repeatable.

## 0.3.17

- **What's new box**: the first login after an update shows what changed since the version you last played, in a
  box you close with Escape (with the gamepad interface on, one line in chat instead). Nothing on a new install,
  and in a fight it waits until it's over. The weekly quest list updates stay quiet: their notes join the next
  update that has its own.

## 0.3.16

- **Forever's Dungeon Set quests**: Just Compensation, Anthion's Parting Words and Saving the Best for Last, one
  for each class on each side, are in the list again (45 quests). 0.3.14 took out the old Classic versions that
  Forever replaced, but the new ones weren't in Lorebound's sources until now: they come from QuestieDB, Questie's
  quest database. Also new: Karolek and A Quick Craft in Orgrimmar, Field of Honor: Week 4 and Darkspear's
  Advanced Care Package.
- **Givers, objectives and places for 12 quests** the list only knew by name: An Earnest Proposition and the
  Dungeon Set quests it already had. They now show only to their own class, where every class saw them before.
- **Dungeon Set chains start where everyone starts**: "In Search of Anthion" opens its chain (part 1 of 8), and
  each class's own version of Just Compensation stands on its own before it, rather than one class's version
  heading or ending the chain for everyone.

## 0.3.15

- **Forever's own text on 53 more quest pages**, shared by a player: Northshire's stolen books, the start of
  Zephras Isle (Thendal Grove and Shen'dar Village), the Ruins of Lordaeron, Hillsbrad's Horde quests from Tarren
  Mill and others. These pages showed Classic's text, or none, where Forever rewrote the quest.
- **Quest givers address you by your own class and race** on shared pages: "My time is short, druid" now names
  your class, not the class of the player who shared the text. Class and race read as the game writes them, in
  lower case, and a Skyborne is "skyborne" rather than "Windshaper Skyborne".
- **Your name on the pages of quests you've read**: where the quest giver says your name, the page showed "$N".

## 0.3.14

- Quest list update: 2 quests added, 66 removed (4826 in all).

## 0.3.13

- **Badges in two steps, silver then gold**: a zone's badge turns silver once every quest open to you is done,
  so quests far above your level no longer hold it back (as long as they're no more than half the zone's). A
  level-10 night elf can earn Teldrassil's badge without waiting for Tyrande and Remulos at 60. It turns gold,
  with a second fanfare, once every quest is done. If both happen on the same turn-in, you get one celebration.
  Continents' crests and the Lorebound Seal work the same way. Badges you already have are gold.
- **A badge is never taken back**: when a level up opens a quest, the ring shows the gap again and the badge
  keeps its step with a "+1" at its corner.
- **"At a higher level"**: quests that wait only on your level now have their own section under Coming up. They
  show as a faint arc at a ring's end while silver is within reach, so the fill meeting the arc means silver.
- **Quest chains from other zones**: a chain that starts somewhere else now shows only its steps in this zone,
  under a heading that says where it starts. Eagle's Fist in Loch Modan reads "Stepping Stones, starts in The
  Barrens" with Part 4 of 5 under it, instead of every step from four zones. Click the heading for the whole
  chain.
- **The website** shows silver and gold badges, the faint arcs and where a chain starts.

## 0.3.12

- **One copy of quests given in every starting area or capital**: Camping 101 (one per profession), The
  Adventurer, A Call to Arms: The Plaguelands!, the riding quests and others are offered in several homes, and
  only one copy can ever be done. You now see the copy in your own race's home: a dwarf gets Camping 101: Alchemy
  in Ironforge, not in Dolanaar as well. Another home's copy still shows if you pick it up there.
- **Minimum levels for Forever's newest quests**: 189 quests, most of Mount Hyjal's, had none, so they showed as
  open at any level. Praise, a level-58 quest, showed as open to a level-26 character in Redridge.
- **Quests filed in the game's own zone**: 36 quests the list placed where their giver stands now sit in the zone
  the game files them under. Praise (a breadcrumb to Mount Hyjal) moved from Redridge and Thousand Needles to
  Mount Hyjal, and Alcaz Prison's quests from Dustwallow Marsh and the capitals to Alcaz Prison.

## 0.3.11

- **Tidier code**: the journal's search reads more plainly inside. Nothing changes in game.

## 0.3.10

- **Search shows whole quest chains**: a quest that is part of a chain now comes up with the chain's heading,
  its dots and "x of y done", and every step in order. The steps that matched your search are highlighted.
  Searching "Stolen Silver" used to show only that quest, with a small "After Raptor Thieves" under it.
- **Unfinished quests removed**: seven quests that can't be done were keeping zone badges out of reach.
  Zephras Isle had Welcome! (the Collector's Edition gift), Violent Winds (Temp Disabled), Hopping Helpers and
  Valanaar Vintages. The Darkspear Islands had three Care Package quests.
- **Fixed**: opening some quest pages with item rewards (The Ancient Hilt) caused an error.

## 0.3.9

- Quest list update: 7 quests added, 3 removed (4897 in all).

## 0.3.8

- **Riding has its own category**: Learning to Ride, the first-mount quests, Swift as the Wind and An Epic Ride
  are now under Other, Riding. Starting zones like Dun Morogh no longer wait on level 40 and 60 riding quests
  before they can be finished.
- **Quest items on the quest page**: a quest that starts from an item shows the item (hover it for its tooltip)
  and lists the mobs it drops from, or the chest it's found in or the vendor who sells it. The button under it is
  now Show where it drops: the zone map with a dot on every spawn. The site's quest pages show the same.

## 0.3.7

- **Fold the quest list**: click a heading in a zone's quests to fold it. Section headings like "Available now"
  or "Done" stay folded in every zone; chain headings like "The Hunter's Way" fold to one line with its dots and
  count. Click again to open it. On a controller the D-pad stops on headings too, and A folds them.
- **Quests in your log always show**: whatever the quest data says about race, class or side, a quest you have
  is listed, counted and found by the search. A Skyborne druid's Trial of the Lake was missing because the old
  quest data names only Tauren and Night Elves for it.
- **Class quest chains for Forever's races**: once you're on a class chain the old data gives only to classic
  races (the druid's Trial of the Lake, Trial of the Sea Lion and Aquatic Form), its next steps show too. Quests
  Forever replaces with your race's own version (the Great Windborne Cat Spirit, the Skyborne's Moonglade) stay
  hidden.
- **Where quest items come from**: a quest started by an item now says where to get it, like "Empty Powder Keg:
  dropped by Rockjaw mobs in Dun Morogh" or "Chen's Empty Keg: picked up in The Barrens", on the quest list, the
  quest's page (with a map pin to go to) and the site. That's 125 quests; crafted items and the like have no
  source in the quest data.

## 0.3.6

- **Move the windows**: the journal moves when you drag its title bar, the big header across its top, a badge's
  close-up or a quest's page, and it stays where you leave it. Drag a turn-in toast and the toasts after it
  show up in the same spot (Test toast in the settings shows one to move). The Share quests window can be
  dragged as well. "Windows back to normal" in the settings puts the journal and the toast back.

## 0.3.5

- **A click opens the quest page**: clicking a quest in the journal (or A on a controller) opens its page straight away;
  the page now also says what the quest needs first and what it leads to.
- **203 more quests**: quests the quest data gives no zone at all, Forever's newest among them, were left out; they're
  now filed where their quest giver stands. Mount Hyjal gains 103, Shen'dralas 20 and Riverglades 17.
- **Rewards and notes from ForeverDungeonJournal**: its dungeon quests show Forever's own rewards (items, money,
  reputation, experience), its notes, and where each is picked up and handed in.
- **Gear rewards from OneForAll**: where nothing else says, a quest's page shows the gear OneForAll knows it gives
  ("Rewards include").
- **Needs first** on the quest page lists only the quests you can have, each once.
- **Rewards from Forever's own servers**: every quest's rewards were asked of the game itself, so 4,689 quests now
  show exactly what Forever gives: the choices (705 quests have them), the items you receive with their counts,
  money and experience, Forever's new items among them (Hogger now also offers an Apprentice Wizard's Gown; The
  Tempest's Weapons offers Lightning's Grasp, Tidebringer's Claw or Rage of the Storm, with an Elementalist's Guard).
  Opening the journal also reads your quest log's rewards, choices and all, and Share quests sends any Lorebound
  hasn't got.
- **Asking as you go**: a quest page whose rewards still aren't known asks the game straight away, and so do the
  quests of the zone you're looking at (one at a time, never in combat).
- **Chains as your character sees them**: a chain that starts with another race's version of a quest (Call of Air
  from Orgrimmar, for a Tauren) now starts with your own version (Thunder Bluff's) instead, and steps you can't
  have are left out, on the quest page's chain list and the journal's storylines alike. Steps are numbered as you
  see them, so the counts and dots add up.

## 0.3.4

- Quest list update: 0 quests added, 1 removed (4690 in all).

## 0.3.3

- **Fix**: finishing your own race's class quest could bring another race's version of it back. The game marks the
  other quest of an either-or pair done too (a Tauren who finishes Kranal Fiss's Call of Fire has the Skyborne's
  Sessaria Skystride quest marked done), and Lorebound took that as you choosing that version, showing its later
  steps as still to do. Now only a later step of that version, done or in your log, says you took it; otherwise the
  whole version stays out of your lists and counts.

## 0.3.2

- **Whole chains, wherever they start**: a zone's or dungeon's page shows every step of a chain it has a step in,
  the ones in other zones too (named in place of the quest giver), so a dungeon quest that's Part 4 of a chain begun
  outside it shows Parts 1 to 3 above it. Those steps still count in their own zones.

## 0.3.1

- **A toast you notice**: it slides down into place as it fades in, waits a beat, then its ring ticks up more
  slowly with the percentage counting, a soft pulse and a band of light across it when it lands. The +1 is bigger
  and gold. It stays 6 seconds, fades out gently, and holds while the mouse is over it.
- **Closing a ring is an event**: a bigger banner shows only the zone's name while its ring sweeps all the way round
  from empty, gathering speed. At the close the banner jolts, its border flashes gold, a halo and a flash burst,
  sparks fly, a gold starburst opens and turns behind the badge as it springs out, and the title becomes
  "... complete!" with the details following. It stays 10 seconds.
- **Fix**: the settings' Test fanfare showed the badge greyed out, as not earned yet; it now shows it as you'd earn it.

## 0.3.0

- **Quest chains as storylines**: a zone's chain now shows once, in the section of the step you're on, under a
  heading with its name, a dot for every step and how many are done. Below it every step of the chain in this zone,
  in order, joined by a line (green past the steps you've finished). A single step of a chain shows "Part 3 of 6".
  The Done filter still shows a chain you've started, in full.
- **Fix**: a saved setting of the wrong kind (a damaged or hand-edited saved variables file) could stop the journal
  opening; it now falls back to the default. A quest you'd met that was saved without its name or zone is dropped
  instead of stopping the journal loading.

## 0.2.0

- **Your race's class quests only**: where a class quest comes in one version per race (Call of Earth in Durotar,
  Mulgore and on Zephras Isle), the other races' versions are left out instead of showing as done or still to do.
  If you took another race's version, that one shows.
- **Share quest text**: Share quests (it was Share new quests) now also sends the Forever text you read for quests
  Lorebound only has Classic's text for, or none: about 1,700 quests that changed or are new in Forever. Text is
  kept with your character's name taken out from now on, and only that is shared (English clients). Once it's
  checked, the text joins those quests' pages for everyone, marked as players' text.
- **When you come back**: the quest page keeps what the quest giver says when you return, as it does the rest.
- **Lighter quest pages**: their text comes in three parts (Eastern Kingdoms, Kalimdor, and the rest), and only the
  part a quest is in loads, kept as text until a page is shown: about a fifth of the memory it took.
- **Fix**: a quest you'd met with a backtick in its name was left out of the code you shared.

## 0.1.0

- **The journal** (`/lb` or `/lorebound`, a key of your choice in Key Bindings > AddOns, LT + L3 on a
  controller, or the addon compartment): every zone down the left with its own ring, grouped by continent,
  dungeons, raids, class, professions, PvP and the rest. A zone's page shows three nested rings over the zone's map art:
  the zone, its continent and the whole Lorebound count, and its quests below: in your log, available now, coming up
  (and what for: a level, a quest first, reputation, a profession), done, and locked out.
- **Skipped and locked out**: a quest you only missed because you'd already gone further (a breadcrumb whose
  quest you did directly, a step whose next quest is done, one only there until a quest you've done, the other
  quest of a pair you can only do one of) counts as done, marked as such. Quests you're cut off from for good
  (anything that needs one of those, a level or reputation cap, a quest only while another is in your log) are
  locked out: left out of the
  count and hidden until you tick "Locked out", each with the reason. Worked out live from your completed
  quests and quest log.
- **Quest text**: open a quest in the list for its objective, the story text from the last time you read it at the
  quest giver (kept for every character), its turn-in text, who gives it and what it needs first.
- **Quest givers**: "Show quest giver" puts them on a map of the zone in the journal and a map pin link in chat; click
  the link to set the waypoint (Blizzard's own link, so nothing of ours touches the world map).
- **Quests the list hasn't got** are learned as you meet them (offered or accepted) and count in their zone from then on,
  with their quest giver (and where you stood), who takes them in, and the quest you'd just turned in there. The
  overview's "Share new quests" button gives you a code to copy and send, and `_tools/make_lore.py` adds pasted
  codes (`_tools/lore_reports`) to the next list.
- **Your progress on the web**: "Export to website" on the overview (or `/lb export`) makes a code of this character
  (every quest's status as the journal shows it, badges, name and realm) to paste at lb.frogwizard.net/me: rings,
  badges and every zone's quests with what's left and why, on a phone too. The site saves it to a private link with a
  QR code, and each newer export from the same browser updates that link. The site also browses every quest.
- **Dungeons**: each dungeon's quests on its own page (ForeverDungeonJournal's lists: wings together, quests given
  in towns that lead there), and Forever's new dungeons (Krol'dok Stronghold, the Drowned City, Blackmaw Hold,
  Alcaz Prison) with theirs. A badge in the badge case opens large to inspect, with its numbers and dates.
- **Toasts**: each quest turned in shows the zone's ring ticking up. Closing a ring (a zone, a continent, everything)
  gets a banner: the ring sweeps shut, a halo bursts, sparks fly and a fanfare plays.
- **Controller**: in the gamepad UI the journal takes the D-pad while it's open (up/down zones, right or A into the
  quests, A opens one, X shows its quest giver, Y locked out, LB/RB filters, B back and close), let go the moment a
  fight starts, through override bindings to Lorebound's own buttons only.
- **Overview**: a wall of every zone's ring, closed ones gold, and how many quests you've turned in today and this week.
- **Badges**, like a gym leader's: closing a zone's ring earns its badge, the zone's own map in a gold frame (a medal
  for a zone, a shield for a dungeon or battleground, a crest for a raid, a sigil with its icon for class and
  profession quests). Each continent earns its crest, and everything the Lorebound Seal. The overview's Badges
  tab is the badge case (ones still to earn greyed, with how far along you are), and the banner for a closed ring
  hands you the badge. Each character keeps its own, with the day it was earned.
- **Pinned zones**: right-click a zone (or the pin on its page, or X on a controller) to pin it to the top of the
  zone list and the overview.
- **The look**: every row of the zone list (zones and their groups) sits on its zone's own map, and every map
  Lorebound shows is fully revealed: each explorable sub-zone painted in, explored or not. The rings fill
  clockwise from twelve o'clock with round caps, a lighter leading end and a soft shadow under it, in ember,
  arcane and jade (gold once closed), with a pin, star and book on the big rings' start caps.
- The quest list (Lorebound_Data, 4,665 quests) loads only when needed. Made by `_tools/make_lore.py` from Zquest's
  QuestieDB export and Quest Completist's Forever data, checked against the game's own quest list.
