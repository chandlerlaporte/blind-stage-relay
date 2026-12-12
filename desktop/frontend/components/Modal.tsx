import { X } from "lucide-react";
import { ReactNode, useEffect } from "react";

import { IconButton } from "./ui";

export function Modal({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="no-drag absolute inset-0 z-40 flex items-start justify-center overflow-y-auto bg-black/55 p-3 backdrop-blur-[2px]" role="dialog" aria-modal="true" aria-label={title}>
      <div className={`fade-in mt-2 w-full ${wide ? "max-w-[640px]" : "max-w-[420px]"} rounded-lg border border-line-2 bg-panel shadow-2xl`}>
        <header className="flex items-center justify-between border-b border-line px-3 py-2">
          <h2 className="text-[13px] font-semibold">{title}</h2>
          <IconButton label="Close" onClick={onClose}>
            <X size={15} />
          </IconButton>
        </header>
        <div className="max-h-[70vh] overflow-y-auto p-3">{children}</div>
        {footer && <footer className="flex justify-end gap-2 border-t border-line px-3 py-2">{footer}</footer>}
      </div>
    </div>
  );
}
