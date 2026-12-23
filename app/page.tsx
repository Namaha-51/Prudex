'use client';

import { useEffect, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import { ArrowRight, Circle, GitBranchPlus, Loader2, MessageCircleMore, Network, Radar, Send, Trash2, Wrench, X } from 'lucide-react';
import { ApiError, apiFetch } from '@/lib/api';
import { getSessionGraph, newBoardId, normaliseGraph, nukeSession, savedBrief, saveSessionGraph } from '@/lib/storage';
import { cardKind, cardStatus, cardTitle, CHAT_SOURCE } from '@/lib/labels';
import type { GraphData, InterviewNote } from '@/lib/types';
import AnimatedGridPattern from '@/components/AnimatedGridPattern';
import LandingPage from '@/components/LandingPage';
import MappingLoader, { LOADER_FINISH_MS, recordBuildTime } from '@/components/MappingLoader';
import SimulationForm, { type Clarification, type SimulationFields } from '@/components/SimulationForm';
import InterviewNotes, { type ConfidenceUpdate } from '@/components/InterviewNotes';
import InvestorDeckModal from '@/components/InvestorDeckModal';
import TopNav from '@/components/TopNav';
import MarketOracleChat from '@/components/MarketOracleChat';
import LeftPanel from '@/components/LeftPanel';
import RightPanel from '@/components/RightPanel';

const GraphCanvas = dynamic(() => import('@/components/GraphCanvas'), { ssr: false });

type AppView = 'landing' | 'questionnaire' | 'loading' | 'graph';
type ChatMessage = { id: string; role: 'user' | 'assistant'; text: string };
type MarketPersona = GraphData['market_sentiment']['personas'][number];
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
  { id: 'risk', label: 'Something that could go wrong', relationship: 'new risk', color: '#E82034', type: 'risk', nodeType: 'drop_off' },
  { id: 'validation', label: 'Something that helps', relationship: 'what helps', color: '#62d59c', type: 'opportunity', nodeType: 'solution' },
  { id: 'context', label: 'Just a note', relationship: 'extra note', color: '#a3a3a3', type: 'market', nodeType: 'icp' },
];

function LogoMark() {
  return <svg width="28" height="25" viewBox="0 0 40 34" fill="none" aria-hidden="true"><circle cx="20" cy="7" r="6" fill="#000000" /><circle cx="8" cy="26" r="5" fill="#000000" /><circle cx="32" cy="26" r="5" fill="#000000" /><path d="M20 13 8 21M20 13l12 8" stroke="#000000" strokeWidth="1.8" strokeLinecap="round" /></svg>;
}

function createStructuredBrief(fields: SimulationFields) {
  return JSON.stringify({ business_simulation: { concept: fields.concept.trim(), target_user: fields.targetUser.trim(), core_problem: fields.coreProblem.trim(), expected_price_point: fields.expectedPricePoint.trim(), acquisition_channel: fields.acquisitionChannel.trim() } });
}

function personaContext(persona: MarketPersona): Record<string, string> {
  const keys = ['personality_type', 'personality_trait', 'segment', 'situation', 'current_workaround', 'current_spend', 'top_issue', 'would_win_me', 'deal_breaker', 'city'] as const;
  return Object.fromEntries(keys.map((key) => [key, persona[key] ?? '']).filter(([, value]) => value));
}

function suggestedSteps(node: GraphData['nodes'][number]) {
  return node.suggested_solution
    .split(/\r?\n/)
    .map((line) => line.replace(/^\s*(?:[-*]|\d+[.)])\s*/, '').trim())
    .filter(Boolean);
}

function deriveNodeVerdict(reply: string) {
  const words = (reply.split(/[.!?]/)[0] ?? reply).replace(/[^a-zA-Z0-9\s-]/g, ' ').trim().split(/\s+/).filter((word) => word.length > 2);
  return (words.slice(0, 3).join(' ') || 'Note From Chat').replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function NodeDrawer({ node, messages, chatInput, chatLoading, personaChatActive, onClose, onChange, onSend, onAddToFlowchart }: {
  node: GraphData['nodes'][number];
  messages: ChatMessage[];
  chatInput: string;
  chatLoading: boolean;
  personaChatActive: boolean;
  onClose: () => void;
  onChange: (value: string) => void;
  onSend: (event: React.FormEvent) => void;
  onAddToFlowchart: (message: ChatMessage, option: InjectionOption) => void;
}) {
  const [expandingMessageId, setExpandingMessageId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  useEffect(() => { if (personaChatActive) messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, personaChatActive]);

  const verdict = cardTitle(node);
  const status = cardStatus(node);
  const solution = suggestedSteps(node);
  const objection = node.problem_statement.trim();
  const noteLabel = personaChatActive ? 'What they said' : status === 'RED' ? 'What happens' : status === 'GREEN' ? 'Why it helps' : 'Why this matters';
  const cost = status === 'RED' && node.detailed_analysis?.trim() !== objection ? node.detailed_analysis?.trim() : '';
  // Boards made before this version keep other text in metric; the number to watch is always a question.
  const numberToWatch = !personaChatActive && node.metric?.trim().endsWith('?') ? node.metric.trim() : '';

  return <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-white text-[#111827]">
    <header className="flex items-start justify-between border-b border-[#E5E7EB] px-5 py-4"><div className="min-w-0"><div className="text-[10px] font-bold uppercase tracking-[0.18em] text-zinc-500">{personaChatActive ? 'Chat with a simulated buyer' : cardKind(node)}</div><h2 className="mt-2 text-lg font-semibold tracking-[-0.03em] text-black">{personaChatActive && node.persona_name ? node.persona_name : verdict}</h2><p className="mt-1 text-xs text-zinc-500">{personaChatActive ? node.persona_type : node.consensus_label}</p></div><button type="button" onClick={onClose} aria-label="Close action panel" className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-zinc-400 hover:text-black"><X size={15} /></button></header>
    <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
      {objection && <section className="rounded-xl border border-[#E5E7EB] bg-white p-4"><div className="text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">{noteLabel}</div><p className="mt-2 text-sm leading-6 text-zinc-700">{objection}</p>{cost && <><div className="mt-4 text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">What it costs you</div><p className="mt-2 text-sm leading-6 text-zinc-700">{cost}</p></>}</section>}
      <section className="rounded-xl border border-black bg-white p-4"><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.16em] text-black"><Wrench size={14} /> What to do</div><ul className="mt-3 space-y-2 text-sm leading-6 text-zinc-800">{solution.map((step, index) => <li key={`${index}-${step}`} className="flex gap-2"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-black" /><span>{step}</span></li>)}</ul></section>
      {numberToWatch && <section className="rounded-xl border border-[#E5E7EB] bg-white p-4"><div className="text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">Number to watch</div><p className="mt-2 text-sm leading-6 text-zinc-700">{numberToWatch}</p></section>}
      {personaChatActive ? <><div className="border-t border-[#E5E7EB] pt-4 text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500">Ask this buyer</div>{messages.length === 0 && <p className="rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-4 py-3 text-xs leading-5 text-zinc-600">This is a simulated buyer, not a real person. You can add useful replies to the board.</p>}{messages.map((message) => <div key={message.id} className={message.role === 'user' ? 'ml-auto max-w-[88%] rounded-2xl rounded-br-sm bg-black px-4 py-3 text-sm leading-6 text-white' : 'max-w-[92%] rounded-2xl rounded-bl-sm border border-[#E5E7EB] bg-white px-4 py-3 text-sm leading-6 text-zinc-800 shadow-sm'}>{message.text}{message.role === 'assistant' && <div className="mt-3 border-t border-[#E5E7EB] pt-3">{expandingMessageId === message.id ? <div className="grid gap-2"><p className="text-[10px] font-bold uppercase tracking-[0.14em] text-zinc-500">Add this reply as</p>{INJECTION_OPTIONS.map((option) => <button key={option.id} type="button" onClick={() => { onAddToFlowchart(message, option); setExpandingMessageId(null); }} className="flex items-center gap-2 rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] px-3 py-2 text-left text-xs font-semibold text-zinc-700 transition hover:border-zinc-400 hover:text-black"><Circle size={10} fill={option.color} color={option.color} /> {option.label}</button>)}</div> : <button type="button" onClick={() => setExpandingMessageId(message.id)} className="inline-flex items-center gap-1.5 text-xs font-bold text-black transition hover:text-zinc-500"><GitBranchPlus size={14} /> Add to board</button>}</div>}</div>)}{chatLoading && <div className="inline-flex items-center gap-2 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-3 py-2 text-xs text-zinc-600"><Loader2 size={14} className="animate-spin text-black" /> Thinking…</div>}<div ref={messagesEndRef} /></> : <p className="rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-4 py-3 text-xs leading-5 text-zinc-600">Click the face next to a red card to chat with that simulated buyer. Use Market Oracle for questions about the whole board.</p>}
    </div>
    {personaChatActive && <form onSubmit={onSend} className="flex gap-2 border-t border-[#E5E7EB] bg-white p-4"><input value={chatInput} onChange={(event) => onChange(event.target.value)} placeholder="Ask this buyer…" className="h-11 min-w-0 flex-1 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-3 text-sm text-black outline-none placeholder:text-zinc-400 focus:border-black" /><button type="submit" disabled={chatLoading || !chatInput.trim()} className="grid h-11 w-11 place-items-center rounded-xl bg-black text-white transition hover:bg-[#111827] disabled:cursor-not-allowed disabled:bg-zinc-300"><Send size={16} /></button></form>}
  </div>;
}

export default function Home() {
  const [view, setView] = useState<AppView>('landing');
  const [fields, setFields] = useState<SimulationFields>(EMPTY_FIELDS);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [clarification, setClarification] = useState<Clarification | null>(null);
  const [graphData, setGraphData] = useState<GraphData | null>(null);
  const [selectedNode, setSelectedNode] = useState<GraphData['nodes'][number] | null>(null);
  const [analysisContext, setAnalysisContext] = useState('');
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [boardReady, setBoardReady] = useState(false);
  const [competitorFocus, setCompetitorFocus] = useState(0);
  const [investorDeckOpen, setInvestorDeckOpen] = useState(false);
  const [personaChatActive, setPersonaChatActive] = useState(false);
  const [showMarketChat, setShowMarketChat] = useState(false);
  const [leftPanelOpen, setLeftPanelOpen] = useState(true);
  const [rightPanelOpen, setRightPanelOpen] = useState(true);

  const openForm = () => { setRequestError(null); setClarification(null); setSelectedNode(null); setPersonaChatActive(false); setShowMarketChat(false); setView('questionnaire'); };
  const generateGraph = async (input: SimulationFields, domainChoice?: string) => {
    const structuredBrief = createStructuredBrief(input); setFields(input); setRequestError(null); setClarification(null); setBoardReady(false); setView('loading');
    const startedAt = performance.now();
    try {
      const body = await apiFetch<GraphData | Clarification>('generate-graph', { body: { prompt: structuredBrief, ...(domainChoice ? { domain_choice: domainChoice } : {}) } });
      // Low confidence in the domain: the backend asks a fixed question instead of guessing.
      if ('needs_input' in body && body.needs_input) { setClarification(body as Clarification); setView('questionnaire'); return; }
      const graphWithPrompt: GraphData = { ...normaliseGraph(body as GraphData), prompt: structuredBrief, board_id: newBoardId() };
      recordBuildTime(performance.now() - startedAt);
      await saveSessionGraph(graphWithPrompt);
      // Let the meter fill to 100% before the board replaces it.
      setBoardReady(true); await new Promise((resolve) => window.setTimeout(resolve, LOADER_FINISH_MS));
      setGraphData(graphWithPrompt); setAnalysisContext(structuredBrief); setChatMessages([]); setView('graph');
    } catch (error) { setRequestError(error instanceof ApiError || error instanceof Error ? error.message : 'Prudex could not generate a map. Confirm the API is running and retry.'); setView('questionnaire'); }
  };
  const selectNode = (node: GraphData['nodes'][number], interaction: 'node' | 'persona') => {
    const canOpenPersonaChat = interaction === 'persona' && Boolean(node.persona_name && node.first_person_sentiment);
    setSelectedNode(node); setPersonaChatActive(canOpenPersonaChat); setShowMarketChat(false); setChatMessages([]); setChatInput(''); setRightPanelOpen(true);
  };
  const openMarketPersona = (persona: MarketPersona) => {
    if (!graphData) return;
    const matchedNode = graphData.nodes.find((node) => node.persona_name === persona.name || node.persona_profiles.includes(persona.name));
    const personaIsSceptical = persona.sentiment === 'CYNICAL' || persona.sentiment === 'SKEPTICAL' || persona.sentiment === 'NEGATIVE';
    const personaNode: GraphData['nodes'][number] = matchedNode
      ? {
        ...matchedNode,
        persona_name: persona.name,
        persona_type: persona.designation,
        problem_statement: persona.verdict,
        summary: persona.verdict,
        metric: persona.market_importance,
        detailed_analysis: persona.verdict,
        first_person_sentiment: persona.verdict,
        source_tag: persona.source,
        persona_context: personaContext(persona),
      }
      : {
        id: `market_persona_${persona.id}`,
        node_title: 'What this buyer thinks', label: 'What this buyer thinks', node_verdict: 'What this buyer thinks',
        type: 'customer_insight', node_type: 'icp', sentiment_type: personaIsSceptical ? 'red' : 'green', node_status: 'GREY',
        problem_statement: persona.verdict, summary: persona.verdict, metric: persona.market_importance, detailed_analysis: persona.verdict,
        persona_name: persona.name, persona_type: persona.designation, persona_profiles: [persona.name], first_person_sentiment: persona.verdict, persona_context: personaContext(persona),
        suggested_solution: '1. Ask what they use today and what they pay for it.\n2. Ask what would make them try your product once.\n3. Ask the same two questions to a real buyer like this one.', source_tag: persona.source, level: 3,
      };
    setSelectedNode(personaNode); setPersonaChatActive(true); setShowMarketChat(false); setChatMessages([]); setChatInput(''); setRightPanelOpen(true);
  };
  const sendMessage = async (event: React.FormEvent) => {
    event.preventDefault(); if (!selectedNode || !personaChatActive || !chatInput.trim() || chatLoading) return;
    const userMessage: ChatMessage = { id: `user-${Date.now()}`, role: 'user', text: chatInput.trim() }; const activeNode = selectedNode;
    setChatMessages((current) => [...current, userMessage]); setChatInput(''); setChatLoading(true);
    try {
      const data = await apiFetch<{ reply?: string }>('chat-node', { body: { node: activeNode, user_message: userMessage.text, idea: analysisContext, history: chatMessages.map(({ role, text }) => ({ role, text })) } });
      const reply = data.reply || 'No answer came back. Please ask again.';
      setChatMessages((current) => [...current, { id: `assistant-${Date.now()}`, role: 'assistant', text: reply }]);
    } catch (error) { console.error(error); setChatMessages((current) => [...current, { id: `assistant-error-${Date.now()}`, role: 'assistant', text: 'The AI could not answer. Please ask again.' }]); } finally { setChatLoading(false); }
  };
  const addChatInsight = (message: ChatMessage, option: InjectionOption) => {
    if (!graphData || !selectedNode) return; const parent = selectedNode; const insightId = `chat_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`; const verdict = deriveNodeVerdict(message.text);
    const newNode: GraphData['nodes'][number] = { id: insightId, node_title: verdict, label: verdict, node_verdict: verdict, type: option.type, node_type: option.nodeType, sentiment_type: option.id === 'risk' ? 'red' : 'green', node_status: option.id === 'risk' ? 'RED' : option.id === 'validation' ? 'GREEN' : 'GREY', problem_statement: message.text, summary: message.text, metric: `Added from the chat about ${cardTitle(parent)}.`, detailed_analysis: message.text, persona_name: parent.persona_name, persona_type: parent.persona_type, persona_profiles: parent.persona_profiles, persona_icon: parent.persona_icon, first_person_sentiment: parent.first_person_sentiment, suggested_solution: message.text, source_tag: CHAT_SOURCE, level: Math.min(4, Math.max(2, Number(parent.level ?? 3) + 1)) };
    setGraphData((current) => { if (!current) return current; const next: GraphData = { ...current, nodes: [...current.nodes, newNode], edges: [...current.edges, { source: parent.id, target: newNode.id, relationship: option.relationship, injected: true, color: option.color }] }; void saveSessionGraph(next); return next; }); setSelectedNode(newNode);
  };
  const saveInterviews = (interviews: InterviewNote[], confidence: ConfidenceUpdate) => {
    setGraphData((current) => { if (!current) return current; const next: GraphData = { ...current, interviews, competitor_foresight: { ...current.competitor_foresight, ...confidence } }; void saveSessionGraph(next); return next; });
  };
  const openIssue = (nodeId: string) => { const node = graphData?.nodes.find((item) => item.id === nodeId); if (node) selectNode(node, 'node'); };
  const endSession = async () => { if (window.confirm('End this session and delete this map from this browser and the server?')) await nukeSession(graphData?.board_id); };
  const resumeBoard = async () => {
    const saved = await getSessionGraph();
    if (!saved) { setRequestError('No saved board was found.'); openForm(); return; }
    setGraphData(saved); setAnalysisContext(saved.prompt ?? ''); setSelectedNode(null); setChatMessages([]); setView('graph');
  };

  return <main className="relative min-h-screen overflow-hidden bg-white font-sans text-[#111827]">
    <AnimatedGridPattern />
    {(view === 'landing' || view === 'questionnaire') && <nav className="relative z-20 flex h-[76px] items-center justify-between border-b border-[#E5E7EB] bg-white/80 px-5 backdrop-blur-xl sm:px-10"><button type="button" onClick={() => setView('landing')} className="flex items-center gap-2.5 text-left"><LogoMark /><span className="text-lg font-semibold tracking-[-0.04em] text-black">Prudex</span></button><div className="flex items-center gap-2"><button type="button" onClick={resumeBoard} className="rounded-xl border border-[#E5E7EB] bg-white px-3.5 py-2 text-xs font-bold text-zinc-700 transition hover:border-zinc-400 hover:text-black">Resume last board</button><button type="button" onClick={openForm} className="inline-flex items-center gap-2 rounded-xl bg-black px-3.5 py-2 text-xs font-bold text-white shadow-sm transition hover:bg-[#111827]">Start mapping <ArrowRight size={14} /></button></div></nav>}
    {view === 'landing' && <LandingPage onStart={openForm} />}
    {view === 'questionnaire' && <SimulationForm fields={fields} error={requestError} clarification={clarification} onChoose={(domain) => generateGraph(fields, domain)} onBack={() => setView('landing')} onChange={(next) => { setFields(next); setClarification(null); }} onSubmit={(input) => generateGraph(input)} />}
    {view === 'loading' && <MappingLoader done={boardReady} />}
    {view === 'graph' && graphData && <section className="fixed inset-0 z-30 flex overflow-hidden bg-white">
      <LeftPanel data={graphData.market_sentiment} open={leftPanelOpen} onToggle={() => setLeftPanelOpen((open) => !open)} onPersonaClick={openMarketPersona} realTalkCount={graphData.interviews?.length ?? 0} realTalks={<InterviewNotes key={graphData.board_id} graph={graphData} onSave={saveInterviews} onOpenIssue={openIssue} />} />
      <div className="relative min-w-0 flex-1 overflow-hidden"><GraphCanvas data={graphData} selectedNodeId={selectedNode?.id} competitorFocus={competitorFocus} onNodeClick={selectNode} />{graphData.warnings && graphData.warnings.length > 0 && <div role="alert" className="absolute left-1/2 top-20 z-40 w-[min(720px,calc(100%-2rem))] -translate-x-1/2 space-y-1 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-xs leading-5 text-amber-900 shadow-sm">{graphData.warnings.map((warning) => <p key={warning}>{warning}</p>)}</div>}<TopNav signalCount={graphData.nodes.length} onExport={() => setInvestorDeckOpen(true)} /></div>
      <RightPanel open={rightPanelOpen} signalCount={graphData.nodes.length} onToggle={() => setRightPanelOpen((open) => !open)} actions={<><button type="button" onClick={openForm} className="rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-2 text-xs font-bold text-zinc-700 transition hover:border-zinc-400 hover:text-black">New</button><button type="button" onClick={endSession} aria-label="End session" className="grid h-8 w-8 place-items-center rounded-lg border border-[#E5E7EB] bg-white text-zinc-500 transition hover:border-red-400 hover:text-red-700"><Trash2 size={14} /></button></>}>
        {showMarketChat ? <MarketOracleChat graph={graphData} idea={analysisContext} /> : selectedNode ? <NodeDrawer node={selectedNode} messages={chatMessages} chatInput={chatInput} chatLoading={chatLoading} personaChatActive={personaChatActive} onClose={() => { setSelectedNode(null); setPersonaChatActive(false); }} onChange={setChatInput} onSend={sendMessage} onAddToFlowchart={addChatInsight} /> : <div className="grid flex-1 place-items-center px-8 text-center"><div><Network size={28} className="mx-auto text-zinc-400" /><h2 className="mt-4 text-base font-semibold text-black">Click a card to read it</h2><p className="mt-2 text-sm leading-6 text-zinc-500">You will see why it matters and what to do about it.</p></div></div>}
      </RightPanel>
      <div className={`absolute bottom-5 z-50 flex flex-col items-end gap-2 ${rightPanelOpen ? 'right-[410px]' : 'right-5'}`}>
        <button type="button" onClick={() => setCompetitorFocus((count) => count + 1)} className="inline-flex items-center gap-2 rounded-full border border-[#111827] bg-white px-4 py-3 text-xs font-bold text-black shadow-[0_8px_28px_rgba(17,24,39,0.14)] transition hover:bg-gray-50"><Radar size={16} />Competitor analysis</button>
        <button type="button" onClick={() => { setShowMarketChat((open) => !open); setPersonaChatActive(false); setSelectedNode(null); setRightPanelOpen(true); }} className="inline-flex items-center gap-2 rounded-full border border-[#111827] bg-white px-4 py-3 text-xs font-bold text-black shadow-[0_8px_28px_rgba(17,24,39,0.14)] transition hover:bg-gray-50"><MessageCircleMore size={16} />{showMarketChat ? 'Close Market Oracle' : 'Market Oracle'}</button>
      </div>
    </section>}
    {view === 'graph' && graphData && <InvestorDeckModal open={investorDeckOpen} onClose={() => setInvestorDeckOpen(false)} brief={savedBrief(graphData)} graph={graphData} />}
  </main>;
}
