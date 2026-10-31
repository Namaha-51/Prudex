'use client';

import { FileOutput, Network } from 'lucide-react';

type TopNavProps = { signalCount: number; onExport: () => void };

export default function TopNav({ signalCount, onExport }: TopNavProps) {
  return (
    <header className="pointer-events-none absolute inset-x-5 top-5 z-50 flex items-center justify-between gap-4">
      <div className="pointer-events-auto inline-flex items-center gap-2.5 rounded-xl border border-[#E5E7EB] bg-white/95 px-3.5 py-2.5 shadow-[0_4px_20px_-2px_rgba(0,0,0,0.08)] backdrop-blur"><Network size={16} className="text-black" /><div><p className="font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">Prudex / Founder board</p><p className="mt-0.5 text-xs font-semibold text-black">{signalCount} connected signals</p></div></div>
      <button type="button" onClick={onExport} className="pointer-events-auto inline-flex items-center gap-2 rounded-xl border border-[#111827] bg-white px-3.5 py-2.5 text-xs font-bold text-black shadow-[0_4px_20px_-2px_rgba(0,0,0,0.1)] transition hover:bg-gray-50 focus:outline-none focus:ring-4 focus:ring-black/5"><FileOutput size={15} />Export Investor Deck</button>
    </header>
  );
}
