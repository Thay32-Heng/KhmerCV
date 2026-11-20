/**
 * Browser-side image preparation.
 *
 * A phone photo is 3–12 MB and Vercel rejects a request body over 4.5 MB before
 * the API ever sees it. Downscaling to 1600 px keeps a CV portrait sharp (the
 * printed frame is ~200 px) and the upload around a few hundred KB.
 */
export async function downscaleImage(file: File, maxEdge = 1600, quality = 0.88): Promise<File> {
  // Already small enough: keep the original bytes (and its metadata).
  if (file.size <= 1.2 * 1024 * 1024) return file;
  if (typeof createImageBitmap !== "function" || typeof document === "undefined") {
    return file;
  }
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    // HEIC and other formats a browser cannot decode: let the server decide.
    return file;
  }
  try {
    const scale = Math.min(1, maxEdge / Math.max(bitmap.width, bitmap.height));
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) return file;
    // JPEG has no alpha; a transparent PNG would otherwise turn black.
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, width, height);
    context.drawImage(bitmap, 0, 0, width, height);
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality),
    );
    if (!blob) return file;
    const name = file.name.replace(/\.[^.]+$/, "") || "photo";
    return new File([blob], `${name}.jpg`, { type: "image/jpeg" });
  } finally {
    bitmap.close?.();
  }
}
