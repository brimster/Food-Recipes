# Food Recipes — repository rules

## Check-in policy (binding for all commits)

When staging or committing to this repository, include **only**:

- Markdown files (`.md`)
- `convert_to_markdown.py`

**Never** add to a commit:

- `.html` files (the original export — also covered by `.gitignore`)
- `Recipes/Images/` or any other image/asset folders
- any other binary or export artifacts, even if they show up as untracked

If new recipe photos exist on disk (e.g. new folders under `Recipes/Images/`), leave them uncommitted and mention them in the summary rather than committing them.

Rationale: this repository publishes the Markdown recipe collection plus the conversion script. Photos already tracked from the initial import stay as they are, but nothing new beyond `.md` files and the script gets checked in going forward.

## Related conventions

- `convert_to_markdown.py` is non-destructive: existing recipe `.md` files are never overwritten; only `index.md` is regenerated on each run. See README.md for details.
