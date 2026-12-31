"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const SEARCHING = 700;
const WRITING = 500;
const WORD = 45;

/** Plays an answer the way the app shows a real one: it searches, then writes word by word. Waits
 * until it can be seen. People who asked for less motion get the finished answer at once. */
export function usePlayback(words: number) {
  const box = useRef<HTMLDivElement>(null);
  const [run, setRun] = useState(0);
  const [step, setStep] = useState(-2);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    let timer: ReturnType<typeof setTimeout>;
    const next = (at: number) => {
      setStep(at);
      if (at < words) timer = setTimeout(next, at === -1 ? WRITING : WORD, at + 1);
    };
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
        timer = setTimeout(next, still ? 0 : SEARCHING, still ? words : -1);
      },
      { threshold: 0.3 },
    );
    observer.observe(element);
    return () => {
      observer.disconnect();
      clearTimeout(timer);
    };
  }, [words, run]);

  const restart = useCallback(() => {
    setStep(-2);
    setRun((count) => count + 1);
  }, []);
  return { box, step, finished: step >= words, restart };
}
