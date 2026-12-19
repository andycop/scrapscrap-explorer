# Level sharing website: scoping plan

Status: a skeleton of the site is deployed at https://scrapscrap-explorer.com; the features below are planned, not
built. Updated 2026-12-13. Facts about the game come from [game-facts.md](game-facts.md) and [game.md](game.md);
what the editor does comes from the [manual](manual.md). Points marked **to confirm** rest on something not yet
checked.

In the owner's words: "a website for scrapscrap-explorer where levels can be shared, rated, scores/times returned
from playthroughs by our game editor".

**The API contract is the source of truth** for everything between the editor and the site: calls, schemas,
hashes, pairing and the played report. It lives in the site repository under `contract/`. This plan says what and
why; where the two differ, the contract wins and this plan is corrected.

## 1. Purpose, decisions and non-goals

Purpose: a community home for levels made with the editor. People find a level, build and play it, say whether
they liked it, remix it and share their own.

Decisions made by the owner:

- A personal project, not a company one; community, not competitive; built to grow; Steam sign-in.
- Name and address: https://scrapscrap-explorer.com, with www and other names redirecting to it.
- The site has its own repository (private for now, to be public), code under GPL-3.0-or-later.
- Levels are shared under CC BY 4.0. A member agrees to it when pairing the editor, and it is shown again at Share
  and at publish.
- Rating matters more than scoring. A rating is one thumb up or down plus tags, one vote per member per level,
  changeable. **Only members with a counted play of a level may vote on it**, and a maker cannot vote on their own
  level. A maker's own plays do count as plays.
- "Played" means: installed from that shared version, a new game started after the install, and the save shows any
  play time above zero.
- Remixing and publishing the remix are allowed. The only requirement is that the parentage is recorded and shown.
- Identical content cannot be shared twice by different members.
- Moderator-run categories; tags from a moderated list.
- Hosting on a container host in the United Kingdom, SQLite under the persistent folder (section 7).
- Uploads get a light check for now; the full check is revisited later (section 5).
- Editor versions: the site states the latest editor version (set by the owner at each release) and the oldest it
  serves. The editor checks its version once at each start (the player can switch that off) and whenever
  the site is used; it makes no check by the clock. The site's download page links to the editor's release; the site never serves the program.

Non-goals:

- **Not a competitive ladder.** No leaderboards, prizes or rank badges. Times are a curiosity, labelled
  self-reported.
- **Never hosts game files.** Only `.scrapworld` files (about 115 to 300 KB: the maker's design and a preview). The
  built level (about 0.9 GB, made from each player's own copy of the game) never leaves the player's machine.
- **The editor uploads a level only when the player presses Share and confirms.** It contacts the site once at each
  start for the version check (which can be switched off), when the player page lists the site's levels, and when a
  site feature is used; the manual's section on the site window lists these and what is sent.
- No free-text comments, private messages or chat at launch.

## 2. Who uses it and the main journeys

Visitors browse and download without signing in. Signing in (with Steam, on the site, and pairing the editor) is
needed only to share a level and to report a play; voting needs a counted play, so it needs both too. Moderators
(the project owner at first) handle reports and curate categories.

- **Get the editor.** The site's download page links to the editor's release. The editor works fully offline,
  with no sign-in and no network calls.
- **Find a level.** The editor's Open window lists local levels plus a link that opens the site in a new tab.
  Browse by category, tag, newest or well liked; a level page shows the preview, stated counts, game build and
  votes. No sign-in.
- **Get it into the editor**, three ways: the level page's "Open in editor" button (the editor passed its local
  address when it opened the site), pasting the level's link into the editor, or downloading the file and using
  Import world. The editor runs its usual import with its own full check, then build, install, new game.
- **Share.** From the editor's Share button, or by upload on the site. The site checks the file and shows a draft
  until the maker publishes it; the licence is shown at both steps.
- **Remix.** Open a shared level, change it, publish it. No approval from the original maker. The new page says
  "Remix of <title> by <maker>" with a link, and the original lists its remixes.
- **Played, then vote.** After playing, the member presses "Report played" in the paired editor. The level page
  then offers a thumb up or down and up to three tags, changeable at any time.
- **Report.** A report button on every level and profile from launch: a reason from a list and a short note.
- **Later goal:** a split Open window in the editor listing site levels beside local ones.

## 3. Data model sketch

SQLite under the persistent folder, through SQLAlchemy so Postgres stays possible. Names are indicative; field
lists for anything the editor sends or receives are in the contract.

```
users            id, steam_id64 (unique), display_name, avatar_url, role (member|moderator|admin),
                 status (active|suspended|deleted), licence_agreed_at, created_at, last_seen_at
levels           id, slug, owner_id, title, description, status (draft|listed|unlisted|hidden|removed),
                 current_version_id, remix_of_version_id (null), remix_credit (text snapshot), created_at
level_versions   id, level_id, number, content_hash (unique site-wide), file_sha256, file_key, preview_key,
                 size_bytes, world_format, steam_build, editor_version, check_kind (light|full),
                 stated counts, notes, created_at
plays            id, user_id, level_id, version_id, reported fields (see contract), status (counted|voided)
                 unique (user_id, version_id)
votes            id, user_id, level_id, version_id, thumb (+1|-1), created_at, updated_at
                 unique (user_id, level_id); needs a counted play; never on a level the member owns
vote_tags, tags, categories (kind category|collection), level_categories
reports, mod_actions (audit trail), editor_tokens (hashed, revocable), results (last stage)
```

Notes:

- **Version identity** is the canonical content hash defined in the contract, not the file's hash (a file holds
  its export time). Because it is unique site-wide, a second member cannot share identical content; the site points
  them to the existing level. A remix must change something.
- **Remix lineage** is one field, the parent version, stored and shown; `remix_credit` keeps the original title
  and maker name, so the credit survives if the original is removed.
- **Numbers on a level page** are the counts the maker's editor wrote into the file, labelled "stated by the
  maker's editor". Whether a level can be ended needs the full check and is not shown for now.
- **Votes** record the version current when cast; a counted play of any version allows a vote on the level. Pages
  show up and down totals and how many members reported playing, the maker included.
- **Downloads** are a plain count per version, with no per-person log.
- **Categories** say what kind of level it is ("Clear by hand", "Crane chains", "Starting points for remixing");
  four to six to start, run by moderators; the maker picks up to two. **Tags** say what players thought ("relaxing",
  "hard"), chosen from a moderated list; members can propose one. **Collections** share the categories table:
  "Owner's picks" first, members' own lists later.

## 4. The editor and the site

The calls, their schemas, the hashes and the played report are in the contract. The principles behind it:

- **Offline first.** Making, building and installing levels need no network. The editor asks the site for the
  version check once at each start (on by default, can be switched off) and for the level list when the player page
  shows it; a site that does not answer never delays or stops the editor.
- **Version check on every site feature.** The site states the latest editor version and the oldest it serves.
  Below the oldest, site features are refused with a link to the download page; below the latest, the editor says
  an update exists and carries on.
- **The editor's Python server makes every call**, never the page's JavaScript, so the token stays out of the
  browser. All editor calls, file downloads included, sit under one distinctive path prefix so the host's bot
  protection can let them through (section 7).
- **Pairing** is a device code flow: the editor shows a short code, the member signs in on the site with Steam,
  enters the code, agrees to the level licence, and the editor receives a revocable token stored in its own data
  folder. Paired editors are listed on the member's settings page with a Revoke button.
- **Open in editor.** When the editor opens the site, it passes its local address, so the level page's button can
  send the level link back to that editor, which then shows its usual import window. **To confirm** in current
  browsers (section 8).
- **Remix source.** On import from the site the editor records where the level came from (site, level, version,
  content hash) beside the level, and keeps that record when a level is copied. Share sends it as the parent.
- **Busy or blocked.** Every call expects JSON. A 503 or an HTML page (a deploy or a bot challenge) is shown inside
  the open window as "the site is not answering right now, try again in a minute", and the player's place is kept.
- **Stays local, always:** game files, builds, saves, logs, the install log, file paths, machine details, other
  levels, and Steam credentials (sign-in happens on the site).

## 5. Trust and abuse

**How the site learns that someone played.** Only from the member's paired editor, and only when the member presses
"Report played". What a save holds is now measured (F-169 to F-176 in game-facts.md): a save has `playSeconds`
(F-170) and `newGamePlus` (F-172); the progression log's `startedUtc` is the only start time (F-173); the save names
no level, since `bakeHash` is the same across levels (F-174); no field marks the ending (F-175); and neither file
has a checksum or signature (F-176). So the editor ties a play to a level from its own records: the installed level
is an unedited shared version, its install log shows that install (in UTC), the log's `startedUtc` is after it,
and `playSeconds` is above zero. The report's fields are in the contract.

**How far a play can be trusted.** It is self-reported. A save slot can be continued across levels, the files can
be edited, and a modified editor can report a play that never happened. The site cannot prove a play; it raises the
cost of faking: one Steam account per vote, a paired token per editor, one counted play per member and version,
rate limits, and moderators who can void plays and their votes (logged). Pages say "reported by the player's
editor". The rule stops drive-by voting; it does not prove anyone played.

**Upload checking: light check now, full check later.** The server holds no data derived from the game's files, so
it cannot run the editor's full checker (`read_world` in editor/worldfile.py). It runs the format-only checks from
a shared package (section 9), in a child process with memory and time limits: a 4 MB upload cap; a zip of exactly
the five named members with bounded reads, so a zip bomb stops at the cap; known formats and a well-formed Steam
build; strict JSON, only known fields, numbers in range, text within length and cleaned; limits on strokes, roads
and added cranes; format features matching the format; finite grids; the preview decoded with a 1024 pixel limit
and re-encoded; the file and content hashes.

It cannot catch object ids the build lacks, impossible placements, impossible scrap, wrong stated counts, whether
the level can be ended, or a preview that does not show the level. None of these can harm a player: each editor
runs the full check on import and refuses a bad file with its reason. Previews are covered by the report button.
Text is cleaned but not escaped; the site's templates escape everything.

**Revisit later: the full check** (real counts, the endable flag, the site's own previews). Decide then: whether
private base data on the server is acceptable (ask the developer); which builds, and who exports base data after
updates; what happens to versions that fail it; whether the host's size has the memory.

**Names and notes.** The file's author field is ignored; the maker shown is the uploader's Steam name. Titles and
notes (up to 4,000 characters) can be reported; links in notes are not clickable.

**Rate limits** (starting points): 10 uploads, 50 play reports and 200 votes per member per day; 20 reports; pairing
codes valid for 10 minutes; per-address limits on sign-in and the API. The app enforces them itself, since the
editor's path bypasses the edge's bot protection. The client address comes from the forwarded address header, which
the app trusts only from named proxies; which proxies is settled when rate limits are built.

**Moderation and takedown.** The moderation view lists open reports with target, reason and history. Actions: hide,
unlist, remove, void plays or votes, suspend, dismiss; each logged. Makers are told why a level was hidden. A
takedown address is on every page. A removed level's remixes stay, credited "original removed". Times are
self-reported and labelled so; moderators can hide one.

**Game updates.** Moderators record the current Steam build; old versions show "made for an older game build". The
light check does not depend on the build. Players' editors migrate on import with a warning, as Import world does.

## 6. Legal and privacy (UK, personal project)

Nothing here is legal advice. Every **to confirm** needs a person to check it.

**Personal data held:** Steam id, display name, avatar link, sign-in times, role, when the licence was agreed;
uploads, play reports, votes, reports, pairing tokens (stored hashed); the app's own logs with client addresses.
Log lines with addresses are pruned by date after 14 days, not only when a size cap is reached. No email, real
names, payment data or analytics cookies; one session cookie for sign-in. Play reports hold play seconds and a few
flags, never saves or files.

- **Privacy notice:** who runs the site, what is held and why, retention, rights, the ICO as regulator. **To
  confirm**: lawful bases, that a sign-in cookie alone needs no banner, and whether the ICO fee applies.
- **Account deletion** from settings removes the profile, plays, votes, tags, tokens and results. The member chooses
  whether their levels are removed or stay under "a former member". Their reports stay, anonymised.
- **Online Safety Act 2023.** A site sharing members' content may be a user-to-user service even when small. **To
  confirm**: whether it applies and what a small low-risk service must do. No comments or messages, and a report
  button on every level, keep the risk low.
- **Age.** **To confirm** Steam's minimum age and whether the site needs its own rule.

**Licences (settled).** Levels: CC BY 4.0, which allows download, play, remixing and re-sharing with credit, and
travels with the file; it also allows commercial reuse and cannot be withdrawn for copies already taken. Members
agree at pairing; Share and publish show it again. A short clause lets the site host, display, re-encode and make
thumbnails; uploaders confirm the level is their own or a remix of one on the site. **To confirm**: the wording, by
a person, before launch. Site code: GPL-3.0-or-later, matching the editor's checker it reuses.

**The game and its developer.** No game assets and no game-derived data are hosted. Before launch, send the
developer a courtesy message: what the site is and its address, that it is unofficial, what it holds, and the base
data question for the full check. No game logo or art; the footer says "Unofficial. Not made by or affiliated with
the makers of SCRAPSCRAP." **To confirm**: the game's end-user licence and any fan content rules, and Steam's rules
for its sign-in button and Web API.

## 7. Technology and hosting

(V) marks what was verified on the real host, (S) what the platform states but is untested.

**The host.** One container built from the repository's Dockerfile, one HTTP port, behind an edge with automatic
HTTPS (V), including on the custom domain (V). Only `/data` persists across deploys and restarts (V). The image runs
as non-root on a read-only root filesystem; only `/data` and `/tmp` are writable (V). Secrets are environment
variables, applied on the next deploy (V). Outbound HTTPS works (V), which Steam sign-in needs. Never-sleep is set
(V). A deploy took about 20 seconds with a brief 503 (V).

**Application.**

- **FastAPI under gunicorn with two uvicorn workers**, server-rendered Jinja2 pages with light JavaScript.
  Dependency major versions pinned.
- **SQLite in WAL mode under `/data`** (V), not the database add-on: a few writes a minute at most; the database
  sits beside the level files, so one backup routine covers both; the add-on's backups are untested. SQLAlchemy
  keeps a later move a configuration change plus a data copy. No Redis: rate limits live in SQLite.
- **Files under `/data/files`**, named by content hash, written to a temporary name and renamed.
- **Checks** in a child process (256 MB, 20 seconds to start), one at a time from a queue, so no request waits.
- **Health path** returns 200 after one trivial database query.
- **Housekeeping** (nightly backup, expiring pairing codes, pruning logs by date) runs inside the app on a timer,
  guarded by a lock so only one worker does it. There is no cron.
- **Own logs and errors** under `/data` (V: the log is written there), shown in the moderation view. Address lines
  pruned after 14 days.

**Bot protection at the edge (account-wide).** Non-browser requests can get a JavaScript challenge page. The editor
is such a client, run by players on any connection, so the editor's path prefix is allowed through by a path rule.
A user agent rule was rejected: the list is account-wide, so it would open every path of every app to anyone who
copies the agent. The app guards everything under the prefix itself. Chat link previews and search engines may get
the challenge; accepted at launch.

**Deploys.** From the repository; CI calls the deploy hook after tests pass rather than deploying on every push.
Schema changes are additive, so rolling back to an earlier release still works. Migrations run in the release
command if it can reach `/data` (S), otherwise at start-up under a lock.

**Backups.** The host's snapshots and dumps are untested (S). The app makes its own nightly SQLite backup into
`/data/backups` (seven kept), and the owner pulls the latest backup and the files folder off the host weekly. A
restore is tested before launch.

**Size: half a core, 1 GB memory, 10 GB storage, 250 GB a month.** Each version stores about 0.5 MB (file, preview,
thumbnail); 1 GB is kept for the database, logs and backups. That fits about 18,000 versions. Assuming about 2 MB
of page views per download, the bandwidth covers about 100,000 downloads a month (about 800,000 files alone); one
size down halves both, one size up doubles them. At the bandwidth limit the host pauses the app, so the app counts
what it serves and warns moderators at 50 and 80 percent. Two workers with numpy and Pillow plus one capped check
should peak near 600 MB (estimate, to measure). On half a core a check takes about twice as long as on a full core
and pages slow while one runs: uploads return "checking" at once, wait their turn, and past 20 queued are refused
with "busy, try again in a few minutes".

## 8. Things to verify before building

Verified on the real host: `/data` persists across deploys; SQLite in WAL mode works there; the app's log is
written there; never-sleep accepted; HTTPS on the custom domain; a deploy takes about 20 seconds with a brief 503.

Still to check:

1. **Editor calls through bot protection.** One command-line request from one connection got through. Check from
   at least two home connections and a mobile one: metadata, a file download and a pairing call must get JSON,
   not a challenge page.
2. **Client address on the custom domain**, and which proxies the app should trust for the forwarded header.
3. **Memory and time.** The light check's worst-case files (fuzzing plus hand-made) on the real size, with two
   workers serving pages at the same time.
4. **Backup and restore**, from the host's snapshot and from the app's own backup, into a temporary app.
5. **The release command** reaching `/data`.
6. **The light check** accepts every file each editor version exports and refuses deliberately broken ones.
7. **The content hash** is the same when one level is exported twice and on two platforms.
8. **Open in editor:** a public page can open the editor's local address in current Chrome, Firefox and Safari.
9. **The played report** on all three platforms: install, start a new game, and confirm the editor's install log
   (UTC), the log's `startedUtc` and `playSeconds` line up as F-169 to F-176 describe.
10. **Steam:** what OpenID and the Web API return, whether private profiles hide game ownership, the Web API terms
    and sign-in branding rules. **The game's ending:** no save field marks it (F-175); results stop at 100 percent
    cleaned unless the game's log is shown to mark it.
11. **The developer:** send the courtesy message; read the game's end-user licence.

## 9. Stages

**Done:** site repository with a deployed skeleton; the API contract; hosting; the name and domain.

**Shared checking code (decided direction).** Two repositories, with a small shared package holding the
format-only checks, pinned by the site. It needs the editor's level check split into a part that needs no game
data and a part that does; about 400 lines go into the package.

**Editor prerequisites:** a real release version constant; the install log recording what was installed, in UTC;
copying a level keeps its remix source record; a save reader for the played report.

**Next:** database schema; Steam sign-in; upload storage with the light check; catalogue pages (list, level page,
download, categories).

Voting needs a counted play, and a play needs a paired editor, so the editor link comes before ratings.

| Stage | Scope | Done when |
|---|---|---|
| 1 Catalogue | Schema; Steam sign-in; upload with the light check; level pages with versions, stated counts and preview; categories; download; remix parent on upload; report button, moderation view, audit log; privacy notice, terms, licence; editor download page; editor: link to the site, paste a link, Open in editor | A member uploads the three examples; a visitor finds one and gets it into the editor all three ways; a malformed file and a duplicate by another member are refused with a reason; an update makes version 2; a report reaches moderation and hiding works; a restore has been done once |
| 2 Editor link and plays | Pairing with licence agreement, revoking; version check; Report played; "played by N members"; voiding plays; Share button | A fresh editor pairs; a level installed from the site and played for any time counts; an edited level or one with no new game after the install is refused with a reason; an editor below the oldest served is refused with the download link; Share publishes a draft |
| 3 Ratings | Up or down votes and tags with a counted play, not on one's own level, changeable; proposed tags; totals and "well liked" sort | A member without a play sees why they cannot vote; a maker cannot vote on their own level; after a counted play a member votes, changes the vote, and totals update; voiding the play removes the vote |
| 4 Browse and times | Split Open window listing site levels; result capture and Send result; times on level pages, self-reported, all-upgrades runs apart | A level is found and installed from the split window; a run on a small level is captured, sent with one click and shown; a moderator can hide it |

Stage 1 alone is a useful launch.

## 10. Decisions

Settled: everything in section 1, including name and domain, licences, hosting and size, voting rules and what
counts as played.

Still open:

| Decision | Recommendation |
|---|---|
| Full upload check | Light check for now; revisit with the section 5 questions after the developer answers |
| Trusted proxies for the client address | Settle when rate limits are built, after check 2 |
| Legal points marked to confirm (section 6) | A person checks them before launch |
