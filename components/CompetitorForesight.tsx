'use client';

import { Crosshair, GripHorizontal, Radar } from 'lucide-react';
import CompaniesThatTried from '@/components/CompaniesThatTried';
import type { CompetitorTier, GraphData } from '@/lib/types';

type CompetitorForesightProps = { data: GraphData['competitor_foresight'] };
type Competitor = GraphData['competitor_foresight']['named_competitors'][number];

const TIER_ORDER: Array<{ tier: CompetitorTier; label: string }> = [
  { tier: 'MNC_INCUMBENT', label: 'Big companies' },
  { tier: 'TRADITIONAL_BUSINESS', label: 'Local businesses' },
  { tier: 'LOCAL_HABIT', label: 'What people do on their own' },
  { tier: 'STARTUP', label: 'Newer companies' },
];

const EVIDENCE_TONE = {
  low: 'border-red-200 bg-red-50 text-red-800',
  medium: 'border-amber-200 bg-amber-50 text-amber-800',
  high: 'border-emerald-200 bg-emerald-50 text-emerald-800',
} as const;

function evidenceBadge(competitor: Competitor) {
  if (competitor.evidence_url) return <a href={competitor.evidence_url} target="_blank" rel="noreferrer" className="text-emerald-700 underline underline-offset-2">See source</a>;
  if (competitor.evidence_status === 'SOURCE_LINKED') return <span className="text-emerald-700">Has a source</span>;
  if (competitor.evidence_source.startsWith('Suggested by AI')) return <span className="text-amber-700">Suggested by AI, not checked</span>;
  return <span className="text-amber-700">Check with real buyers</span>;
}

function CompetitorCard({ competitor }: { competitor: Competitor }) {
  const answers = [
    ['Why buyers pick it', competitor.why_buyers_pick_it],
    ['Where it falls short', competitor.where_it_falls_short],
    ['What you should do', competitor.founder_move],
    ['What to find out', competitor.current_signal || competitor.recent_product_or_market_move],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  return <div className="rounded-lg border border-zinc-200 px-3 py-2.5">
    <div className="flex items-start justify-between gap-2">
      <span className="text-sm font-bold text-zinc-950">{competitor.name}</span>
      {typeof competitor.strength === 'number' && <span className="shrink-0 rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] font-bold text-zinc-600">Strength {competitor.strength}/100</span>}
    </div>
    {competitor.what_it_does && <p className="mt-1 text-xs leading-5 text-zinc-500">{competitor.what_it_does}</p>}
    {/* Boards saved before the three answers existed only have this one line. */}
    {!competitor.why_buyers_pick_it && <p className="mt-1 text-xs leading-5 text-zinc-700">{competitor.competitive_pressure}</p>}
    <dl className="mt-2 space-y-1.5">{answers.map(([label, text]) => <div key={label} className="grid grid-cols-[124px_1fr] gap-2 text-xs leading-5"><dt className="font-bold text-zinc-800">{label}</dt><dd className="text-zinc-700">{text}</dd></div>)}</dl>
    <div className="mt-2 flex items-start justify-between gap-3 border-t border-zinc-100 pt-2 text-[11px] leading-4 text-zinc-500"><span>{competitor.india_relevance}</span><span className="shrink-0 font-bold">{evidenceBadge(competitor)}</span></div>
  </div>;
}

const TIMELINE_LABELS = {
  months_down_the_line: 'Next few months',
  years_down_the_line: '2 to 5 years',
  decades_down_the_line: '10 years',
} as const;

export default function CompetitorForesight({ data }: CompetitorForesightProps) {
  const saturationTone = data.saturation_index >= 75
    ? 'border-red-200 bg-red-50 text-red-800'
    : data.saturation_index >= 45
      ? 'border-amber-200 bg-amber-50 text-amber-800'
      : 'border-emerald-200 bg-emerald-50 text-emerald-800';
  const tiered = data.named_competitors.some((competitor) => competitor.tier);

  return <aside aria-label="What buyers use today" className="flex h-full max-h-[900px] w-full max-w-[820px] select-none flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-[0_14px_38px_rgba(17,24,39,0.12)]">
    <header className="flex shrink-0 cursor-grab items-center justify-between border-b border-zinc-100 px-5 py-4 active:cursor-grabbing">
      <div className="flex items-center gap-3"><span className="grid h-9 w-9 place-items-center rounded-lg bg-black text-white"><Radar size={17} /></span><div><p className="text-[10px] font-black uppercase tracking-[0.18em] text-zinc-500">Competitors</p><p className="mt-0.5 text-sm font-semibold tracking-[-0.02em] text-zinc-950">What your buyers use or pay for today</p></div></div>
      <GripHorizontal size={19} className="text-zinc-400" aria-hidden="true" />
    </header>

    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
      <div className="rounded-xl border border-zinc-200 bg-zinc-50 px-3 py-2.5"><div className="flex items-center justify-between gap-3"><span className="text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500">How crowded it is</span><span className={`rounded-md border px-2 py-1 text-xs font-black ${saturationTone}`}>{data.saturation_index}/100</span></div><div className="mt-2 grid grid-cols-2 gap-2 text-[10px] font-bold uppercase tracking-[0.08em] text-zinc-500"><span>Strength of rivals <strong className="text-zinc-800">{data.incumbent_strength}</strong></span><span>Number of rivals <strong className="text-zinc-800">{data.category_density}</strong></span></div><p className="mt-1.5 text-[10px] leading-4 text-zinc-500">{data.saturation_formula}</p>{data.evidence_level && <div className="mt-2 border-t border-zinc-200 pt-2"><div className="flex items-center justify-between gap-3"><span className="text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500">How sure we are</span><span className={`rounded-md border px-2 py-1 text-xs font-black ${EVIDENCE_TONE[data.evidence_level]}`}>{data.confidence ?? '–'}/100 · {data.evidence_level}</span></div>{data.evidence_note && <p className="mt-1.5 text-[11px] leading-4 text-zinc-600">{data.evidence_note}</p>}</div>}</div>
      {data.durability && typeof data.durability.score === 'number' && <section className="rounded-xl border border-zinc-200 px-3 py-2.5"><div className="flex items-center justify-between gap-3"><span className="text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500">Can it last{data.sector_label ? ` · ${data.sector_label}` : ''}</span><span className="rounded-md border border-zinc-200 bg-zinc-50 px-2 py-1 text-xs font-black text-zinc-800">{data.durability.score}/100</span></div><p className="mt-1.5 text-[11px] leading-4 text-zinc-600">{data.durability.note}</p></section>}
      <section><div className="mb-2 flex items-center gap-2 text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500"><Crosshair size={13} /> How to stand out</div><p className="text-sm font-medium leading-5 text-zinc-800">{data.standout_wedge}</p></section>
      <section className="border-t border-zinc-100 pt-3"><p className="mb-2 text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500">What buyers choose today</p>{data.competitor_note && <p className="mb-2 text-xs leading-5 text-zinc-600">{data.competitor_note}</p>}{tiered ? <div className="space-y-3">{TIER_ORDER.map(({ tier, label }) => { const rows = data.named_competitors.filter((competitor) => competitor.tier === tier); return rows.length > 0 && <div key={tier}><p className="mb-1.5 text-[10px] font-black uppercase tracking-[0.12em] text-zinc-700">{label}</p><div className="space-y-2">{rows.map((competitor) => <CompetitorCard key={`${tier}-${competitor.name}`} competitor={competitor} />)}</div></div>; })}</div> : <div className="space-y-2">{data.named_competitors.map((competitor) => <CompetitorCard key={`${competitor.category}-${competitor.name}`} competitor={competitor} />)}</div>}</section>
      <CompaniesThatTried cases={data.real_cases ?? []} />
      <section className="border-t border-zinc-100 pt-3"><p className="mb-2 text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500">Where to look next</p><div className="space-y-2">{data.market_grounding.map((grounding) => <article key={grounding.id} className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2"><div className="flex items-center justify-between gap-2"><span className="text-[10px] font-black tracking-[0.1em] text-zinc-700">{({ YC: 'Startup list', INC42: 'News', LOCAL_WORKFLOW: 'Talk to buyers', FOUNDER_RESEARCH: 'Your research' } as const)[grounding.source_family]}</span><span className={grounding.evidence_status === 'SOURCE_LINKED' ? 'text-[9px] font-bold uppercase text-emerald-700' : 'text-[9px] font-bold uppercase text-amber-700'}>{grounding.evidence_status === 'SOURCE_LINKED' ? 'has a link' : 'do this yourself'}</span></div><p className="mt-1 text-[11px] font-semibold leading-4 text-zinc-800">{grounding.source_reference}</p><p className="mt-1 text-[11px] leading-4 text-zinc-600">{grounding.claim_or_research_angle}</p>{grounding.source_url && <a href={grounding.source_url} target="_blank" rel="noreferrer" className="mt-1.5 inline-block text-[10px] font-bold text-zinc-800 underline decoration-zinc-300 underline-offset-2 hover:decoration-zinc-900">Open source</a>}</article>)}</div></section>
      <section className="border-t border-zinc-100 pt-3"><p className="mb-2 text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500">What may happen next</p><div className="space-y-2.5">{(Object.keys(TIMELINE_LABELS) as Array<keyof typeof TIMELINE_LABELS>).map((key) => <div key={key} className="grid grid-cols-[110px_1fr] gap-2"><span className="pt-0.5 text-[10px] font-black uppercase tracking-[0.1em] text-zinc-400">{TIMELINE_LABELS[key]}</span><p className="text-xs leading-5 text-zinc-700">{data.foresight_timeline[key]}</p></div>)}</div></section>
    </div>
  </aside>;
}
