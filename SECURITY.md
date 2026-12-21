# Security

## What the editor is

SCRAPSCRAP Explorer is a program you run on your own computer: it answers only on this computer's own address
(127.0.0.1), works on your own copy of the game's files, and changes them only when you install or restore a level.
It contacts the level site once at each start, to ask whether there is a newer editor (this can be switched off in
the Site window), when the player page lists the site's levels, and when you use a site feature (Check now, Open
from link, Pair, Share). The manual's section [The site window](docs/manual.md#the-site-window) says what is sent.

## Supported versions

Only the latest release gets security fixes. Pre-releases and the `release/<version>` branches are work in progress.

## Reporting a problem

Please do not open a public issue for a security problem. Report it privately: on this repository's **Security**
tab, choose **Report a vulnerability**. Say what you did, what happened, the editor's version and your system. Do
not attach game files or a built level; a world file (`.scrapworld`) is fine if it is needed to show the problem.

You will get an answer in the private report, and the fix is published with a release.
