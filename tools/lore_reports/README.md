# Lorebound quest reports

Paste the codes from Lorebound's "Share new quests" box here, one `.txt` file per report (any name).
`make_lore.py` reads every `LM1^...` line and adds quests its other sources haven't got; then sync and
release Lorebound_Data as usual. Lines for quests already in the list are skipped, so pasting the same
report twice does no harm.

`LC1^...` lines say where a quest giver offered something other than the list expected. The build doesn't
read them: `python check_reports.py` (in `tools/`) lists them quest by quest in `review/game-checks.txt`,
with a possible fix to check in game and add to OWN_FIXES in `make_lore.py` yourself.
