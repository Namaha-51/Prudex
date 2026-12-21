'use client';

import { useEffect, useMemo, useState } from 'react';
import { Check, Clipboard, FileText, X } from 'lucide-react';
import type { GraphData } from '@/lib/types';

export type InvestorDeckBrief = {
  concept: string;
  targetUser: string;
  coreProblem: string;
  expectedPricePoint: string;
  acquisitionChannel: string;
};

type InvestorDeckModalProps = {
  open: boolean;
  onClose: () => void;
  brief: InvestorDeckBrief;
  graph: GraphData;
};

function isRiskNode(node: GraphData['nodes'][number]) {
  return node.node_type === 'drop_off' || node.type === 'risk' || node.type === 'bottleneck';
}

function nodeTitle(node: GraphData['nodes'][number]) {
  return node.node_verdict || node.label;
}

function deckMarkdown(brief: InvestorDeckBrief, graph: GraphData, risks: GraphData['nodes']) {
  const execution = graph.board_summary.tactical_execution.map((note, index) => `${index + 1}. ${note}`).join('\n');
  const kpis = graph.board_summary.core_kpis.map((note) => `- ${note}`).join('\n');
  const metrics = graph.board_summary.hard_data_metrics.map((note) => `- ${note}`).join('\n');
  const riskNotes = risks.length
    ? risks.map((node) => `- **${nodeTitle(node)}** — ${node.detailed_analysis || node.summary || node.metric || 'Founder review required.'}`).join('\n')
    : '- No big risks found yet. Check with real buyers before you spend more.';

  return `# Investor Brief — ${brief.concept}\n\n## Slide 1 — The Idea\n- **Concept:** ${brief.concept}\n- **Target buyer:** ${brief.targetUser}\n- **Problem:** ${brief.coreProblem}\n- **Price:** ${brief.expectedPricePoint}\n- **How buyers find it:** ${brief.acquisitionChannel}\n\n## Slide 2 — What Could Go Wrong\n${riskNotes}\n\n## Slide 3 — What Happens Next\n### Numbers to Track\n${kpis}\n\n### Targets to Test\n${metrics}\n\n### Step by Step\n${execution}`;
}

export default function InvestorDeckModal({ open, onClose, brief, graph }: InvestorDeckModalProps) {
  const [copied, setCopied] = useState(false);
  const risks = useMemo(() => graph.nodes.filter(isRiskNode).slice(0, 4), [graph.nodes]);
  const markdown = useMemo(() => deckMarkdown(brief, graph, risks), [brief, graph, risks]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const copyDeck = async () => {
    await navigator.clipboard.writeText(markdown);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2200);
  };

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-white/80 p-4 backdrop-blur-md" role="dialog" aria-modal="true" aria-labelledby="investor-deck-title" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="max-h-[92vh] w-full max-w-6xl overflow-y-auto rounded-2xl border border-[#111827] bg-white p-5 shadow-[0_24px_80px_rgba(17,24,39,0.16)] sm:p-7">
        <header className="flex items-start justify-between gap-5 border-b border-[#E5E7EB] pb-5">
          <div>
            <div className="flex items-center gap-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-500"><FileText size={15} className="text-black" /> Investor-ready brief</div>
            <h2 id="investor-deck-title" className="mt-2 text-2xl font-semibold tracking-[-0.05em] text-black">Your idea in three slides</h2>
            <p className="mt-2 text-sm text-zinc-600">Built from your idea, the main risks and your next steps.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close investor deck" className="grid h-9 w-9 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-black hover:text-black"><X size={17} /></button>
        </header>

        <div className="mt-6 grid gap-4 lg:grid-cols-3">
          <article className="min-h-[300px] rounded-xl border border-[#111827] bg-white p-5 shadow-[0_4px_20px_-2px_rgba(0,0,0,0.08)]">
            <div className="font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">01 / The idea</div>
            <h3 className="mt-5 text-xl font-semibold tracking-[-0.04em] text-black">{brief.concept}</h3>
            <dl className="mt-6 space-y-4 text-sm leading-6"><div><dt className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Buyer</dt><dd className="mt-1 text-zinc-800">{brief.targetUser}</dd></div><div><dt className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Problem</dt><dd className="mt-1 text-zinc-800">{brief.coreProblem}</dd></div><div className="grid grid-cols-2 gap-3"><div><dt className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Price</dt><dd className="mt-1 font-semibold text-black">{brief.expectedPricePoint}</dd></div><div><dt className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">How buyers find it</dt><dd className="mt-1 text-zinc-800">{brief.acquisitionChannel}</dd></div></div></dl>
          </article>

          <article className="min-h-[300px] rounded-xl border border-red-300 bg-red-50/50 p-5 shadow-[0_4px_20px_-2px_rgba(127,29,29,0.08)]">
            <div className="font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-red-700">02 / Risks</div>
            <h3 className="mt-5 text-xl font-semibold tracking-[-0.04em] text-black">What could go wrong</h3>
            <div className="mt-5 space-y-3">{risks.length ? risks.map((node) => <div key={node.id} className="border-l-2 border-[#E82034] pl-3"><h4 className="text-sm font-bold text-black">{nodeTitle(node)}</h4><p className="mt-1 text-xs leading-5 text-zinc-700">{node.summary || node.metric || node.detailed_analysis}</p></div>) : <p className="text-sm leading-6 text-zinc-700">No big risks found yet. Talk to real buyers before you spend more.</p>}</div>
          </article>

          <article className="min-h-[300px] rounded-xl border border-emerald-300 bg-emerald-50/40 p-5 shadow-[0_4px_20px_-2px_rgba(6,78,59,0.08)]">
            <div className="font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-emerald-800">03 / Next steps</div>
            <h3 className="mt-5 text-xl font-semibold tracking-[-0.04em] text-black">What to do next</h3>
            <div className="mt-5 space-y-5"><div><p className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Numbers to track</p><ul className="mt-1.5 space-y-1 text-sm leading-5 text-zinc-800">{graph.board_summary.core_kpis.slice(0, 3).map((item) => <li key={item}>• {item}</li>)}</ul></div><div><p className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Targets to test</p><ul className="mt-1.5 space-y-1 text-sm leading-5 text-zinc-800">{graph.board_summary.hard_data_metrics.slice(0, 3).map((item) => <li key={item}>• {item}</li>)}</ul></div><ol className="space-y-1.5 text-sm leading-5 text-zinc-800">{graph.board_summary.tactical_execution.slice(0, 3).map((note, index) => <li key={note} className="flex gap-2"><span className="font-mono text-emerald-800">0{index + 1}</span><span>{note}</span></li>)}</ol></div>
          </article>
        </div>

        <footer className="mt-6 flex flex-col gap-3 border-t border-[#E5E7EB] pt-5 sm:flex-row sm:items-center sm:justify-between"><p className="font-mono text-[11px] leading-5 text-zinc-500">Copies the text so you can paste it into Notion or an email.</p><button type="button" onClick={() => void copyDeck()} className="inline-flex items-center justify-center gap-2 rounded-lg border border-black bg-white px-4 py-2.5 text-sm font-bold text-black shadow-[0_4px_14px_rgba(17,24,39,0.1)] transition hover:bg-gray-50">{copied ? <Check size={16} /> : <Clipboard size={16} />}{copied ? 'Copied to clipboard' : 'Copy text'}</button></footer>
      </section>
    </div>
  );
}
