'use client';

import { ExternalLink, History } from 'lucide-react';
import type { RealCase } from '@/lib/types';

const STATUS_STYLE: Record<RealCase['status'], { label: string; className: string }> = {
  Active: { label: 'Still operating', className: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
  Public: { label: 'Public', className: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
  Acquired: { label: 'Acquired', className: 'border-sky-200 bg-sky-50 text-sky-800' },
  Inactive: { label: 'Shut down', className: 'border-red-200 bg-red-50 text-red-800' },
};

function CaseCard({ item }: { item: RealCase }) {
  const status = STATUS_STYLE[item.status];
  const takeaway = item.one_liner || item.description;
  const link = item.source_url || item.website;
  const meta = [item.batch || (item.launched_year ? `founded ${item.launched_year}` : ''), item.regions[0], item.industry].filter(Boolean).join(' · ');
  return <article className="rounded-lg border border-zinc-200 px-3 py-2.5">
    <div className="flex items-start justify-between gap-2">
      <span className="text-sm font-bold text-zinc-950">{item.name}</span>
      <span className={`shrink-0 rounded-md border px-1.5 py-0.5 text-[9px] font-black uppercase tracking-[0.1em] ${status.className}`}>{status.label}</span>
    </div>
    {meta && <p className="mt-0.5 text-[10px] font-semibold text-zinc-500">{meta}</p>}
    {takeaway && <p className="mt-1 line-clamp-3 text-xs leading-5 text-zinc-600">{takeaway}</p>}
    <div className="mt-2 flex items-center justify-between gap-2 text-[9px] font-bold uppercase tracking-[0.08em] text-zinc-500">
      <span>Match {Math.round(item.similarity * 100)}%</span>
      {link
        ? <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-zinc-800 underline decoration-zinc-300 underline-offset-2 hover:decoration-zinc-900">{item.source_type} <ExternalLink size={10} aria-hidden="true" /></a>
        : <span>{item.source_type}</span>}
    </div>
  </article>;
}

/** Real companies that tried something similar, with their outcome and a link to verify it. */
export default function CompaniesThatTried({ cases }: { cases: RealCase[] }) {
  const sorted = [...cases].sort((a, b) => b.similarity - a.similarity);
  const shutDown = sorted.filter((item) => item.status === 'Inactive').length;
  return <section className="border-t border-zinc-100 pt-3">
    <p className="mb-1 flex items-center gap-2 text-[10px] font-black uppercase tracking-[0.15em] text-zinc-500"><History size={13} /> Companies that tried this</p>
    {sorted.length === 0
      ? <p className="rounded-lg border border-dashed border-zinc-200 px-3 py-3 text-xs leading-5 text-zinc-500">We found no close match in our lists of real companies (YC and Wikidata). The lists are not complete, so look for local businesses too.</p>
      : <>
        <p className="mb-2 text-[11px] leading-4 text-zinc-500">{sorted.length} close {sorted.length === 1 ? 'match' : 'matches'}, {shutDown} shut down. We know if they are open or shut, not why.</p>
        <div className="space-y-2">{sorted.map((item) => <CaseCard key={item.id} item={item} />)}</div>
      </>}
  </section>;
}
