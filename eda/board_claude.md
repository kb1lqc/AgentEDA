<!-- agenteda: this part is written by eda.board repo in AgentEDA. Put your own rules below it. -->
# Board drawn from AgentEDA blocks

The scripts, skills, parts and blocks for this board are in [AgentEDA](https://github.com/kb1lqc/AgentEDA), not here. For any work on the board, have AgentEDA next to this folder (cloud session: add
the repository `kb1lqc/AgentEDA`; local: its clone), read its `CLAUDE.md`, and run its commands from its folder on this one.

- **Top sheet and `board.toml`:** the engineer's decisions. Change them only when the engineer asks.
- **`locked/`:** never edit. A block is changed in AgentEDA, then `eda.board draw` takes it over. An edit here is undone at the next check.
- **After a change to the schematic:** `/check-board` in AgentEDA. It brings the PDF, figures, README and its independent review up to date.
- **`README.md`** is generated: edit `README.in.md` and `readme_values.py`. Never type a computed number.
- **Issue "AgentEDA has changes for this board":** the weekly check opened it. Show the engineer the list, and take the changes over when they say so.
- Board dimensions are in mils. No PCB layout until the engineer says layout has started. Datasheet PDFs are never committed.
<!-- /agenteda -->
