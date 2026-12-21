'use client';

import { ArrowLeft, ArrowRight, Braces } from 'lucide-react';
import type { FormEvent } from 'react';
import ShaderCard from '@/components/ShaderCard';

export interface SimulationFields {
  concept: string;
  targetUser: string;
  coreProblem: string;
  expectedPricePoint: string;
  acquisitionChannel: string;
}

// Sent by the backend when it is not confident which kind of business this is.
export interface Clarification {
  needs_input: true;
  reason: 'ambiguous' | 'too_thin';
  question: string;
  options: Array<{ domain: string; label: string; example: string; examples?: Array<{ name: string; text: string; source: string; real_company: boolean }> }>;
  confidence: { domain: string; runner_up: string; top: number; second: number; gap: number; level: string };
}

interface SimulationFormProps {
  fields: SimulationFields;
  error: string | null;
  clarification?: Clarification | null;
  onChoose?: (domain: string) => void;
  onBack: () => void;
  onChange: (fields: SimulationFields) => void;
  onSubmit: (fields: SimulationFields) => void;
}

const FIELDS: Array<{ key: keyof SimulationFields; label: string; hint: string; multiline?: boolean }> = [
  { key: 'concept', label: 'Your idea', hint: 'Payroll software for small garment factories' },
  { key: 'targetUser', label: 'Who will buy it', hint: 'Garment factory owners in Tiruppur' },
  { key: 'coreProblem', label: 'The problem it solves', hint: 'Wages are worked out by hand in registers, so mistakes and arguments happen every week', multiline: true },
  { key: 'expectedPricePoint', label: 'Your price', hint: 'Rs 3,000 a month per factory' },
  { key: 'acquisitionChannel', label: 'How buyers will find you', hint: 'Tax consultants who already visit these factories' },
];

export default function SimulationForm({ fields, error, clarification, onChoose, onBack, onChange, onSubmit }: SimulationFormProps) {
  const missing = Object.values(fields).some((value) => !value.trim());
  const update = (key: keyof SimulationFields, value: string) => onChange({ ...fields, [key]: value });
  const submit = (event: FormEvent) => { event.preventDefault(); if (!missing) onSubmit(fields); };

  return <section className="relative z-10 flex min-h-[calc(100vh-76px)] items-center justify-center px-5 py-10 text-[#111827]"><form onSubmit={submit} className="w-full max-w-4xl"><ShaderCard><div className="p-6 sm:p-9"><div className="flex items-start justify-between gap-5"><div><div className="flex items-center gap-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-500"><Braces size={14} /> Your details</div><h1 className="mt-4 text-3xl font-semibold tracking-[-0.05em] text-black sm:text-4xl">Tell us about your business.</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-zinc-600">Five fields. No pitch deck language. The more exact you are about the place, the price and the buyer, the more useful your board will be.</p></div><button type="button" onClick={onBack} className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-[#E5E7EB] bg-white px-3 py-2 text-xs font-bold text-zinc-700 shadow-sm transition hover:border-zinc-400 hover:text-black"><ArrowLeft size={14} /> Back</button></div>{error && <div role="alert" className="mt-6 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm leading-6 text-red-700">{error}</div>}{clarification && <div role="status" className="mt-6 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3"><p className="text-sm font-semibold leading-6 text-amber-900">{clarification.question}</p><p className="mt-1 text-xs leading-5 text-amber-800">{clarification.reason === 'too_thin' ? 'Your brief is too short to tell. Pick the closest option, or add more detail to the fields below and try again.' : 'Your brief fits two kinds of business. Pick the one that matches, or edit the fields below.'}</p><div className={`mt-3 grid gap-2 ${clarification.options.length > 2 ? 'sm:grid-cols-3' : 'sm:grid-cols-2'}`}>{clarification.options.map((option) => <button key={option.domain} type="button" onClick={() => onChoose?.(option.domain)} className="rounded-lg border border-amber-300 bg-white px-3 py-2.5 text-left transition hover:border-black"><span className="block text-sm font-bold text-black">{option.label}</span>{option.examples && option.examples.length > 0 ? <span className="mt-1 block space-y-0.5">{option.examples.map((example) => <span key={`${example.name}-${example.text}`} className="block text-xs leading-5 text-zinc-600">{example.real_company ? <><strong className="font-semibold text-zinc-800">{example.name}</strong> — {example.text}</> : <>e.g. {example.text}</>}</span>)}</span> : <span className="mt-1 block text-xs leading-5 text-zinc-600">e.g. {option.example}</span>}</button>)}</div></div>}<div className="mt-8 grid grid-cols-1 gap-5 sm:grid-cols-2">{FIELDS.map(({ key, label, hint, multiline }) => <label key={key} className={multiline ? 'sm:col-span-2' : ''}><span className="mb-2 block font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-600">{label} <span className="text-black">*</span></span>{multiline ? <textarea required value={fields[key]} onChange={(event) => update(key, event.target.value)} placeholder={hint} rows={4} className="w-full resize-y rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] px-3.5 py-3 font-mono text-[13px] leading-6 text-black outline-none placeholder:text-zinc-400 focus:border-black focus:bg-white focus:ring-4 focus:ring-black/[0.04]" /> : <input required value={fields[key]} onChange={(event) => update(key, event.target.value)} placeholder={hint} className="h-12 w-full rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] px-3.5 font-mono text-[13px] text-black outline-none placeholder:text-zinc-400 focus:border-black focus:bg-white focus:ring-4 focus:ring-black/[0.04]" />}</label>)}</div><div className="mt-8 flex flex-col gap-4 border-t border-[#E5E7EB] pt-6 sm:flex-row sm:items-center sm:justify-between"><p className="max-w-md font-mono text-[11px] leading-5 text-zinc-500">Your answers are used to write every card on the board.</p><button type="submit" disabled={missing} className="inline-flex items-center justify-center gap-2 rounded-lg bg-black px-5 py-3 text-sm font-bold text-white shadow-[0_12px_24px_rgba(17,24,39,0.16)] transition hover:bg-[#111827] disabled:cursor-not-allowed disabled:bg-zinc-300">Make my board <ArrowRight size={16} /></button></div></div></ShaderCard></form></section>;
}
