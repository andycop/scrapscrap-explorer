---
name: Release checklist
about: What must be true before the owner takes a release branch to main
title: "Release checklist v"
---

Release branch: `release/<version>`. Candidate commit: `<sha>`, proposed by ... on ...

### Before the hand-over (either maintainer ticks, with a link or a commit)

- [ ] Every issue in the release's milestone is closed or moved to a later one
- [ ] Hosted tests green at the candidate commit: `hosted-fast (ubuntu-24.04)`; the Windows and macOS jobs looked
      at, and any failure there explained
- [ ] Build tier run on a maintainer's own machine at the same commit (with their own copy of the game), result
      noted here: Linux ..., macOS ..., Windows ...
- [ ] Open findings from the reviews of merged pull requests are resolved, or moved on with a reason
- [ ] Code scanning, secret scanning and Dependabot alerts triaged: none open without a decision
- [ ] In-game checks listed here, each with its test sheet, and each done by a person: ...
- [ ] New SEEN facts from those checks merged into `docs/game-facts.md`
- [ ] The manual's and README's pictures show the editor as it now is: taken again with
      `editor/tests/browser/pictures.mjs` (see `docs/testing.md`), each one looked at beside its caption
- [ ] Release notes agreed (pull request #...)
- [ ] Both maintainers agree on the candidate commit

### Hand-over: from here the owner

- [ ] Version stamped in `editor/release.py` (and wherever the documents name it)
- [ ] Full review of everything since the last release; pull request `release/<version>` to `main` merged
- [ ] Tag `v<version>` on that commit of `main`
- [ ] Private build pipeline builds from exactly that commit and signs the builds
- [ ] Release published, naming the commit and the SHA-256 of each file
- [ ] Published files checked against the public commit: the tag points at it, each file's SHA-256 matches the one
      published, and the version each app shows is the one stamped
