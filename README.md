# Food Recipes

A collection of 159 recipes in Markdown format, converted from an HTML recipe export.

## Structure

```
.
├── index.md                  # Table of contents with links to all recipes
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
