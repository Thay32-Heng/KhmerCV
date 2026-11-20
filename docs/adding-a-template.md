# Adding a CV template

A template is **not** an uploaded file today: it is a layout that the app knows how
to draw. Adding one is a small, mechanical change with exactly five touch points,
so a developer on the team can do it without the agent.

The sheet is always A4 at **794 × 1123 CSS pixels**. Quote measurements in those
pixels, not millimetres: the preview, the PDF and the print page all use them.

## 1. The five touch points

| File | Change |
|---|---|
| `src/types.ts` | add the id to `TemplateId` |
| `src/templates.ts` | add a `TEMPLATES` entry (name, description, tag) and any behaviour set |
| `src/index.css` | a `.cv-<id>` block, or reuse `.cv-paper` and add only overrides |
| `src/components/CVPreview.tsx` | only when the **section order** differs from the default |
| `backend/app/schemas.py` | add the id to the `Template` literal, or saving the template 422s |

The gallery, the wizard picker and the Settings dropdown all read `TEMPLATES`, so
nothing else needs touching for the template to appear.

## 2. Which engine to use

**Default engine** — contact, languages and references sit in the sidebar; about,
work, education, courses and skills flow in the right column and paginate on
longer CVs. Most templates are only CSS over this. Start here.

**Dedicated component** — when the section *placement* differs (for example
`Slate Rail` puts education and skills in the rail on a fixed one-page sheet),
render a component and branch in `CVPreview`:

```tsx
if (template === "myid") {
  return (
    <div className="cv-stage" ref={stageRef}>
      <div className="cv-page-slot" style={{ width: A4_WIDTH * scale, height: A4_HEIGHT * scale }}>
        <MyTemplate candidate={candidate} scale={scale} … />
      </div>
      {renderCertificates(1)}
    </div>
  );
}
```

`RailCV.tsx` is the worked example: it reuses `src/cv-format.ts` for the printing
rules (approved English only, reference lines, the skills sentence) so a new
template cannot print unreviewed text.

## 3. Rules a new design must respect

- **English only.** Use `approvedEnglish(experience)` for descriptions — never
  `descriptionEn` directly; unapproved translations are not printable.
- **No page numbers in the layout.** `CVPreview` adds them when there is more
  than one page.
- **Photo.** Read `photo`, `photoCropConfirmed !== false`, `photoPositionX`,
  `photoPosition`, `photoZoom`, and hide the photo when it is not confirmed.
- **Overflow.** The default engine paginates; a dedicated component is one page
  and clips. Keep the content length of the reference design in mind.
- **Print-safe colours.** Everything ends up in a PDF via `html2canvas`.

## 4. What is not automatic

- **PPTX / Canva export** renders Modern Blue server-side for every template
  except Modern Blue and Navy Circle (`PPTX_TEMPLATES`). A new template exports
  as Modern Blue; the export dialog says so.
- **The print route** (`/{id}/print`) uses its own HTML layout and ignores the
  template, like every template except Modern Blue.

## 5. If the design comes as a file

A Canva/PDF design has to be turned into CSS by hand; there is no importer. If
the team wants designers to add templates *without a developer*, that needs a
template-file format (a PPTX with placeholders, or a JSON layout spec) plus a
renderer — a separate project, not a config change.

## 6. Verify before shipping

```sh
npx tsc --noEmit && npm run build
```

Render the preview at 794 × 1123 and compare it against the reference page: the
rail width, the section title baseline and the first job line are what the eye
catches first.
