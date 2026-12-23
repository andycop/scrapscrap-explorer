# SPDX-License-Identifier: GPL-3.0-or-later
"""The editor's release version: the one place it is written. Raise it as one step of making a release (the git tag
is "v" + RELEASE). World files carry it in world.json editor_version ("scrapedit " + RELEASE, worldfile.EDITOR_VERSION);
the site contract sends it as the Scrapworld-Editor header.

A pre-release keeps the plain three-number form: the level site takes only MAJOR.MINOR.PATCH in the Scrapworld-Editor
header and in a shared file's editor_version (anything else is refused), and compares versions as three numbers. So
every 1.5.0 pre-release (the git tags 1.5.0-beta.1, 1.5.0-beta.2 and a release candidate such as 1.5.0-rc.1) is
1.4.99 here: after 1.4.3, and before 1.5.0, so a pre-release copy is told when 1.5.0 is out. The pre-release's name is
in its git tag and its download's file name only.

There is no three-number version between one patch release and the next (1.5.0 and 1.5.1, 1.5.1 and 1.5.2), so from
1.5.1 on a release branch says its own number from the start of its work (the owner's decision, 2026-12-22): a copy
built before the release reports the same number as the release itself, and is told apart by its git tag and its
download's file name."""
RELEASE = "1.5.2"
