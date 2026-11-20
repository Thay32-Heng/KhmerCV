# PPTX icon assets

The contact rows in the Modern Blue sidebar carry the same lucide glyphs as the
site (`phone`, `mail`, `calendar-days`, `map-pin`). PowerPoint cannot take the
inline SVG, so each one is rasterised once and placed as a 12 px picture by
`pptx_view._icon`; 48 px source keeps it sharp at 4x.

Regenerate a glyph (stroke colour is the CV navy, `#102B50`):

```sh
convert -background none phone.svg -resize 48x48 -strip PNG32:phone.png
```

If a file is missing the export still builds; the contact text simply starts at
the card edge instead of after the icon.
