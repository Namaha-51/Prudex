'use client';

import { useMemo, useState, type ReactNode } from 'react';
import { ChevronLeft, MessageSquareText, PanelLeftClose, PanelLeftOpen, Search, UsersRound } from 'lucide-react';
import type { GraphData } from '@/lib/types';

type MarketPersona = GraphData['market_sentiment']['personas'][number];

type LeftPanelProps = {
  data: GraphData['market_sentiment'];
  open: boolean;
  onToggle: () => void;
  onPersonaClick: (persona: MarketPersona) => void;
  /** Notes from real buyers, kept on their own tab so they are never mixed with simulated ones. */
  realTalks: ReactNode;
  realTalkCount: number;
};

type StanceFilter = 'all' | 'objecting' | 'open';

const SENTIMENT_TONES: Record<MarketPersona['sentiment'], { className: string; label: string }> = {
  POSITIVE: { className: 'border-emerald-200 bg-emerald-50 text-emerald-800 ring-emerald-100', label: 'positive' },
  CYNICAL: { className: 'border-red-200 bg-red-50 text-red-800 ring-red-100', label: 'distrustful' },
  SKEPTICAL: { className: 'border-amber-200 bg-amber-50 text-amber-800 ring-amber-100', label: 'doubtful' },
  NEGATIVE: { className: 'border-red-300 bg-red-100 text-red-900 ring-red-200', label: 'negative' },
  NEUTRAL: { className: 'border-slate-200 bg-slate-50 text-slate-700 ring-slate-100', label: 'neutral' },
};
const OBJECTING = new Set<MarketPersona['sentiment']>(['CYNICAL', 'SKEPTICAL', 'NEGATIVE']);
const SENTIMENT_ORDER: MarketPersona['sentiment'][] = ['POSITIVE', 'NEUTRAL', 'SKEPTICAL', 'CYNICAL', 'NEGATIVE'];
const BAR_COLORS: Record<MarketPersona['sentiment'], string> = {
  POSITIVE: 'bg-emerald-400', NEUTRAL: 'bg-slate-300', SKEPTICAL: 'bg-amber-400', CYNICAL: 'bg-red-400', NEGATIVE: 'bg-red-600',
};

export default function LeftPanel({ data, open, onToggle, onPersonaClick, realTalks, realTalkCount }: LeftPanelProps) {
  const [stance, setStance] = useState<StanceFilter>('all');
  const [segment, setSegment] = useState('all');
  const [query, setQuery] = useState('');
  const [tab, setTab] = useState<'simulated' | 'real'>('simulated');

  const segments = useMemo(() => Array.from(new Set(data.personas.map((persona) => persona.segment).filter((value): value is string => Boolean(value)))), [data.personas]);
  const counts = useMemo(() => {
    const tally = Object.fromEntries(SENTIMENT_ORDER.map((key) => [key, 0])) as Record<MarketPersona['sentiment'], number>;
    data.personas.forEach((persona) => { tally[persona.sentiment] += 1; });
    return tally;
  }, [data.personas]);
  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return data.personas.filter((persona) => {
      if (stance === 'objecting' && !OBJECTING.has(persona.sentiment)) return false;
      if (stance === 'open' && OBJECTING.has(persona.sentiment)) return false;
      if (segment !== 'all' && persona.segment !== segment) return false;
      if (!needle) return true;
      return [persona.name, persona.designation, persona.verdict, persona.top_issue, persona.personality_type].some((value) => value?.toLowerCase().includes(needle));
    });
  }, [data.personas, stance, segment, query]);

  if (!open) {
    return <button type="button" onClick={onToggle} aria-label="Open market sentiment panel" className="absolute left-4 top-24 z-50 inline-flex items-center gap-2 rounded-xl border border-zinc-200 bg-white px-3 py-2.5 text-xs font-bold text-zinc-800 shadow-[0_8px_28px_rgba(17,24,39,0.12)] transition hover:border-zinc-400 hover:text-black"><PanelLeftOpen size={16} /> Market sentiment</button>;
  }

  const total = data.personas.length || 1;
  const objecting = data.personas.filter((persona) => OBJECTING.has(persona.sentiment)).length;

  return <aside className="z-40 flex h-full w-[360px] shrink-0 flex-col border-r border-[#E5E7EB] bg-white shadow-[18px_0_54px_rgba(17,24,39,0.12)]">
    <header className="border-b border-[#E5E7EB] px-5 py-3.5">
      <div className="flex items-center justify-between">
        <div><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-700"><MessageSquareText size={13} /> Customer panel</div><p className="mt-1 text-xs text-zinc-500">{data.personas.length} simulated customers · {objecting} objecting</p></div>
        <button type="button" onClick={onToggle} aria-label="Hide market sentiment panel" className="grid h-8 w-8 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-zinc-400 hover:text-black"><PanelLeftClose size={15} /></button>
      </div>
      <div role="tablist" className="mt-3 grid grid-cols-2 gap-1 rounded-lg bg-zinc-100 p-1">{([['simulated', `Simulated buyers (${data.personas.length})`], ['real', `Real talks (${realTalkCount})`]] as const).map(([value, label]) => <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={`rounded-md px-2 py-1.5 text-[11px] font-bold transition ${tab === value ? 'bg-white text-black shadow-sm' : 'text-zinc-500 hover:text-black'}`}>{label}</button>)}</div>
      {tab === 'simulated' && <><div className="mt-3 flex h-2 overflow-hidden rounded-full bg-zinc-100" aria-label="Sentiment split">
        {SENTIMENT_ORDER.map((key) => counts[key] > 0 && <span key={key} title={`${counts[key]} ${SENTIMENT_TONES[key].label}`} className={BAR_COLORS[key]} style={{ width: `${(counts[key] / total) * 100}%` }} />)}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-zinc-500">{SENTIMENT_ORDER.map((key) => counts[key] > 0 && <span key={key} className="inline-flex items-center gap-1"><span className={`h-1.5 w-1.5 rounded-full ${BAR_COLORS[key]}`} />{counts[key]} {SENTIMENT_TONES[key].label}</span>)}</div></>}
    </header>

    {tab === 'real' ? <div className="min-h-0 flex-1 overflow-y-auto p-4">{realTalks}</div> : <><div className="space-y-2 border-b border-[#E5E7EB] px-4 py-3">
      <div className="flex gap-1.5">{(['all', 'objecting', 'open'] as StanceFilter[]).map((value) => <button key={value} type="button" onClick={() => setStance(value)} className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.08em] transition ${stance === value ? 'border-black bg-black text-white' : 'border-zinc-200 bg-white text-zinc-600 hover:border-zinc-400'}`}>{value}</button>)}</div>
      {segments.length > 1 && <select value={segment} onChange={(event) => setSegment(event.target.value)} aria-label="Filter by customer segment" className="h-8 w-full rounded-lg border border-zinc-200 bg-white px-2 text-xs text-zinc-700 outline-none focus:border-black"><option value="all">All buyer types ({segments.length})</option>{segments.map((value) => <option key={value} value={value}>{value}</option>)}</select>}
      <label className="flex h-8 items-center gap-2 rounded-lg border border-zinc-200 bg-white px-2 text-xs text-zinc-500 focus-within:border-black"><Search size={13} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search issues, names, personalities" className="min-w-0 flex-1 bg-transparent text-zinc-800 outline-none placeholder:text-zinc-400" /></label>
    </div>

    <div className="min-h-0 flex-1 overflow-y-auto p-4">
      <p className="mb-3 flex items-center gap-2 text-[10px] font-black uppercase tracking-[0.16em] text-zinc-500"><UsersRound size={13} /> {visible.length} of {data.personas.length} customers</p>
      <div className="space-y-2">
        {visible.map((persona) => {
          const tone = SENTIMENT_TONES[persona.sentiment];
          return <button key={persona.id} type="button" onClick={() => onPersonaClick(persona)} className="w-full rounded-xl border border-zinc-200 bg-white p-3 text-left shadow-sm transition hover:-translate-y-0.5 hover:border-zinc-400 hover:shadow-md">
            <div className="flex items-start gap-3"><span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full border text-xs font-black ring-2 ${tone.className}`}>{persona.name.slice(0, 1).toUpperCase()}</span><span className="min-w-0 flex-1">
              <span className="flex items-center justify-between gap-2"><span className="truncate text-sm font-bold text-zinc-950">{persona.name}</span><span className={`rounded px-1.5 py-0.5 text-[9px] font-black uppercase tracking-[0.1em] ${tone.className}`}>{tone.label}</span></span>
              <span className="mt-1 block text-[10px] font-bold uppercase tracking-[0.08em] text-zinc-500">{persona.segment ?? persona.designation}{persona.city ? ` · ${persona.city}` : ''}</span>
              {persona.personality_type && <span title={persona.personality_trait} className="mt-1.5 inline-block rounded-full border border-zinc-200 bg-zinc-50 px-2 py-0.5 text-[10px] font-semibold text-zinc-700">{persona.personality_type}</span>}
              {persona.top_issue
                ? <span className="mt-1.5 block text-[11px] leading-4 text-zinc-600"><strong className="font-bold text-zinc-800">Issue:</strong> {persona.top_issue}</span>
                : <span className="mt-1.5 block text-[11px] leading-4 text-zinc-500"><strong className="font-bold text-zinc-700">Why they matter:</strong> {persona.market_importance}</span>}
              <span className="mt-2 block line-clamp-3 text-xs leading-5 text-zinc-700">“{persona.verdict}”</span>
              <span className="mt-2 flex items-center gap-1 text-[10px] font-bold text-zinc-500">Open 1:1 chat <ChevronLeft size={12} className="rotate-180" /></span>
            </span></div>
          </button>;
        })}
        {visible.length === 0 && <p className="rounded-xl border border-dashed border-zinc-200 px-3 py-6 text-center text-xs text-zinc-500">No customers match these filters.</p>}
      </div>

      <section className="mt-5 border-t border-zinc-100 pt-4">
        <p className="text-[10px] font-black uppercase tracking-[0.16em] text-zinc-500">Real companies like yours</p>
        {(data.market_precedents ?? []).length === 0
          ? <p className="mt-3 rounded-lg border border-dashed border-zinc-200 px-3 py-3 text-xs leading-5 text-zinc-500">We found no close match in our lists of real companies (YC and Wikidata). Ask real buyers before you assume people want this.</p>
          : <div className="mt-3 space-y-2">{(data.market_precedents ?? []).map((precedent) => <article key={precedent.case_id} className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2.5">
            <h3 className="text-xs font-bold text-zinc-900">{precedent.title}</h3>
            <p className="mt-1 text-xs leading-5 text-zinc-600">{precedent.insight}</p>
            <p className="mt-1.5 text-[10px] font-bold uppercase tracking-[0.08em] text-zinc-500">{precedent.source_url ? <a href={precedent.source_url} target="_blank" rel="noopener noreferrer" className="underline decoration-zinc-300 underline-offset-2 hover:text-black">{precedent.source_type}</a> : precedent.source_type} · {precedent.case_id}</p>
          </article>)}</div>}
      </section>
    </div></>}
  </aside>;
}
