'use client';

import type { ReactNode } from 'react';

/**
 * A locally-owned light-mode Shader Card surface. It follows the sparse,
 * animated scan treatment of the referenced React-Bits component while
 * keeping the application independent of proprietary component source.
 */
export default function ShaderCard({ children }: { children: ReactNode }) {
  return (
    <div className="prudex-shader-card relative overflow-hidden rounded-[26px] border border-[#D1D5DB] bg-white/90 shadow-[0_24px_70px_rgba(17,24,39,0.12)] backdrop-blur-xl">
      <div className="prudex-shader-scan pointer-events-none absolute inset-x-0 top-0 h-px bg-black/20" />
      {children}
    </div>
  );
}
