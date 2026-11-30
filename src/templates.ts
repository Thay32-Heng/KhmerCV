import type { TemplateId } from "./types";

/**
 * One list for everything template-shaped.
 *
 * The names used to be copied into the gallery, the Settings dropdown and the
 * wizard, so a new template could appear in one place and be missing in another.
 */
export interface TemplateMeta {
  id: TemplateId;
  name: string;
  description: string;
  tag: string;
}

export const TEMPLATES: TemplateMeta[] = [
  {
    id: "modern",
    name: "Modern Blue",
    description: "Two-column layout with a pale blue sidebar and strong navy section headers.",
    tag: "Most popular",
  },
  {
    id: "navy",
    name: "Navy Circle",
    description:
      "Full-height navy sidebar, circular photo and a dotted timeline down the experience list.",
    tag: "Sidebar",
  },
  {
    id: "ribbon",
    name: "Blue Ribbon",
    description: "Royal-blue ribbon headings and soft pill section titles over a light page.",
    tag: "Bold",
  },
  {
    id: "sheet",
    name: "HRCC Form Sheet",
    description:
      "The HRCC paper form: grey section bands and label-and-value rows, with no photo column.",
    tag: "NGO form",
  },
  {
    id: "classic",
    name: "Classic Gray",
    description: "A traditional, minimal layout with clear dividers and restrained typography.",
    tag: "Traditional",
  },
  {
    id: "slate",
    name: "Executive Slate",
    description: "Right-hand sidebar, serif headings and quiet rules instead of colour blocks.",
    tag: "Formal",
  },
  {
    id: "purple",
    name: "Minimal Purple",
    description: "Contemporary whitespace with subtle purple accents and clean type.",
    tag: "Contemporary",
  },
  {
    id: "muth",
    name: "Slate Rail",
    description:
      "Slate rail with an arched portrait, underlined headings and a timeline down the jobs.",
    tag: "New",
  },
  {
    id: "mono",
    name: "Mono Serif",
    description:
      "Monochrome serif page with a wide portrait rail, a hairline divider and quiet ruled headings.",
    tag: "Monochrome",
  },
  {
    id: "reference",
    name: "Reference CV",
    description:
      "Blue portrait rail, uppercase name, compact contact details and clean two-column resume sections.",
    tag: "Photo rail",
  },
  {
    id: "charcoal",
    name: "Charcoal Navy",
    description:
      "Dark slate-navy sidebar with circular photo, work & education on the left, and 2-column references on the right.",
    tag: "New",
  },
];

export const TEMPLATE_NAMES = Object.fromEntries(
  TEMPLATES.map((template) => [template.id, template.name]),
) as Record<TemplateId, string>;

/** Templates whose sidebar carries the photo, because the header has no room. */
export const ASIDE_PHOTO_TEMPLATES: ReadonlySet<TemplateId> = new Set<TemplateId>([
  "modern",
  "navy",
  "mono",
  "reference",
]);

/** Templates that draw a circular photo badge. */
export const CIRCULAR_PHOTO_TEMPLATES: ReadonlySet<TemplateId> = new Set<TemplateId>([
  "navy",
  "mono",
  "reference",
]);

/** Templates that print a "Position applied for:" label above the role.
 *  Empty on purpose: every template prints the role alone (2026-11-19). */
export const POSITION_LABEL_TEMPLATES: ReadonlySet<TemplateId> = new Set<TemplateId>(["modern"]);

/**
 * Editable PowerPoint / Canva export renders these layouts server-side; every
 * other template falls back to Modern Blue, which the export dialog states.
 */
export const PPTX_TEMPLATES: ReadonlySet<TemplateId> = new Set<TemplateId>([
  "modern",
  "navy",
  "muth",
]);
