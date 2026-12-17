# Browsing the site from the editor (contract 1.4, sections 2.11 and 2.12)

Copied word for word from the site repository, `contract/contract.md`, commit
`30585363568627c89fa16a91d8556c59b37cbb75` (contract 1.4), on 2026-12-17. The site owns this text; where this copy and
the site's differ, the site's wins. The editor's side is `editor/sitelist.py` (the player page's list) and
`editor/siteclient.py` (`Client.levels`, `Client.preview`).

### 2.11 GET levels: browse the listed levels

The levels a signed-out visitor sees listed on the site's home page, in the same order, a page at a time, for the
editor's site levels page (5.5). No token and no sign-in: the editor MUST NOT send its token, even when paired. Like
every call but `GET info`, it answers `426 editor_too_old` to a too-old editor.

Query, all optional:

- `sort`: `newest` (the default), by when each level was first published, newest first. An open set: a newer site
  may add values (`well_liked` is reserved for when the site shows ratings). An unknown value is `400
  bad_request` with `details.field` `sort`; the editor offers a value only when the site's `contract_max` is at
  least the contract version that added it.
- `limit`: levels per page, 1 to 50, default 24. Out of range is `400 bad_request` (`details.field` `limit`).
- `cursor`: `next_cursor` of the previous page, passed back unchanged. The editor treats it as opaque. Levels
  published while the player pages through appear on the first page and do not move later pages. A malformed
  cursor is `400 bad_request` (`details.field` `cursor`).

Any other query parameter is `422 unknown_field`. There is no text search: the site's pages have none.

Returns `LevelList`: `sort`, `levels` (up to `limit` items) and `next_cursor` (null on the last page). Each
`LevelListItem` describes a level and its current version (the newest published one), and holds only what the
site's public pages show: `slug`, `title`, `maker_name` (the display name, or "a former member" once the account is
gone), `number`, `content_hash`, `file_sha256`, `size_bytes`, `world_format`, `steam_build`, `created_at` (when
this version was shared), `published_at` (when the level was first published), `page_url` (the level's page in
the browser), `preview_url` (a path under the prefix, 2.12, or null when the version has no preview) and
`file_url` (2.3). No member id, no counts of downloads, plays or votes, no moderation detail. Rating figures and
tags are not given while the site's pages do not show them; when they are, they come as `vote_totals` and `tags`
(section 13).

Only `listed` levels are in the list. `unlisted` levels stay reachable by their link alone (2.2), and draft, hidden
and removed levels are never in it. A level whose maker shares a new version moves to that version's number but
keeps its place: the order is by first publication.

The reply carries `Cache-Control: public, max-age=30` and `Vary: Scrapworld-Contract, Scrapworld-Editor`, so it
may be reused for 30 seconds; a level taken out of view leaves the list at once on the site. Rate limited per
client address (section 9).

The items carry what the editor checks before a download (2.2): it compares `world_format` with the formats it
reads and `size_bytes` with `worldfile.MAX_FILE`, and checks the downloaded bytes against `file_sha256`, so a
level can be fetched from a list row with `GET levels/{slug}/versions/{number}/file` alone. The editor may still
call 2.2 for the notes, the stated counts and the remix line.

### 2.12 GET levels/{slug}/versions/{number}/preview

The version's preview image, `Content-Type: image/png`, with `ETag: "<SHA-256 of the image>"` and `Cache-Control:
public, max-age=300`: the PNG the site re-drew from the shared file's preview (2.8). Served for the same versions
as the file (2.3), with the same errors, and `404 preview_not_found` when the version has no preview. Not counted
as a download. A version's preview never changes, so the editor may keep it for as long as it keeps the list.

The edge may answer a burst of calls itself (8.4), so the editor fetches previews one at a time, as list rows come
into view, not a whole page at once.

