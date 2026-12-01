/**
 * The only place that touches the Excel writer.
 *
 * `write-excel-file/browser` is imported dynamically so its ~40 kB never lands in
 * the main bundle — a volunteer who never exports never downloads it.
 */

import type { SheetData } from "write-excel-file/browser";

export interface ExportSheet {
  /** Sheet tab name; already sanitised by the row builder. */
  name: string;
  rows: SheetData;
  /** Column widths in Excel character units. */
  widths?: number[];
  /** Rows pinned above the scroll area. Defaults to the header row. */
  stickyRows?: number;
}

/** Header row is bold; every other cell keeps the default font. */
function boldHeader(rows: SheetData): SheetData {
  return rows.map((row, index) =>
    index === 0
      ? row.map((cell) => {
          const value =
            cell === null || cell === undefined
              ? ""
              : typeof cell === "object"
                ? (cell as { value?: unknown }).value
                : cell;
          return {
            value: value as string | number,
            fontWeight: "bold" as const,
          };
        })
      : row,
  );
}

/**
 * Build the workbook and hand it to the browser's download flow.
 *
 * Returns the file name so the caller can put it in a confirmation message.
 */
export async function downloadWorkbook(fileName: string, sheets: ExportSheet[]): Promise<string> {
  if (sheets.length === 0) {
    throw new Error("Nothing to export: no sheets were built.");
  }

  const { default: writeXlsxFile } = await import("write-excel-file/browser");

  const payload = sheets.map((sheet) => ({
    sheet: sheet.name,
    data: boldHeader(sheet.rows),
    columns: (sheet.widths ?? []).map((width) => ({ width })),
    stickyRowsCount: sheet.stickyRows ?? 1,
  }));

  await writeXlsxFile(payload, { fontFamily: "Calibri", fontSize: 11 }).toFile(fileName);
  return fileName;
}
