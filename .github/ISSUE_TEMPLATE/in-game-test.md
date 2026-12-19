---
name: In-game test sheet
about: A check to be done by a person in the running game, and what they saw
title: "In-game test: "
---

<!--
A person does this check, in their own copy of the game. An agent never starts the game.
Never attach game files, a built level or the editor's backup folder. A level is shared as its world file
(.scrapworld, Export on the top bar).
-->

### What to test

- Change: #<pull request or issue>
- Run the editor from: commit `<sha>` of `<branch>`, from source or as your own app build of that commit
- Kind of game: normal / all-upgrades start
- Level: `<name>` (world file attached: `<name>.scrapworld`, or one of the examples)
- Steps:
  1. ...
  2. ...
  3. ...
- What the editor's figures lead us to expect, and where that comes from (fact ids, or "not known"):

### Result (one block per tester)

- Date:
- System (Windows, Linux or macOS, with its version):
- Game version (shown in the Install window):
- Editor commit actually used, and how it was run (from source, own app build):
- Kind of game played: normal / all-upgrades start
- What I saw at each step:
  1. ...
- Screenshots (optional, only if they help; no game files):
- Verdict: as expected / not as expected / could not tell
- New row for `docs/game-facts.md` (kind SEEN, with the kind of game, the level and the date): pull request #... / none
