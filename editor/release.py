# SPDX-License-Identifier: GPL-3.0-or-later
"""The editor's release version: the one place it is written. Raise it as one step of making a release (the git tag
is "v" + RELEASE). World files carry it in world.json editor_version ("scrapedit " + RELEASE, worldfile.EDITOR_VERSION);
the site contract sends it as the Scrapworld-Editor header.

A pre-release keeps the plain three-number form: the level site takes only MAJOR.MINOR.PATCH in the Scrapworld-Editor
header and in a shared file's editor_version (anything else is refused), and compares versions as three numbers. So
the 1.5.0-beta.1 pre-release (its git tag) is 1.4.99 here: after 1.4.3, and before 1.5.0, so a beta copy is told
when 1.5.0 is out."""
RELEASE = "1.4.99"
