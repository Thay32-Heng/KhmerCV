/**
 * Client-side PDF export for the CV.
 *
 * The CV layout lives in CSS, so the only faithful way to produce a PDF without
 * re-implementing the layout a second time is to snapshot the same A4 elements
 * the preview and the print stylesheet use. Every `.cv-paper` becomes exactly
 * one A4 page, which means the PDF can never disagree with the preview.
 *
 * The pages are rasterised: the PDF is a pixel-accurate picture of the CV, not
 * selectable text. That trade is deliberate — vector text would require a second
 * layout engine in jsPDF and would drift from the preview.
 */

import html2canvas from "html2canvas-pro";
import { jsPDF } from "jspdf";

const A4_MM_WIDTH = 210;
const A4_MM_HEIGHT = 297;
/** 2× A4 at 794×1123 CSS px: sharp in print, still a reasonable file size. */
const RENDER_SCALE = 2;
const JPEG_QUALITY = 0.92;

export const PDF_EMPTY_MESSAGE =
  "The CV preview is not ready yet. Open Print preview, then download again.";

export const PDF_CANCELLED_MESSAGE = "Export cancelled.";

/** `Seng Hour` → `Seng-Hour-CV.pdf`; never empty, never contains a path. */
export function pdfFileName(name: string): string {
  const slug = name
    .normalize("NFKD")
    .replace(/[^\w\s-]/g, "")
    .trim()
    .replace(/[\s_]+/g, "-")
    .replace(/-+/g, "-");
  return `${slug || "KhmerCV"}-CV.pdf`;
}

export interface PdfProgress {
  page: number;
  total: number;
}

/**
 * Renders every `.cv-paper` inside `stage` into one multi-page A4 PDF and
 * triggers the browser download. Returns the number of pages written.
 */
export async function downloadCvPdf(
  stage: HTMLElement,
  fileName: string,
  onProgress?: (progress: PdfProgress) => void,
  /** Checked between pages and before saving, so closing the dialog cancels. */
  isCancelled?: () => boolean,
): Promise<number> {
  const papers = Array.from(stage.querySelectorAll<HTMLElement>(".cv-paper"));
  if (!papers.length) throw new Error(PDF_EMPTY_MESSAGE);

  // The preview is scaled to fit its panel. A CSS transform is captured as a
  // clipped, half-size snapshot, so the capture runs unscaled.
  stage.classList.add("pdf-render");
  try {
    if (document.fonts?.ready) await document.fonts.ready;
    // Certificate images are fetched as data URLs; capturing before they decode
    // would bake the placeholder tile into the PDF forever.
    await Promise.all(
      Array.from(stage.querySelectorAll("img")).map((image) =>
        typeof image.decode === "function"
          ? image.decode().catch(() => undefined)
          : Promise.resolve(),
      ),
    );
    // One frame so the unscaled layout is what html2canvas measures.
    await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));

    const pdf = new jsPDF({
      unit: "mm",
      format: "a4",
      orientation: "portrait",
      compress: true,
    });
    pdf.setProperties({ title: fileName.replace(/\.pdf$/i, ""), creator: "KhmerCV AI" });

    for (const [index, paper] of papers.entries()) {
      if (isCancelled?.()) throw new Error(PDF_CANCELLED_MESSAGE);
      onProgress?.({ page: index + 1, total: papers.length });
      const canvas = await html2canvas(paper, {
        scale: RENDER_SCALE,
        backgroundColor: "#ffffff",
        useCORS: true,
        logging: false,
      });
      const image = canvas.toDataURL("image/jpeg", JPEG_QUALITY);
      if (index > 0) pdf.addPage("a4", "portrait");
      pdf.addImage(image, "JPEG", 0, 0, A4_MM_WIDTH, A4_MM_HEIGHT, undefined, "FAST");
    }

    // Never write a file the volunteer already abandoned.
    if (isCancelled?.()) throw new Error(PDF_CANCELLED_MESSAGE);
    pdf.save(fileName);
    return papers.length;
  } finally {
    stage.classList.remove("pdf-render");
  }
}
