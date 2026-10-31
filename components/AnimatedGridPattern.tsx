'use client';

/**
 * Locally-owned, React-Bits-style Expanding Grid surface. The React-Bits Pro
 * reference is an image-tile lens; Prudex uses the same spatial language with
 * a sterile blueprint grid so it remains appropriate behind input and graph
 * data. No third-party Pro source is bundled into the application.
 */
export default function AnimatedGridPattern() {
  return (
    <div className="pointer-events-none absolute inset-0 z-0 overflow-hidden bg-white" aria-hidden="true">
      <svg className="h-full w-full" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <pattern id="prudex-expanding-grid" width="36" height="36" patternUnits="userSpaceOnUse">
            <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#E5E7EB" strokeWidth="1" />
            <circle cx="18" cy="18" r="0.7" fill="#D1D5DB" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#prudex-expanding-grid)" />
      </svg>
      <div className="prudex-grid-lens absolute left-1/2 top-1/2 h-[34rem] w-[34rem] -translate-x-1/2 -translate-y-1/2 rounded-full border border-[#E5E7EB]/80" />
      <div className="absolute left-8 top-8 font-mono text-[10px] font-medium uppercase tracking-[0.22em] text-zinc-400">Prudex / 01</div>
      <div className="absolute bottom-8 right-8 font-mono text-[10px] font-medium uppercase tracking-[0.22em] text-zinc-400">Graph compiler</div>
    </div>
  );
}
