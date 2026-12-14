# Pinned copy of the editor-site contract

The level site owns the contract between the editor and the site. This folder holds the editor's pinned copy of its
machine-readable parts, which the editor's tests check the site client against (`editor/tests/test_siteclient.py`).

- Copied from: the site repository, folder `contract/`, commit `4c8330388454926e096af445460854a5e4bbfcbb`
  (contract 1.3, with the edge rules proposed for 1.4 in its section 8.4), on 2026-12-14.
- `openapi.yaml` and `examples/`: byte for byte as in that commit.
- `openapi.json`: the same document converted to JSON, so the tests need no YAML reader. Made with
  `python3 -c "import yaml, json; print(json.dumps(yaml.safe_load(open('openapi.yaml', encoding='utf-8')), indent=1, ensure_ascii=False))" > openapi.json`.
  When PyYAML is installed, the tests check that the two still agree.

To move to a newer contract: copy the files again from the new commit or tag, regenerate `openapi.json`, update the
commit above, and run `python -I editor/tests/run.py siteclient`.
