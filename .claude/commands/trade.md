---
description: What each need costs and which part pays for it, as a map of the block's worst-case safe region - /trade <Block> [what you wonder]
argument-hint: <Block> [question]
---

Trade: $ARGUMENTS

The engineer decides what is worth paying for. This shows what each need costs, what is free, and where the walls are.

1. A question in words ("could it give 5 A?", "do I need all five capacitors?") is answered first: `.venv/bin/python -m eda.trade <Block> --quick` gives every
   edge and every part count, `.venv/bin/python -m eda.report <Block> --design <key>=<value>` any other single change. Answer in two or three sentences: what
   gives way, at which value, and what the user of the block would see.
2. Then the map: `.venv/bin/python -m eda.trade <Block>` (a few minutes, in the background for a slow block). Show `out/trade/<Block>/trade.html` as a page. When a need has no plain
   name yet, write it in the block's `trade.toml` first (words only).
3. With it, say at most three things, each a decision the engineer could take today:
   - **Free**: a need that can go much further at no cost.
   - **Paid for nothing**: a part whose loss gives up no requirement. Say what check or specification it does hold, and whether that is a rating or only a maker's suggestion.
   - **Nearest wall**: what gives way first, and the cheapest change that moves it.
   Name every edge that rests on an assumption, and what the assumption is.
4. "Nothing gives way" means only that no row of the analysis fails. `not judged` means that no row looks at it at all, and `not judged by <rows>` that
   those rows read the part but not how many there are: never call such a part free; read the `req_` functions and say what the rows would miss. Layout rules, cost, noise and stock are outside the map: say so when you recommend taking a part out.
5. A change is the engineer's decision. After they take one, change the block as always (`eda.block <Block>`), never the limits to make a wall go away.
