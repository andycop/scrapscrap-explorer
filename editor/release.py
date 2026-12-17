# SPDX-License-Identifier: GPL-3.0-or-later
"""The editor's release version: the one place it is written. Raise it as one step of making a release (the git tag
is "v" + RELEASE). World files carry it in world.json editor_version ("scrapedit " + RELEASE, worldfile.EDITOR_VERSION);
the site contract sends it as the Scrapworld-Editor header."""
RELEASE = "1.4.2"
