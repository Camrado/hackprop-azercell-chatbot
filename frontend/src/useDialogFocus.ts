import { useEffect, useRef, type RefObject } from "react";

const FOCUSABLE = "a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)";

interface Options {
  open: boolean;
  onClose: () => void;
  initial: RefObject<HTMLElement | null>; // gets focus on open
  returnTo?: RefObject<HTMLElement | null>; // default: whatever had focus before
}

/** Modal focus: moves in on open, Tab stays inside, Escape closes, and focus goes back on close. */
export function useDialogFocus(box: RefObject<HTMLElement | null>, { open, onClose, initial, returnTo }: Options) {
  const closeRef = useRef(onClose); // a new onClose must not re-run the effect and move focus
  useEffect(() => { closeRef.current = onClose; });

  useEffect(() => {
    if (!open) return;
    // read the opener BEFORE moving focus, or it would be our own first control
    const opener = returnTo?.current ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    initial.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { closeRef.current(); return; }
      if (e.key !== "Tab" || !box.current) return;
      const els = box.current.querySelectorAll<HTMLElement>(FOCUSABLE);
      const first = els[0], last = els[els.length - 1];
      if (!first || !last) return;
      const at = document.activeElement;
      const outside = !box.current.contains(at);
      if (e.shiftKey && (outside || at === first)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (outside || at === last)) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); opener?.focus(); };
  }, [open, box, initial, returnTo]);
}
