/** Ways to get a position in: screen region, one-shot capture, live watch, image upload, manual editor. */
import { Camera, Crop, Eye, EyeOff, ImageUp, PencilLine } from "lucide-react";
import { useRef } from "react";

import type { WatchState } from "../services/types";
import { Button, cx, Spinner } from "./ui";

interface Props {
  watch: WatchState | null;
  busy?: boolean;
  onSelectRegion: () => void;
  onCapture: () => void;
  onToggleWatch: () => void;
  onImage: (dataUrl: string) => void;
  onEdit: () => void;
  onError: (msg: string) => void;
}

const MAX_IMAGE = 8 * 1024 * 1024;

export function SourceBar({ watch, busy, onSelectRegion, onCapture, onToggleWatch, onImage, onEdit, onError }: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const watching = !!watch?.running;

  const pick = (f: File | undefined) => {
    if (!f) return;
    if (!/^image\/(png|jpeg|webp|bmp)$/.test(f.type)) return onError("Choose a PNG, JPEG, WebP or BMP image.");
    if (f.size > MAX_IMAGE) return onError("That image is larger than 8 MB.");
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string" && onImage(reader.result);
    reader.onerror = () => onError("The image could not be read.");
    reader.readAsDataURL(f);
  };

  return (
    <div className="flex items-center gap-1" role="toolbar" aria-label="Position source">
      <Button size="sm" variant="ghost" onClick={onSelectRegion} title="Select the board area on screen">
        <Crop size={13} aria-hidden /> Region
      </Button>
      <Button size="sm" variant="ghost" onClick={onCapture} disabled={busy || watching} title="Read the board once">
        {busy ? <Spinner /> : <Camera size={13} aria-hidden />} Capture
      </Button>
      <Button
        size="sm"
        variant={watching ? "primary" : "ghost"}
        onClick={onToggleWatch}
        aria-pressed={watching}
        title={watching ? "Stop following the board" : "Follow the board and re-analyze after each move"}
        className={cx(watching && "shadow-[0_0_0_1px_rgba(51,140,237,0.5)]")}
      >
        {watching ? <EyeOff size={13} aria-hidden /> : <Eye size={13} aria-hidden />} {watching ? "Watching" : "Watch"}
      </Button>
      <div className="ml-auto flex items-center gap-1">
        <Button size="sm" variant="ghost" onClick={() => fileRef.current?.click()} title="Recognize a board screenshot">
          <ImageUp size={13} aria-hidden /> Image
        </Button>
        <Button size="sm" variant="ghost" onClick={onEdit} title="Enter a FEN or set up a position">
          <PencilLine size={13} aria-hidden /> FEN
        </Button>
      </div>
      <input
        ref={fileRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp"
        className="hidden"
        data-testid="image-input"
        onChange={(e) => {
          pick(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    </div>
  );
}
