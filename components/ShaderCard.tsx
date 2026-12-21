'use client';

import type { ReactNode } from 'react';

/** The white rounded card behind the form. */
export default function ShaderCard({ children }: { children: ReactNode }) {
  return (
    <div className="prudex-shader-card relative overflow-hidden rounded-[26px] border border-[#D1D5DB] bg-white/90 shadow-[0_24px_70px_rgba(17,24,39,0.12)] backdrop-blur-xl">
      {children}
    </div>
  );
}
