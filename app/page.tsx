'use client';

import { useEffect, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import { Activity, ArrowRight, Circle, GitBranchPlus, Loader2, Network, Send, Sparkles, Target, Trash2, Wrench, X } from 'lucide-react';
import { nukeSession, saveSessionGraph, type GraphData } from '@/lib/storage';
import AnimatedGridPattern from '@/components/AnimatedGridPattern';
import LandingPage from '@/components/LandingPage';
import MappingLoader from '@/components/MappingLoader';
import SimulationForm, { type SimulationFields } from '@/components/SimulationForm';

const GraphCanvas = dynamic(() => import('@/components/GraphCanvas'), { ssr: false });

type AppView = 'landing' | 'questionnaire' | 'loading' | 'graph';
type ChatMessage = { id: string; role: 'user' | 'assistant'; text: string };
type LiveFounderNote = {
  id: string;
  at: string;
  channel: 'signal' | 'persona' | 'chat' | 'board';
  text: string;
};
type InjectionOption = {
  id: 'risk' | 'validation' | 'context';
  label: string;
  relationship: string;
  color: string;
  type: string;
  nodeType: GraphData['nodes'][number]['node_type'];
};

const EMPTY_FIELDS: SimulationFields = { concept: '', targetUser: '', coreProblem: '', expectedPricePoint: '', acquisitionChannel: '' };
const INJECTION_OPTIONS: InjectionOption[] = [
  { id: 'risk', label: 'Risk / bottleneck', relationship: 'creates risk', color: '#E82034', type: 'risk', nodeType: 'drop_off' },
  { id: 'validation', label: 'Validation / advantage', relationship: 'validates advantage', color: '#62d59c', type: 'opportunity', nodeType: 'solution' },
  { id: 'context', label: 'Neutral context', relationship: 'adds context', color: '#a3a3a3', type: 'market', nodeType: 'icp' },
];

function LogoMark() {
  return <svg width="28" height="25" viewBox="0 0 40 34" fill="none" aria-hidden="true"><circle cx="20" cy="7" r="6" fill="#000000" /><circle cx="8" cy="26" r="5" fill="#000000" /><circle cx="32" cy="26" r="5" fill="#000000" /><path d="M20 13 8 21M20 13l12 8" stroke="#000000" strokeWidth="1.8" strokeLinecap="round" /></svg>;
}

function createStructuredBrief(fields: SimulationFields) {
  return JSON.stringify({ business_simulation: { concept: fields.concept.trim(), target_user: fields.targetUser.trim(), core_problem: fields.coreProblem.trim(), expected_price_point: fields.expectedPricePoint.trim(), acquisition_channel: fields.acquisitionChannel.trim() } });
}

function suggestedSteps(node: GraphData['nodes'][number]) {
  const explicit = node.suggested_solution?.split(/\r?\n/).map((line) => line.trim()).filter(Boolean) ?? [];
  if (explicit.length) return explicit;
  const metricSolution = node.metric?.split(/\bSUGGESTED SOLUTION:\s*/i)[1]?.trim();
  return metricSolution ? [metricSolution] : [];
}

function deriveNodeVerdict(reply: string) {
  const words = (reply.split(/[.!?]/)[0] ?? reply).replace(/[^a-zA-Z0-9\s-]/g, ' ').trim().split(/\s+/).filter((word) => word.length > 2);
  return (words.slice(0, 3).join(' ') || 'Conversation Insight').replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function noteTimestamp() {
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(new Date());
}

function LiveFounderNotes({ notes }: { notes: LiveFounderNote[] }) {
  const visibleNotes = notes.slice(0, 5);
  return (
    <section className="overflow-hidden rounded-xl border border-[#111827] bg-[#F9FAFB] shadow-[0_4px_20px_-2px_rgba(0,0,0,0.08)]">
      <div className="flex items-center justify-between border-b border-[#D1D5DB] px-4 py-3">
        <div className="flex items-center gap-2 font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-black"><Activity size={14} /> Live Founder Notes</div>
        <span className="flex items-center gap-1.5 font-mono text-[9px] font-semibold uppercase tracking-[0.12em] text-zinc-500"><span className="h-1.5 w-1.5 rounded-full bg-black" /> stream</span>
      </div>
      <div className="space-y-0 divide-y divide-[#E5E7EB] px-4">
        {visibleNotes.map((note) => <div key={note.id} className="py-3"><div className="flex items-center gap-2 font-mono text-[9px] font-bold uppercase tracking-[0.12em] text-zinc-500"><span>{note.at}</span><span className="text-black">{note.channel}</span></div><p className="mt-1.5 text-xs leading-5 text-zinc-700">{note.text}</p></div>)}
      </div>
    </section>
  );
}

function NodeDrawer({ node, boardSummary, notes, messages, chatInput, chatLoading, onClose, onChange, onSend, onAddToFlowchart }: {
  node: GraphData['nodes'][number];
  boardSummary: GraphData['board_summary'];
  notes: LiveFounderNote[];
  messages: ChatMessage[];
  chatInput: string;
  chatLoading: boolean;
  onClose: () => void;
  onChange: (value: string) => void;
  onSend: (event: React.FormEvent) => void;
  onAddToFlowchart: (message: ChatMessage, option: InjectionOption) => void;
}) {
  const [expandingMessageId, setExpandingMessageId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages]);

  const verdict = node.node_verdict || node.label;
  const solution = suggestedSteps(node);
  const isRoot = Number(node.level) === 1;
  const quote = node.first_person_sentiment?.trim();
  const objection = (node.detailed_analysis || node.summary || node.metric || 'No supporting analysis is available for this signal.').replace(/\s*\bSUGGESTED SOLUTION:\s*[\s\S]*$/i, '').trim();

  return <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-white text-[#111827]">
    <header className="flex items-start justify-between border-b border-[#E5E7EB] px-5 py-4"><div className="min-w-0"><div className="text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-500">{node.persona_name ? 'Persona pressure' : 'Decision signal'}</div><h2 className="mt-2 text-lg font-semibold tracking-[-0.03em] text-black">{node.persona_name || verdict}</h2><p className="mt-1 text-xs text-zinc-500">{node.persona_type || node.type}</p></div><button type="button" onClick={onClose} aria-label="Close action panel" className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-zinc-400 hover:text-black"><X size={15} /></button></header>
    <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
      {isRoot && <section className="rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] p-4"><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.15em] text-zinc-500"><Target size={14} className="text-black" /> Day-1 build</div><p className="mt-2 text-sm leading-6 text-zinc-800">{boardSummary.mvp_definition}</p><div className="mt-4 border-t border-[#E5E7EB] pt-4 text-[10px] font-bold uppercase tracking-[0.15em] text-zinc-500">Success looks like</div><p className="mt-2 text-sm leading-6 text-zinc-800">{boardSummary.north_star_metric}</p></section>}
      {quote && <section className="rounded-xl border border-[#D1D5DB] bg-[#F9FAFB] p-4"><div className="text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">What they are really saying</div><blockquote className="mt-3 border-l-2 border-black pl-3 text-sm font-medium leading-6 text-zinc-900">“{quote}”</blockquote></section>}
      <section className="rounded-xl border border-[#E5E7EB] bg-white p-4"><div className="text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">Why this matters</div><p className="mt-2 text-sm leading-6 text-zinc-700">{objection}</p></section>
      {solution.length > 0 && <section className="rounded-xl border border-black bg-white p-4"><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.16em] text-black"><Wrench size={14} /> Suggested Solution</div><ol className="mt-3 space-y-2 pl-5 text-sm leading-6 text-zinc-800">{solution.map((step, index) => <li key={`${index}-${step}`}>{step.replace(/^\d+[.)]\s*/, '')}</li>)}</ol></section>}
      <LiveFounderNotes notes={notes} />
      {messages.length === 0 && <p className="rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-4 py-3 text-xs leading-5 text-zinc-600">Ask a focused follow-up to pressure-test this signal. Useful replies can be promoted into the board.</p>}
      {messages.map((message) => <div key={message.id} className={message.role === 'user' ? 'ml-auto max-w-[88%] rounded-2xl rounded-br-sm bg-black px-4 py-3 text-sm leading-6 text-white' : 'max-w-[92%] rounded-2xl rounded-bl-sm border border-[#E5E7EB] bg-white px-4 py-3 text-sm leading-6 text-zinc-800 shadow-sm'}>{message.text}{message.role === 'assistant' && <div className="mt-3 border-t border-[#E5E7EB] pt-3">{expandingMessageId === message.id ? <div className="grid gap-2"><p className="text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Attach this insight as</p>{INJECTION_OPTIONS.map((option) => <button key={option.id} type="button" onClick={() => { onAddToFlowchart(message, option); setExpandingMessageId(null); }} className="flex items-center gap-2 rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] px-3 py-2 text-left text-xs font-semibold text-zinc-700 transition hover:border-zinc-400 hover:text-black"><Circle size={10} fill={option.color} color={option.color} /> {option.label}</button>)}</div> : <button type="button" onClick={() => setExpandingMessageId(message.id)} className="inline-flex items-center gap-1.5 text-xs font-bold text-black transition hover:text-zinc-500"><GitBranchPlus size={14} /> Add to Flowchart</button>}</div>}</div>)}
      {chatLoading && <div className="inline-flex items-center gap-2 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-3 py-2 text-xs text-zinc-600"><Loader2 size={14} className="animate-spin text-black" /> Thinking through the active signal…</div>}<div ref={messagesEndRef} />
    </div>
    <form onSubmit={onSend} className="flex gap-2 border-t border-[#E5E7EB] bg-white p-4"><input value={chatInput} onChange={(event) => onChange(event.target.value)} placeholder="Ask about this signal…" className="h-11 min-w-0 flex-1 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-3 text-sm text-black outline-none placeholder:text-zinc-400 focus:border-black" /><button type="submit" disabled={chatLoading || !chatInput.trim()} className="grid h-11 w-11 place-items-center rounded-xl bg-black text-white transition hover:bg-[#111827] disabled:cursor-not-allowed disabled:bg-zinc-300"><Send size={16} /></button></form>
  </div>;
}

export default function Home() {
  const [view, setView] = useState<AppView>('landing');
  const [fields, setFields] = useState<SimulationFields>(EMPTY_FIELDS);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [graphData, setGraphData] = useState<GraphData | null>(null);
  const [selectedNode, setSelectedNode] = useState<GraphData['nodes'][number] | null>(null);
  const [analysisContext, setAnalysisContext] = useState('');
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [founderNotes, setFounderNotes] = useState<LiveFounderNote[]>([]);

  const appendFounderNote = (channel: LiveFounderNote['channel'], text: string) => {
    const nextNote: LiveFounderNote = { id: `${channel}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, at: noteTimestamp(), channel, text };
    setFounderNotes((current) => [nextNote, ...current].slice(0, 20));
  };

  const openForm = () => { setRequestError(null); setSelectedNode(null); setView('questionnaire'); };
  const generateGraph = async (input: SimulationFields) => {
    const structuredBrief = createStructuredBrief(input); setRequestError(null); setView('loading');
    try {
      const response = await fetch('http://localhost:8000/api/generate-graph', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: structuredBrief }) });
      if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(typeof body?.detail === 'string' ? body.detail : `The local API returned ${response.status}.`); }
      const generated: GraphData = await response.json(); const graphWithPrompt = { ...generated, prompt: structuredBrief };
      await saveSessionGraph(graphWithPrompt); setGraphData(graphWithPrompt); setAnalysisContext(structuredBrief); setChatMessages([]); setFounderNotes([{ id: `board-${Date.now()}`, at: noteTimestamp(), channel: 'board', text: `Map compiled with ${graphWithPrompt.nodes.length} signals and ${graphWithPrompt.edges.length} linked decisions.` }]); setView('graph');
    } catch (error) { setRequestError(error instanceof Error ? error.message : 'Prudex could not generate a map. Confirm the local API is running and retry.'); setView('questionnaire'); }
  };
  const selectNode = (node: GraphData['nodes'][number]) => {
    setSelectedNode(node); setChatMessages([]); setChatInput('');
    appendFounderNote('signal', `${node.node_verdict || node.label}: ${node.metric || node.summary}`);
    if (node.first_person_sentiment) appendFounderNote('persona', node.first_person_sentiment);
  };
  const sendMessage = async (event: React.FormEvent) => {
    event.preventDefault(); if (!selectedNode || !chatInput.trim() || chatLoading) return;
    const userMessage: ChatMessage = { id: `user-${Date.now()}`, role: 'user', text: chatInput.trim() }; const activeNode = selectedNode;
    setChatMessages((current) => [...current, userMessage]); setChatInput(''); setChatLoading(true);
    try {
      const response = await fetch('http://localhost:8000/api/chat-node', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ node: activeNode, user_message: userMessage.text, idea: analysisContext, history: chatMessages.map(({ role, text }) => ({ role, text })) }) });
      if (!response.ok) throw new Error('Unable to continue the analysis.'); const data = await response.json();
      const reply = data.reply || 'No answer was returned for this signal.';
      setChatMessages((current) => [...current, { id: `assistant-${Date.now()}`, role: 'assistant', text: reply }]);
      appendFounderNote('chat', reply);
    } catch (error) { console.error(error); setChatMessages((current) => [...current, { id: `assistant-error-${Date.now()}`, role: 'assistant', text: 'The local model could not continue this thread. Please retry this question.' }]); } finally { setChatLoading(false); }
  };
  const addChatInsight = (message: ChatMessage, option: InjectionOption) => {
    if (!graphData || !selectedNode) return; const parent = selectedNode; const insightId = `chat_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`; const verdict = deriveNodeVerdict(message.text);
    const newNode: GraphData['nodes'][number] = { id: insightId, label: verdict, node_verdict: verdict, type: option.type, node_type: option.nodeType, summary: 'A founder-added insight from the active persona conversation.', metric: `[B] Added from the ${parent.node_verdict || parent.label} discussion.`, detailed_analysis: message.text, persona_name: parent.persona_name, persona_type: parent.persona_type, persona_icon: parent.persona_icon, first_person_sentiment: parent.first_person_sentiment, suggested_solution: '', level: Math.min(4, Math.max(2, Number(parent.level ?? 3) + 1)) };
    setGraphData((current) => { if (!current) return current; const next: GraphData = { ...current, nodes: [...current.nodes, newNode], edges: [...current.edges, { source: parent.id, target: newNode.id, relationship: option.relationship, injected: true, color: option.color }] }; void saveSessionGraph(next); return next; }); appendFounderNote('board', `${verdict} was attached to ${parent.node_verdict || parent.label} as ${option.label.toLowerCase()}.`); setSelectedNode(newNode);
  };
  const endSession = async () => { if (window.confirm('End this session and remove locally stored map data?')) await nukeSession(); };

  return <main className="relative min-h-screen overflow-hidden bg-white font-sans text-[#111827]">
    <AnimatedGridPattern />
    {(view === 'landing' || view === 'questionnaire') && <nav className="relative z-20 flex h-[76px] items-center justify-between border-b border-[#E5E7EB] bg-white/80 px-5 backdrop-blur-xl sm:px-10"><button type="button" onClick={() => setView('landing')} className="flex items-center gap-2.5 text-left"><LogoMark /><span className="text-lg font-semibold tracking-[-0.04em] text-black">Prudex</span></button><button type="button" onClick={openForm} className="inline-flex items-center gap-2 rounded-xl bg-black px-3.5 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-[#111827]">Start mapping <ArrowRight size={14} /></button></nav>}
    {view === 'landing' && <LandingPage onStart={openForm} />}
    {view === 'questionnaire' && <SimulationForm fields={fields} error={requestError} onBack={() => setView('landing')} onChange={setFields} onSubmit={generateGraph} />}
    {view === 'loading' && <MappingLoader />}
    {view === 'graph' && graphData && <section className="fixed inset-0 z-30 flex overflow-hidden bg-white"><div className="relative min-w-0 flex-1 overflow-hidden"><GraphCanvas data={graphData} selectedNodeId={selectedNode?.id} onNodeClick={selectNode} /></div><aside className="z-40 flex h-full w-[390px] shrink-0 flex-col border-l border-[#E5E7EB] bg-white shadow-[-18px_0_54px_rgba(17,24,39,0.12)]"><header className="flex items-center justify-between border-b border-[#E5E7EB] px-5 py-3.5"><div><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-700"><Sparkles size={13} className="text-black" /> Founder board</div><p className="mt-1 text-xs text-zinc-500">{graphData.nodes.length} signals · drag, pan, zoom</p></div><div className="flex gap-2"><button type="button" onClick={openForm} className="rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-2 text-xs font-bold text-zinc-700 transition hover:border-zinc-400 hover:text-black">New</button><button type="button" onClick={endSession} aria-label="End session" className="grid h-8 w-8 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-red-400 hover:text-red-700"><Trash2 size={14} /></button></div></header>{selectedNode ? <NodeDrawer node={selectedNode} boardSummary={graphData.board_summary} notes={founderNotes} messages={chatMessages} chatInput={chatInput} chatLoading={chatLoading} onClose={() => setSelectedNode(null)} onChange={setChatInput} onSend={sendMessage} onAddToFlowchart={addChatInsight} /> : <div className="grid flex-1 place-items-center px-8 text-center"><div><Network size={28} className="mx-auto text-zinc-400" /><h2 className="mt-4 text-base font-semibold text-black">Open a signal</h2><p className="mt-2 text-sm leading-6 text-zinc-500">Read the buyer friction, inspect the Suggested Solution, then turn a useful chat response into a connected card.</p></div></div>}</aside></section>}
  </main>;
}
