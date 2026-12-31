"use client";

import { useEffect, useRef } from "react";

/** A decoration behind the headline. The dots near the mouse light up. */
export function Dots() {
  const lit = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!matchMedia("(hover: hover) and (prefers-reduced-motion: no-preference)").matches) return;
    const follow = (event: PointerEvent) => {
      const layer = lit.current;
      if (!layer) return;
      const { left, top } = layer.getBoundingClientRect();
      layer.style.setProperty("--x", `${event.clientX - left}px`);
      layer.style.setProperty("--y", `${event.clientY - top}px`);
    };
    window.addEventListener("pointermove", follow, { passive: true });
    return () => window.removeEventListener("pointermove", follow);
  }, []);
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
      <div className="dots absolute inset-0" />
      <div ref={lit} className="dots-lit absolute inset-0" />
    </div>
  );
}
