'use client';

import { useEffect, useMemo, useState } from 'react';
import { Activity, AlertTriangle, ChevronDown, ChevronUp, Radio, ShieldAlert } from 'lucide-react';
import type { GraphData } from '@/lib/storage';

type IntelEvent = { code: string; severity: 'warning' | 'watch' | 'positive'; source: string; message: string };
type IntelPayload = { status: 'active' | 'watch' | 'warning'; headline: string; events: IntelEvent[]; generated_at: string };

type LiveIntelBlockProps = {
  node: GraphData['nodes'][number] | null;
  graph: GraphData;
  idea: string;
  collapsed?: boolean;
  onToggle?: () => void;
};

const EMPTY_INTEL: IntelPayload = {
  status: 'watch',
  headline: 'Select a board signal to inspect live market pressure.',
  events: [],
  generated_at: '',
};

function severityClasses(status: IntelPayload['status']) {
  return status === 'warning'
    ? { dot: 'bg-[#E82034]', text: 'text-[#B91C1C]', border: 'border-red-200' }
    : status === 'active'
      ? { dot: 'bg-emerald-500', text: 'text-emerald-700', border: 'border-emerald-200' }
      : { dot: 'bg-amber-500', text: 'text-amber-700', border: 'border-amber-200' };
}

export default function LiveIntelBlock({ node, graph, idea, collapsed = false, onToggle }: LiveIntelBlockProps) {
  const [intel, setIntel] = useState<IntelPayload>(EMPTY_INTEL);
  const [resolvedSignature, setResolvedSignature] = useState('');
  const nodeSignature = useMemo(() => node ? `${node.id}:${node.metric ?? ''}:${node.detailed_analysis ?? ''}` : '', [node]);
  const displayedIntel = node ? intel : EMPTY_INTEL;
  const displayedLoading = Boolean(node) && nodeSignature !== resolvedSignature;
  const accent = severityClasses(displayedIntel.status);

  useEffect(() => {
    if (!node) return;
    const controller = new AbortController();
    void fetch('http://localhost:8000/api/live-intel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: controller.signal,
      body: JSON.stringify({ node, idea, active_nodes: graph.nodes.slice(0, 28) }),
    })
      .then(async (response) => {
        if (!response.ok) throw new Error('Threat-intel stream is unavailable.');
        return response.json() as Promise<IntelPayload>;
      })
      .then((payload) => {
        setIntel({
          status: payload.status ?? 'watch',
          headline: payload.headline?.trim() || 'No focused threat signal was returned for this node.',
          events: Array.isArray(payload.events) ? payload.events.slice(0, 3) : [],
          generated_at: payload.generated_at ?? '',
        });
        setResolvedSignature(nodeSignature);
      })
      .catch((error: unknown) => {
        if ((error as Error).name === 'AbortError') return;
        setIntel({ status: 'watch', headline: 'Local threat intel is temporarily unavailable. The selected board signal remains available for review.', events: [], generated_at: '' });
        setResolvedSignature(nodeSignature);
      })
    return () => controller.abort();
  }, [nodeSignature, node, idea, graph.nodes]);

  return (
    <section aria-live="polite" className="w-full overflow-hidden rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] font-mono shadow-[0_4px_20px_-2px_rgba(0,0,0,0.08)]">
      <header className="flex items-center justify-between gap-3 border-b border-[#E5E7EB] px-4 py-3"><div className="flex min-w-0 items-center gap-2 text-[11px] font-bold tracking-[0.14em] text-[#111827]"><span className={`relative flex h-2.5 w-2.5 ${displayedLoading ? 'animate-pulse' : ''}`}><span className={`absolute inline-flex h-full w-full rounded-full ${accent.dot} opacity-35 ${displayedLoading ? 'animate-ping' : ''}`} /><span className={`relative inline-flex h-2.5 w-2.5 rounded-full ${accent.dot}`} /></span><span className="truncate">LIVE DATA</span></div><div className="flex shrink-0 items-center gap-2 text-[9px] font-bold uppercase tracking-[0.12em] text-zinc-500">{displayedLoading ? <Activity size={12} className="animate-pulse" /> : <Radio size={12} />}{displayedLoading ? 'sampling' : 'stream'}{onToggle && <button type="button" onPointerDown={(event) => event.stopPropagation()} onClick={(event) => { event.stopPropagation(); onToggle(); }} aria-label={collapsed ? 'Expand live data' : 'Minimize live data'} className="grid h-6 w-6 place-items-center rounded border border-[#D1D5DB] bg-white text-black transition hover:border-black">{collapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}</button>}</div></header>
      {!collapsed && <div className="p-4"><div className={`flex gap-2 border-l-2 ${accent.border} pl-3`}><ShieldAlert size={15} className={`mt-0.5 shrink-0 ${accent.text}`} /><p className="text-[12px] font-semibold leading-5 text-[#111827]">{displayedIntel.headline}</p></div>{displayedIntel.events.length > 0 && <div className="mt-3 space-y-2 border-t border-[#E5E7EB] pt-3">{displayedIntel.events.map((event) => <div key={`${event.code}-${event.message}`} className="flex gap-2 text-[11px] leading-5 text-zinc-700"><AlertTriangle size={13} className={event.severity === 'warning' ? 'mt-0.5 shrink-0 text-[#E82034]' : 'mt-0.5 shrink-0 text-zinc-500'} /><p><span className="font-bold text-black">[{event.code}]</span> {event.message}<span className="mt-1 block text-[9px] font-bold uppercase tracking-[0.1em] text-zinc-500">Source: {event.source}</span></p></div>)}</div>}<div className="mt-3 flex justify-between border-t border-[#E5E7EB] pt-2 text-[9px] font-bold uppercase tracking-[0.1em] text-zinc-400"><span>{node ? node.node_verdict || node.label : 'No active signal'}</span><span>{displayedIntel.generated_at || 'on selection'}</span></div></div>}
    </section>
  );
}
