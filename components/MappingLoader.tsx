'use client';

import { useEffect, useRef, useState } from 'react';

/** How long the finished meter takes to reach 100% and be seen there. The page waits this long before the board. */
export const LOADER_FINISH_MS = 900;
const FILL_MS = 600;

// The API answers once, with the whole board, so the percentage follows time:
// it reaches 90% at the usual build time, then creeps towards 99% until the board is really here.
const DEFAULT_BUILD_MS = 90_000;
const BUILD_TIME_KEY = 'prudex_board_build_ms';

const STAGES = [
  { from: 0, text: 'Reading your idea...' },
  { from: 10, text: 'Asking simulated buyers...' },
  { from: 40, text: 'Looking at what buyers use today...' },
  { from: 65, text: 'Writing your next steps...' },
];

function usualBuildMs(): number {
  try {
    const saved = Number(window.localStorage.getItem(BUILD_TIME_KEY));
    return saved > 0 ? saved : DEFAULT_BUILD_MS;
  } catch { return DEFAULT_BUILD_MS; }
}

/** Remember how long a finished board took, so the next meter is closer to the truth on this computer. */
export function recordBuildTime(elapsedMs: number): void {
  try {
    window.localStorage.setItem(BUILD_TIME_KEY, String(Math.round((usualBuildMs() + elapsedMs) / 2)));
  } catch { /* storage is blocked: the default time is used */ }
}

function estimatedPercent(elapsedMs: number, usualMs: number): number {
  const ratio = elapsedMs / usualMs;
  return ratio <= 1 ? 90 * ratio : 90 + 9 * (1 - Math.exp(-2 * (ratio - 1)));
}

function LoaderMark() {
  return <svg viewBox="0 0 48 42" fill="none" aria-hidden="true" className="h-12 w-12"><circle cx="24" cy="8" r="6" fill="#000000" /><circle cx="9" cy="32" r="5" fill="#000000" /><circle cx="39" cy="32" r="5" fill="#000000" /><path d="M24 14 9 27M24 14l15 13" stroke="#000000" strokeWidth="2" strokeLinecap="round" /></svg>;
}

/** Full-screen loader with a 0% to 100% meter. `done` means the board has arrived: the meter then fills to 100%. */
export default function MappingLoader({ done }: { done: boolean }) {
  const [percent, setPercent] = useState(0);
  const exactPercent = useRef(0);
  const barRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const startedAt = performance.now();
    const startedFrom = exactPercent.current;
    const usualMs = usualBuildMs();
    let frame = 0;
    const tick = (now: number) => {
      const elapsed = Math.max(0, now - startedAt);
      const fill = Math.min(1, elapsed / FILL_MS);
      const next = done ? startedFrom + (100 - startedFrom) * (1 - (1 - fill) ** 3) : estimatedPercent(elapsed, usualMs);
      exactPercent.current = next;
      // The bar moves every frame; React only re-renders when the whole number changes.
      if (barRef.current) barRef.current.style.transform = `scaleX(${next / 100})`;
      setPercent(Math.floor(next));
      if (!done || fill < 1) frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frame);
  }, [done]);

  const stage = done ? 'Your board is ready' : STAGES.findLast((item) => percent >= item.from)?.text;
  return <section className="fixed inset-0 z-30 grid place-items-center bg-white/90 px-5 text-[#111827] backdrop-blur-xl"><div className="flex w-full max-w-sm flex-col items-center text-center">
    <div className="prudex-logo-zoom grid h-28 w-28 place-items-center rounded-[28px] border border-[#E5E7EB] bg-white shadow-[0_18px_50px_rgba(17,24,39,0.14)]"><LoaderMark /></div>
    <h1 className="mt-8 text-2xl font-semibold tracking-[-0.04em] text-black">Building your board</h1>
    <p className="mt-6 text-5xl font-semibold tabular-nums tracking-[-0.05em] text-black" aria-hidden="true">{percent}<span className="ml-0.5 text-2xl text-zinc-400">%</span></p>
    <div role="progressbar" aria-label="Building your board" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} className="mt-5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-200"><div ref={barRef} className="prudex-meter-fill h-full w-full origin-left rounded-full bg-black" style={{ transform: 'scaleX(0)' }} /></div>
    <p key={stage} className="prudex-stage-enter mt-4 text-sm text-zinc-600">{stage}</p>
  </div></section>;
}
