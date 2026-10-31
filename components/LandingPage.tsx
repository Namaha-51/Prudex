'use client';

import { ArrowUpRight, Braces, GitFork, ScanSearch } from 'lucide-react';

interface LandingPageProps { onStart: () => void; }

export default function LandingPage({ onStart }: LandingPageProps) {
  return (
    <section className="relative z-10 flex min-h-[calc(100vh-76px)] w-full items-center justify-center px-5 py-16 text-center text-[#111827]">
      <div className="w-full max-w-5xl">
        <div className="mx-auto inline-flex items-center gap-2 rounded-full border border-[#E5E7EB] bg-white px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.17em] text-zinc-500 shadow-sm">
          <span className="h-1.5 w-1.5 rounded-full bg-black" /> Decision mapping for people building things
        </div>
        <h1 className="mx-auto mt-8 max-w-4xl text-balance text-5xl font-semibold leading-[0.98] tracking-[-0.065em] text-black sm:text-7xl">
          Stop guessing what to build next.
        </h1>
        <p className="mx-auto mt-7 max-w-2xl text-pretty text-base leading-8 text-zinc-600 sm:text-lg">
          Give Prudex a real brief. It maps the buyer, the cost, the hard parts, and the next move in one board you can interrogate.
        </p>
        <button type="button" onClick={onStart} className="group mt-10 inline-flex items-center gap-3 rounded-xl bg-black px-6 py-3.5 text-sm font-bold text-white shadow-[0_14px_32px_rgba(17,24,39,0.18)] transition duration-200 hover:-translate-y-0.5 hover:bg-[#111827] focus:outline-none focus:ring-2 focus:ring-black focus:ring-offset-2">
          Start Graph Mapping <ArrowUpRight size={17} className="transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
        </button>
        <div className="mx-auto mt-20 grid max-w-4xl grid-cols-1 divide-y divide-[#E5E7EB] border-y border-[#E5E7EB] bg-white/70 text-left sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          {[
            { icon: ScanSearch, title: 'Read the brief', body: 'The system starts with your buyer, price, problem, and route in.' },
            { icon: GitFork, title: 'See the pressure', body: 'Every branch shows what can stall the idea or make it move.' },
            { icon: Braces, title: 'Keep editing', body: 'Turn a useful chat reply into a connected graph node.' },
          ].map(({ icon: Icon, title, body }) => <div key={title} className="p-5 sm:p-6"><Icon size={18} strokeWidth={1.8} className="text-black" /><h2 className="mt-6 text-sm font-bold text-black">{title}</h2><p className="mt-2 text-sm leading-6 text-zinc-600">{body}</p></div>)}
        </div>
      </div>
    </section>
  );
}
