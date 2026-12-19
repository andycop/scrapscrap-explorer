# Pinned copy of the editor-site contract

The level site owns the contract between the editor and the site. This folder holds the editor's pinned copy of its
machine-readable parts, which the editor's tests check the site client against (`editor/tests/test_siteclient.py`).

- Copied from: the site repository, folder `contract/`, commit `30585363568627c89fa16a91d8556c59b37cbb75`
  (contract 1.4: browsing the site's levels, with the edge rules proposed in its section 8.4), on 2026-12-17.
- `openapi.yaml` and `examples/`: byte for byte as in that commit, with one addition made here that the site's
  contract does not hold yet: three optional request headers on `GET info` (`Scrapworld-First`, `Scrapworld-System`,
  `Scrapworld-Kind`, and `Cache-Control: no-cache` with a first check; `editor/firstcheck.py`). They are optional
  request headers, which the contract's rule for changes within `/v1/` allows as an additive change (contract.md
  section 3). The contract version here stays 1.4: the site gives the change its version number. When the site's
  contract holds the headers, copy the files again and take this note out.
- `browse.md`: the text of contract.md sections 2.11 and 2.12 (GET levels and a version's preview), word for word from
  that commit, for the player page's list of the site's levels.
- `openapi.json`: the same document converted to JSON, so the tests need no YAML reader. Made with
  `python3 -c "import yaml, json; print(json.dumps(yaml.safe_load(open('openapi.yaml', encoding='utf-8')), indent=1, ensure_ascii=False))" > openapi.json`.
  When PyYAML is installed, the tests check that the two still agree.

To move to a newer contract: copy the files again from the new commit or tag, regenerate `openapi.json`, update the
commit above, and run `python -I editor/tests/run.py siteclient`.
