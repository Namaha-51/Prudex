'use client';

import { ChevronDown, ChevronUp, MessageSquareText } from 'lucide-react';
import type { GraphData } from '@/lib/storage';

type MarketSentimentBlockProps = {
  data: GraphData['market_sentiment'];
  collapsed: boolean;
  onToggle: () => void;
};

export default function MarketSentimentBlock({ data, collapsed, onToggle }: MarketSentimentBlockProps) {
  return (
    <section className="w-full overflow-hidden rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] font-mono shadow-[0_4px_20px_-2px_rgba(0,0,0,0.08)]">
      <header className="flex items-center justify-between gap-3 border-b border-[#E5E7EB] px-4 py-3"><div className="flex min-w-0 items-center gap-2 text-[11px] font-bold tracking-[0.14em] text-[#111827]"><MessageSquareText size={14} className="shrink-0" /><span className="truncate">MARKET SENTIMENT DATA</span></div><button type="button" onPointerDown={(event) => event.stopPropagation()} onClick={(event) => { event.stopPropagation(); onToggle(); }} aria-label={collapsed ? 'Expand market sentiment data' : 'Minimize market sentiment data'} className="grid h-6 w-6 shrink-0 place-items-center rounded border border-[#D1D5DB] bg-white text-black transition hover:border-black">{collapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}</button></header>
      {!collapsed && <div className="grid gap-4 p-4">
        <section><h3 className="text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-600">Consumer Sentiment Responses ({data.consumer_responses.length})</h3><ol className="mt-3 space-y-2">{data.consumer_responses.map((item, index) => <li key={`${item.persona}-${index}`} className="border-l-2 border-[#111827] pl-3 text-[11px] leading-5 text-zinc-700"><span className="font-bold text-black">{String(index + 1).padStart(2, '0')} · {item.persona}</span><p className="mt-0.5">“{item.response}”</p><span className="mt-1 block text-[9px] font-bold uppercase tracking-[0.1em] text-zinc-500">Source: {item.source}</span></li>)}</ol></section>
        <section className="border-t border-[#E5E7EB] pt-4"><h3 className="text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-600">Reddit-Backed Data / Insights</h3><div className="mt-3 space-y-2">{data.reddit_insights.map((item, index) => <article key={`${item.thread}-${index}`} className="rounded-lg border border-[#E5E7EB] bg-white px-3 py-2.5 text-[11px] leading-5 text-zinc-700"><h4 className="font-bold text-black">{item.thread}</h4><p className="mt-1">{item.insight}</p><span className="mt-1 block text-[9px] font-bold uppercase tracking-[0.1em] text-zinc-500">Source: {item.source}</span></article>)}</div></section>
      </div>}
    </section>
  );
}
