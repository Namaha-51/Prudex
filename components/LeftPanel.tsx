'use client';

import { ChevronLeft, MessageSquareText, PanelLeftClose, PanelLeftOpen, UsersRound } from 'lucide-react';
import type { GraphData } from '@/lib/storage';

type MarketPersona = GraphData['market_sentiment']['personas'][number];

type LeftPanelProps = {
  data: GraphData['market_sentiment'];
  open: boolean;
  onToggle: () => void;
  onPersonaClick: (persona: MarketPersona) => void;
};

const SENTIMENT_TONES: Record<MarketPersona['sentiment'], { className: string; label: string }> = {
  POSITIVE: { className: 'border-emerald-200 bg-emerald-50 text-emerald-800 ring-emerald-100', label: 'positive' },
  CYNICAL: { className: 'border-red-200 bg-red-50 text-red-800 ring-red-100', label: 'cynical' },
  SKEPTICAL: { className: 'border-amber-200 bg-amber-50 text-amber-800 ring-amber-100', label: 'skeptical' },
  NEUTRAL: { className: 'border-slate-200 bg-slate-50 text-slate-700 ring-slate-100', label: 'neutral' },
};

export default function LeftPanel({ data, open, onToggle, onPersonaClick }: LeftPanelProps) {
  if (!open) {
    return <button type="button" onClick={onToggle} aria-label="Open market sentiment panel" className="absolute left-4 top-24 z-50 inline-flex items-center gap-2 rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-xs font-bold text-zinc-800 shadow-[0_8px_28px_rgba(17,24,39,0.12)] transition hover:border-zinc-400 hover:text-black"><PanelLeftOpen size={16} /> Market sentiment</button>;
  }

  return <aside className="z-40 flex h-full w-[360px] shrink-0 flex-col border-r border-[#E5E7EB] bg-white shadow-[18px_0_54px_rgba(17,24,39,0.12)]">
    <header className="flex items-center justify-between border-b border-[#E5E7EB] px-5 py-3.5">
      <div><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-700"><MessageSquareText size={13} /> Market sentiment</div><p className="mt-1 text-xs text-zinc-500">{data.personas.length} evaluated Indian personas</p></div>
      <button type="button" onClick={onToggle} aria-label="Hide market sentiment panel" className="grid h-8 w-8 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-zinc-400 hover:text-black"><PanelLeftClose size={15} /></button>
    </header>

    <div className="min-h-0 flex-1 overflow-y-auto p-4">
      <p className="mb-3 flex items-center gap-2 text-[10px] font-black uppercase tracking-[0.16em] text-zinc-500"><UsersRound size={13} /> Persona pressure test</p>
      <div className="space-y-2">
        {data.personas.map((persona) => {
          const tone = SENTIMENT_TONES[persona.sentiment];
          return <button key={persona.id} type="button" onClick={() => onPersonaClick(persona)} className="w-full rounded-xl border border-zinc-200 bg-white p-3 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-zinc-400 hover:shadow-md">
            <div className="flex items-start gap-3"><span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full border text-xs font-black ring-2 ${tone.className}`}>{persona.name.slice(0, 1).toUpperCase()}</span><span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-2"><span className="truncate text-sm font-bold text-zinc-950">{persona.name}</span><span className={`rounded px-1.5 py-0.5 text-[9px] font-black uppercase tracking-[0.1em] ${tone.className}`}>{tone.label}</span></span><span className="mt-1 block text-[10px] font-bold uppercase tracking-[0.08em] text-zinc-500">{persona.designation}</span><span className="mt-1.5 block text-[11px] leading-4 text-zinc-500"><strong className="font-bold text-zinc-700">Market importance:</strong> {persona.market_importance}</span><span className="mt-2 block line-clamp-4 text-xs leading-5 text-zinc-700">“{persona.verdict}”</span><span className="mt-2 flex items-center gap-1 text-[10px] font-bold text-zinc-500">Open 1:1 chat <ChevronLeft size={12} className="rotate-180" /></span></span></div>
          </button>;
        })}
      </div>

      <section className="mt-5 border-t border-zinc-100 pt-4"><p className="text-[10px] font-black uppercase tracking-[0.16em] text-zinc-500">Market notes</p><div className="mt-3 space-y-2">{data.reddit_insights.map((insight, index) => <article key={`${insight.thread}-${index}`} className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2.5"><h3 className="text-xs font-bold text-zinc-900">{insight.thread}</h3><p className="mt-1 text-xs leading-5 text-zinc-600">{insight.insight}</p></article>)}</div></section>
    </div>
  </aside>;
}
