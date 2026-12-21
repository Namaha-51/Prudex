'use client';

import { useEffect, useState } from 'react';

const STAGES = ['Reading your idea...', 'Asking simulated buyers...', 'Looking at what buyers use today...', 'Writing your next steps...'];

function LoaderMark() {
  return <svg viewBox="0 0 48 42" fill="none" aria-hidden="true" className="h-12 w-12"><circle cx="24" cy="8" r="6" fill="#000000" /><circle cx="9" cy="32" r="5" fill="#000000" /><circle cx="39" cy="32" r="5" fill="#000000" /><path d="M24 14 9 27M24 14l15 13" stroke="#000000" strokeWidth="2" strokeLinecap="round" /></svg>;
}

/** Light Framer-style Logo Zoom preloader. The entire overlay is white glass;
 * the mark scales outward on completion so the graph becomes the next frame. */
export default function MappingLoader() {
  const [stage, setStage] = useState(0);
  useEffect(() => { const interval = window.setInterval(() => setStage((current) => (current + 1) % STAGES.length), 2000); return () => window.clearInterval(interval); }, []);
  return <section className="fixed inset-0 z-30 grid place-items-center bg-white/90 px-5 text-[#111827] backdrop-blur-xl"><div className="flex max-w-md flex-col items-center text-center"><div className="prudex-logo-zoom grid h-28 w-28 place-items-center rounded-[28px] border border-[#E5E7EB] bg-white shadow-[0_18px_50px_rgba(17,24,39,0.14)]"><LoaderMark /></div><p className="mt-8 font-mono text-[10px] font-bold uppercase tracking-[0.2em] text-zinc-500">Prudex / working</p><h1 className="mt-3 text-2xl font-semibold tracking-[-0.04em] text-black">Building your board</h1><p key={stage} className="prudex-stage-enter mt-4 font-mono text-sm text-zinc-600">{STAGES[stage]}</p><div className="mt-7 flex gap-2">{STAGES.map((_, index) => <span key={index} className={`h-1.5 rounded-full transition-all duration-500 ${index === stage ? 'w-8 bg-black' : 'w-1.5 bg-zinc-300'}`} />)}</div></div></section>;
}
