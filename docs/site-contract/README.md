# Pinned copy of the editor-site contract

The level site owns the contract between the editor and the site. This folder holds the editor's pinned copy of its
machine-readable parts, which the editor's tests check the site client against (`editor/tests/test_siteclient.py`).

- Copied from: the site repository, folder `contract/`, commit `422b47fe026bbfea5999b171a9c66ced2e021bf5`
  (contract 1.4, as amended on 2026-12-19: three optional request headers on `GET info`, and when editors up to
  1.4.3 and from 1.5.0 send that call; the folder last changed in commit `f0c15c3de7e9f19fd872762baa5fbdfb3345a8e1`),
  on 2026-12-19.
- `openapi.yaml` and `examples/`: byte for byte as in that commit. The editor's side of the three headers
  (`Scrapworld-First`, `Scrapworld-System`, `Scrapworld-Kind`, and `Cache-Control: no-cache` with a first check) is
  `editor/firstcheck.py`.
- `browse.md`: the text of contract.md sections 2.11 and 2.12 (GET levels and a version's preview), word for word from
  that commit, for the player page's list of the site's levels.
- `openapi.json`: the same document converted to JSON, so the tests need no YAML reader. Made with
  `python3 -c "import yaml, json; print(json.dumps(yaml.safe_load(open('openapi.yaml', encoding='utf-8')), indent=1, ensure_ascii=False))" > openapi.json`.
  When PyYAML is installed, the tests check that the two still agree.

To move to a newer contract: copy the files again from the new commit or tag, regenerate `openapi.json`, update the
commit above, and run `python -I editor/tests/run.py siteclient`.
