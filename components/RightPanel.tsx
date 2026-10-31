'use client';

import type { ReactNode } from 'react';
import { PanelRightClose, PanelRightOpen, Sparkles } from 'lucide-react';

type RightPanelProps = {
  open: boolean;
  signalCount: number;
  onToggle: () => void;
  actions?: ReactNode;
  children?: ReactNode;
};

export default function RightPanel({ open, signalCount, onToggle, actions, children }: RightPanelProps) {
  if (!open) {
    return <button type="button" onClick={onToggle} aria-label="Open founder board panel" className="absolute right-4 top-24 z-50 inline-flex items-center gap-2 rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-xs font-bold text-zinc-800 shadow-[0_8px_28px_rgba(17,24,39,0.12)] transition hover:border-zinc-400 hover:text-black">Founder board <PanelRightOpen size={16} /></button>;
  }

  return <aside className="z-40 flex h-full w-[390px] shrink-0 flex-col border-l border-[#E5E7EB] bg-white shadow-[-18px_0_54px_rgba(17,24,39,0.12)]">
    <header className="flex items-center justify-between border-b border-[#E5E7EB] px-5 py-3.5"><div><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-700"><Sparkles size={13} className="text-black" /> Founder board</div><p className="mt-1 text-xs text-zinc-500">{signalCount} signals · drag, pan, zoom</p></div><div className="flex items-center gap-2">{actions}<button type="button" onClick={onToggle} aria-label="Hide founder board panel" className="grid h-8 w-8 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-zinc-400 hover:text-black"><PanelRightClose size={15} /></button></div></header>
    {children}
  </aside>;
}
