'use client';

import { useState } from 'react';
import { Loader2, Plus, Trash2 } from 'lucide-react';
import { ApiError, apiFetch } from '@/lib/api';
import { cardStatus, cardTitle } from '@/lib/labels';
import type { GraphData, InterviewAnswer, InterviewNote } from '@/lib/types';

type InterviewNotesProps = {
  graph: GraphData;
  onSave: (interviews: InterviewNote[], confidence: ConfidenceUpdate) => void;
  onOpenIssue: (nodeId: string) => void;
};

/** The confidence fields the API recomputes from the talks. */
export type ConfidenceUpdate = Pick<GraphData['competitor_foresight'], 'confidence' | 'confidence_inputs' | 'confidence_parts' | 'evidence_level' | 'evidence_note'>;

const ANSWERS: Array<{ value: InterviewAnswer; label: string; tone: string }> = [
  { value: 'would_buy', label: 'Would buy', tone: 'border-emerald-200 bg-emerald-50 text-emerald-800' },
  { value: 'would_not', label: 'Would not buy', tone: 'border-red-200 bg-red-50 text-red-800' },
  { value: 'unsure', label: 'Not sure', tone: 'border-amber-200 bg-amber-50 text-amber-800' },
];

export default function InterviewNotes({ graph, onSave, onOpenIssue }: InterviewNotesProps) {
  const [role, setRole] = useState('');
  const [said, setSaid] = useState('');
  const [answer, setAnswer] = useState<InterviewAnswer | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const interviews = graph.interviews ?? [];
  const ready = role.trim().length >= 2 && said.trim().length >= 5 && answer !== null;

  /** Link every talk to a risk, recompute the confidence on the server, then save. */
  const update = async (next: InterviewNote[]): Promise<boolean> => {
    setSaving(true); setError(null);
    const foresight = graph.competitor_foresight;
    try {
      const { links, ...confidence } = await apiFetch<ConfidenceUpdate & { links: Array<string | null> }>('interviews', { body: {
        notes: next.map((note) => ({ role: note.role, said: note.said, answer: note.answer })),
        issues: graph.nodes.filter((node) => cardStatus(node) === 'RED').slice(0, 60).map((node) => ({ id: node.id, text: `${cardTitle(node)}. ${node.problem_statement}`.slice(0, 2000) })),
        confidence_inputs: foresight.confidence_inputs ?? null,
        prompt: graph.prompt ?? '',
        similarities: (foresight.real_cases ?? []).slice(0, 20).map((item) => item.similarity),
      } });
      onSave(next.map((note, index) => ({ ...note, node_id: links[index] ?? null })), confidence);
      return true;
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'The note could not be saved. Check that the API is running and try again.');
      return false;
    } finally { setSaving(false); }
  };

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!ready || !answer || saving) return;
    const note: InterviewNote = { id: crypto.randomUUID(), role: role.trim(), said: said.trim(), answer, added_on: new Date().toISOString().slice(0, 10), node_id: null };
    if (await update([...interviews, note])) { setRole(''); setSaid(''); setAnswer(null); }
  };

  return <div>
    <form onSubmit={add} className="space-y-2.5 rounded-xl border border-zinc-200 bg-zinc-50 p-3">
      <p className="text-xs leading-5 text-zinc-600">Talked to a real buyer? Write it here. Do not write names or phone numbers, only the person&apos;s role.</p>
      <label className="block text-[11px] font-bold text-zinc-800">Their role<input value={role} onChange={(event) => setRole(event.target.value)} maxLength={80} placeholder="Example: kirana shop owner" className="mt-1 h-9 w-full rounded-lg border border-zinc-200 bg-white px-2 text-xs font-normal text-zinc-800 outline-none placeholder:text-zinc-400 focus:border-black" /></label>
      <label className="block text-[11px] font-bold text-zinc-800">What they said<textarea value={said} onChange={(event) => setSaid(event.target.value)} maxLength={1500} rows={3} placeholder="Use their own words" className="mt-1 w-full rounded-lg border border-zinc-200 bg-white px-2 py-1.5 text-xs font-normal leading-5 text-zinc-800 outline-none placeholder:text-zinc-400 focus:border-black" /></label>
      <fieldset><legend className="text-[11px] font-bold text-zinc-800">Would they buy?</legend><div className="mt-1 flex flex-wrap gap-1.5">{ANSWERS.map(({ value, label, tone }) => <button key={value} type="button" aria-pressed={answer === value} onClick={() => setAnswer(value)} className={`rounded-full border px-2.5 py-1 text-[11px] font-bold transition ${answer === value ? tone : 'border-zinc-200 bg-white text-zinc-600 hover:border-zinc-400'}`}>{label}</button>)}</div></fieldset>
      {error && <p role="alert" className="text-xs leading-5 text-red-700">{error}</p>}
      <button type="submit" disabled={!ready || saving} className="inline-flex items-center gap-1.5 rounded-lg bg-black px-3 py-2 text-xs font-bold text-white transition hover:bg-[#111827] disabled:cursor-not-allowed disabled:bg-zinc-300">{saving ? <Loader2 size={13} className="animate-spin" /> : <Plus size={13} />} Save this talk</button>
    </form>

    <div className="mt-3 space-y-2">
      {interviews.length === 0 && <p className="rounded-xl border border-dashed border-zinc-200 px-3 py-6 text-center text-xs text-zinc-500">No real talks yet. Five good ones will tell you more than this whole board.</p>}
      {interviews.map((note) => {
        const shown = ANSWERS.find(({ value }) => value === note.answer) ?? ANSWERS[2];
        const issue = graph.nodes.find((node) => node.id === note.node_id);
        return <article key={note.id} className="rounded-xl border border-zinc-300 bg-white p-3">
          <div className="flex items-start justify-between gap-2"><span className="text-sm font-bold text-zinc-950">{note.role}</span><span className="flex shrink-0 items-center gap-1.5"><span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${shown.tone}`}>{shown.label}</span><button type="button" disabled={saving} onClick={() => void update(interviews.filter(({ id }) => id !== note.id))} aria-label={`Remove the talk with ${note.role}`} className="text-zinc-400 transition hover:text-red-700 disabled:opacity-40"><Trash2 size={13} /></button></span></div>
          <p className="mt-1.5 text-xs leading-5 text-zinc-700">“{note.said}”</p>
          <p className="mt-1.5 text-[11px] leading-4 text-zinc-500">Real talk, added {note.added_on}. {issue ? <>Closest risk on your board: <button type="button" onClick={() => onOpenIssue(issue.id)} className="font-bold text-zinc-800 underline decoration-zinc-300 underline-offset-2 hover:text-black">{cardTitle(issue)}</button></> : 'It does not match a risk on your board.'}</p>
        </article>;
      })}
    </div>
  </div>;
}
