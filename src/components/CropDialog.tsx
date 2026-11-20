import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { Check, RotateCw, X } from "lucide-react";
import { Button, Modal } from "./ui";

/**
 * Free-form crop for any image the volunteer uploads.
 *
 * The crop rectangle is held in stage pixels and converted back to the image's
 * natural pixels only on Apply. Rotation is baked into a new source image (so
 * the rectangle and the pixels always share one coordinate space); the server
 * never has to understand rotation.
 */

type Layout = {
  stageW: number;
  stageH: number;
  scale: number;
  offsetX: number;
  offsetY: number;
  dispW: number;
  dispH: number;
};

type Rect = { x: number; y: number; w: number; h: number };

export type CropApply = {
  blob: Blob;
  dataUrl: string;
  width: number;
  height: number;
};

const MIN_BOX = 32;

export function CropDialog({
  open,
  src,
  title,
  applying,
  onCancel,
  onApply,
}: {
  open: boolean;
  src: string;
  title: string;
  applying?: boolean;
  onCancel: () => void;
  onApply: (value: CropApply) => void;
}) {
  const stageRef = useRef<HTMLDivElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const [source, setSource] = useState(src);
  const [natural, setNatural] = useState({ w: 0, h: 0 });
  const [layout, setLayout] = useState<Layout>({
    stageW: 0,
    stageH: 0,
    scale: 1,
    offsetX: 0,
    offsetY: 0,
    dispW: 0,
    dispH: 0,
  });
  const [rect, setRect] = useState<Rect>({ x: 0, y: 0, w: 0, h: 0 });
  const drag = useRef<{
    mode: "move" | "nw" | "ne" | "sw" | "se" | "n" | "s" | "w" | "e";
    startX: number;
    startY: number;
    rect: Rect;
  } | null>(null);

  // A new image starts from a clean full-frame crop.
  useEffect(() => {
    if (!open) return;
    setSource(src);
    setNatural({ w: 0, h: 0 });
    setRect({ x: 0, y: 0, w: 0, h: 0 });
  }, [open, src]);

  const measure = () => {
    const stage = stageRef.current;
    if (!stage || !natural.w || !natural.h) return;
    const box = stage.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const scale = Math.min(box.width / natural.w, box.height / natural.h);
    const dispW = natural.w * scale;
    const dispH = natural.h * scale;
    const offsetX = (box.width - dispW) / 2;
    const offsetY = (box.height - dispH) / 2;
    setLayout({ stageW: box.width, stageH: box.height, scale, offsetX, offsetY, dispW, dispH });
    setRect({ x: offsetX, y: offsetY, w: dispW, h: dispH });
  };

  useEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
    // `natural` changing is what makes a measurement meaningful.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [natural]);

  const clamp = (next: Rect): Rect => {
    const minX = layout.offsetX;
    const minY = layout.offsetY;
    const maxX = layout.offsetX + layout.dispW;
    const maxY = layout.offsetY + layout.dispH;
    let { x, y, w, h } = next;
    w = Math.max(MIN_BOX, w);
    h = Math.max(MIN_BOX, h);
    x = Math.max(minX, Math.min(x, maxX - w));
    y = Math.max(minY, Math.min(y, maxY - h));
    w = Math.min(w, maxX - x);
    h = Math.min(h, maxY - y);
    return { x, y, w, h };
  };

  const begin = (
    event: ReactPointerEvent,
    mode: "move" | "nw" | "ne" | "sw" | "se" | "n" | "s" | "w" | "e",
  ) => {
    event.preventDefault();
    event.stopPropagation();
    drag.current = { mode, startX: event.clientX, startY: event.clientY, rect };
    (event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId);
  };

  const move = (event: ReactPointerEvent) => {
    const state = drag.current;
    if (!state) return;
    const dx = event.clientX - state.startX;
    const dy = event.clientY - state.startY;
    const start = state.rect;
    let next = { ...start };
    switch (state.mode) {
      case "move":
        next = { ...start, x: start.x + dx, y: start.y + dy };
        break;
      case "nw":
        next = { x: start.x + dx, y: start.y + dy, w: start.w - dx, h: start.h - dy };
        break;
      case "ne":
        next = { x: start.x, y: start.y + dy, w: start.w + dx, h: start.h - dy };
        break;
      case "sw":
        next = { x: start.x + dx, y: start.y, w: start.w - dx, h: start.h + dy };
        break;
      case "se":
        next = { x: start.x, y: start.y, w: start.w + dx, h: start.h + dy };
        break;
      case "n":
        next = { ...start, y: start.y + dy, h: start.h - dy };
        break;
      case "s":
        next = { ...start, h: start.h + dy };
        break;
      case "w":
        next = { ...start, x: start.x + dx, w: start.w - dx };
        break;
      case "e":
        next = { ...start, w: start.w + dx };
        break;
    }
    setRect(clamp(next));
  };

  const end = () => {
    drag.current = null;
  };

  const preset = (kind: "original" | "square" | "portrait") => {
    if (!layout.dispW) return;
    if (kind === "original") {
      setRect({ x: layout.offsetX, y: layout.offsetY, w: layout.dispW, h: layout.dispH });
      return;
    }
    if (kind === "square") {
      const size = Math.min(layout.dispW, layout.dispH);
      setRect({
        x: layout.offsetX + (layout.dispW - size) / 2,
        y: layout.offsetY + (layout.dispH - size) / 2,
        w: size,
        h: size,
      });
      return;
    }
    const height = layout.dispH;
    const width = Math.min(layout.dispW, height * 0.75);
    setRect({
      x: layout.offsetX + (layout.dispW - width) / 2,
      y: layout.offsetY,
      w: width,
      h: height,
    });
  };

  const rotate = async () => {
    if (!source) return;
    const image = new Image();
    image.src = source;
    await image.decode().catch(() => undefined);
    if (!image.naturalWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = image.naturalHeight;
    canvas.height = image.naturalWidth;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.translate(canvas.width / 2, canvas.height / 2);
    context.rotate(Math.PI / 2);
    context.drawImage(image, -image.naturalWidth / 2, -image.naturalHeight / 2);
    setSource(canvas.toDataURL("image/jpeg", 0.92));
  };

  const apply = async () => {
    const image = imgRef.current;
    if (!image || !layout.scale) return;
    const sx = (rect.x - layout.offsetX) / layout.scale;
    const sy = (rect.y - layout.offsetY) / layout.scale;
    const sw = rect.w / layout.scale;
    const sh = rect.h / layout.scale;
    const width = Math.max(1, Math.round(sw));
    const height = Math.max(1, Math.round(sh));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, width, height);
    context.drawImage(image, sx, sy, sw, sh, 0, 0, width, height);
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.92),
    );
    if (!blob) return;
    onApply({ blob, dataUrl: canvas.toDataURL("image/jpeg", 0.92), width, height });
  };

  if (!open) return null;

  const outW = layout.scale ? Math.round(rect.w / layout.scale) : 0;
  const outH = layout.scale ? Math.round(rect.h / layout.scale) : 0;
  const handles: Array<{ mode: "nw" | "ne" | "sw" | "se" | "n" | "s" | "w" | "e"; class: string }> =
    [
      { mode: "nw", class: "nw" },
      { mode: "ne", class: "ne" },
      { mode: "sw", class: "sw" },
      { mode: "se", class: "se" },
      { mode: "n", class: "n" },
      { mode: "s", class: "s" },
      { mode: "w", class: "w" },
      { mode: "e", class: "e" },
    ];

  return (
    <Modal title={title} onClose={onCancel} wide>
      <div className="crop-dialog">
        <div className="crop-toolbar">
          <div className="segmented">
            <button type="button" onClick={() => preset("original")}>
              Original
            </button>
            <button type="button" onClick={() => preset("square")}>
              Square
            </button>
            <button type="button" onClick={() => preset("portrait")}>
              Portrait
            </button>
          </div>
          <button type="button" className="crop-rotate" onClick={rotate} title="Rotate 90°">
            <RotateCw size={15} /> Rotate
          </button>
        </div>

        <div
          className="crop-stage"
          ref={stageRef}
          onPointerMove={move}
          onPointerUp={end}
          onPointerCancel={end}
        >
          {source && (
            <img
              ref={imgRef}
              src={source}
              alt="Crop source"
              draggable={false}
              onLoad={(event) =>
                setNatural({
                  w: event.currentTarget.naturalWidth,
                  h: event.currentTarget.naturalHeight,
                })
              }
              style={
                layout.dispW
                  ? {
                      left: layout.offsetX,
                      top: layout.offsetY,
                      width: layout.dispW,
                      height: layout.dispH,
                    }
                  : { visibility: "hidden" }
              }
            />
          )}
          {layout.dispW > 0 && (
            <div
              className="crop-box"
              style={{ left: rect.x, top: rect.y, width: rect.w, height: rect.h }}
              onPointerDown={(event) => begin(event, "move")}
            >
              <span className="crop-grid-h" />
              <span className="crop-grid-v" />
              <span className="crop-size">
                {outW} × {outH}
              </span>
              {handles.map((handle) => (
                <span
                  key={handle.class}
                  className={`crop-handle ${handle.class}`}
                  onPointerDown={(event) => begin(event, handle.mode)}
                />
              ))}
            </div>
          )}
        </div>

        <p className="crop-hint">
          Drag the box to crop anything you do not want on the CV. The image is rotated before it is
          saved.
        </p>

        <div className="crop-actions">
          <Button variant="ghost" icon={<X size={15} />} onClick={onCancel} disabled={applying}>
            Cancel
          </Button>
          <Button
            icon={<Check size={15} />}
            loading={applying}
            disabled={applying || !layout.scale}
            onClick={() => void apply()}
          >
            Apply crop
          </Button>
        </div>
      </div>
    </Modal>
  );
}
