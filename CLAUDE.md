# Food Recipes — repository rules

## Check-in policy (binding for all commits)

When staging or committing to this repository, include only:

- Markdown files (`.md`)
- `convert_to_markdown.py`
- Image resources referenced by the Markdown files (e.g. the `Recipes/Images/<GUID>/...` photos for new recipes) — a recipe's `.md` and its photos are always committed together

**Never** add to a commit:

- `.html` files (the original export — also covered by `.gitignore`)
- any other export artifacts or files not referenced by a Markdown file

When adding new recipes, verify that every `Images/...` link in the new `.md` files resolves to a file on disk, and stage those referenced files along with the Markdown.

Rationale: the repository publishes the Markdown recipe collection, the conversion script, and the photos the Markdown links to — the relative `Images/...` links only render for someone cloning the repo if the photos are checked in.

## Related conventions

- `convert_to_markdown.py` is non-destructive: existing recipe `.md` files are never overwritten; only `index.md` is regenerated on each run. See README.md for details.
