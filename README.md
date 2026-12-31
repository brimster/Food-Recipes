# Food Recipes

A collection of 164 recipes in Markdown format, converted from an HTML recipe export.

## Structure

```
.
├── index.md                  # Table of contents with links to all recipes
├── convert_to_markdown.py    # Script used to convert the original HTML export
└── Recipes/
    ├── <Recipe Name>.md      # One Markdown file per recipe
    └── Images/               # Recipe photos (referenced relatively from the .md files)
```

## Recipe format

Each recipe Markdown file contains:

- Title and photos
- Metadata: prep/cook/total time, servings, source link, categories
- Ingredients
- Description (when present)
- Directions (numbered steps)
- Notes (when present)
- Nutrition (when present)

All image links are relative (`Images/...`), so the repository renders correctly anywhere it is cloned.

## Conversion script usage

`convert_to_markdown.py` regenerates the Markdown files from the original HTML export.

**Prerequisites:** Python 3 with `beautifulsoup4` installed (`pip install beautifulsoup4`).

**Command:**

```bash
python convert_to_markdown.py
```

**Expected directory layout** (the script works on the folder it lives in):

```
.
├── convert_to_markdown.py
├── index.html                → converted to index.md
└── Recipes/
    ├── <Recipe>.html         → converted to a sibling <Recipe>.md
    └── Images/               → left in place, referenced relatively
```

**Behavior:**

- **Incremental, non-destructive** — an HTML file is skipped if a sibling `.md` already exists, so hand-edited Markdown is preserved. Only new HTML files are converted, and each converted file is printed. Existing `.md` files are never overwritten — `index.md` is the only exception.
- `index.md` is always regenerated from `index.html`; any recipe HTML file not listed there is automatically appended (using the title from the recipe itself).

- The script never deletes or modifies the original `.html` files or images.
- **Check-in policy:** going forward, commits to this repository contain only Markdown files (`.md`), `convert_to_markdown.py`, and the image resources the Markdown files reference — new recipe photos under `Recipes/Images/` are committed together with their recipes. `.html` exports and other artifacts are not checked in.

**Adding a new recipe:** place the new `.html` in `Recipes/` (with its photos under `Recipes/Images/`), run the script, then commit and push — commit the recipe's `.md` together with the photos it references.

**What it handles:** recipe title, photos (including extra gallery images), metadata (prep/cook/total time, servings, source link, categories), ingredients (with section headers and manual bullets), description, directions (numbered steps, including repair of exporter quirks such as duplicated blocks, steps split mid-sentence, and manually numbered lines), notes, and nutrition. UI artifacts like "SCROLL TO PLAY THIS STEP" and photo-credit lines are stripped.
