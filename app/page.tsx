'use client';

import { useState, useEffect, useRef } from 'react';
import dynamic from 'next/dynamic';
import { nukeSession, saveSessionGraph, GraphData } from '@/lib/storage';
import { Trash2, Search, Loader2, X, Send, ArrowRight, Layers, Network, Sparkles } from 'lucide-react';

const GraphCanvas = dynamic(() => import('@/components/GraphCanvas'), { ssr: false });

/* ─── Floating node card data for hero ─────────────────────────── */
const HERO_CARDS = [
  { id: 'signals', label: 'Signals', desc: ['Demand', 'Behaviour', 'Momentum'], color: '#A55B3D', top: '14%', left: '3%', float: 'float-card-1' },
  { id: 'evidence', label: 'Evidence', desc: ['Facts', 'Metrics', 'Context'], color: '#596D7D', top: '44%', left: '3%', float: 'float-card-2' },
  { id: 'audience', label: 'Audience', desc: ['People', 'Needs', 'Communities'], color: '#A55B3D', top: '72%', left: '3%', float: 'float-card-3' },
  { id: 'strategy', label: 'Strategy', desc: ['Positioning', 'Focus', 'Direction'], color: '#405E4B', top: '12%', right: '3%', float: 'float-card-4' },
  { id: 'tradeoffs', label: 'Trade-offs', desc: ['Costs', 'Risks', 'Alternatives'], color: '#BC852D', top: '42%', right: '3%', float: 'float-card-5' },
  { id: 'clarity', label: 'Clarity', desc: ['Patterns', 'Choices', 'Next steps'], color: '#596D7D', top: '70%', right: '3%', float: 'float-card-6' },
];

/* ─── Logo mark SVG ─────────────────────────────────────────────── */
function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size * 0.85} viewBox="0 0 40 34" fill="none" xmlns="http://www.w3.org/2000/svg">
      <circle cx="20" cy="7" r="6" fill="#405E4B" />
      <circle cx="8" cy="26" r="5" fill="#596D7D" stroke="#FCFAF5" strokeWidth="1.5" />
      <circle cx="32" cy="26" r="5" fill="#BC852D" stroke="#FCFAF5" strokeWidth="1.5" />
      <line x1="20" y1="13" x2="8" y2="21" stroke="#405E4B" strokeWidth="1.8" strokeLinecap="round" />
      <line x1="20" y1="13" x2="32" y2="21" stroke="#405E4B" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

/* ─── Organic background SVG ────────────────────────────────────── */
function OrganicBg() {
  return (
    <svg className="absolute inset-0 w-full h-full" preserveAspectRatio="none" viewBox="0 0 1200 700" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      {/* Flowing dashed curves */}
      <path d="M -30 150 C 160 170 225 -70 425 90 C 575 210 720 90 860 40" stroke="#93887B" strokeWidth="0.85" strokeDasharray="3 8" fill="none" opacity="0.55" />
      <path d="M 770 -40 C 900 280 1110 70 1240 220" stroke="#405E4B" strokeWidth="0.8" strokeDasharray="3 8" fill="none" opacity="0.38" />
      <path d="M -20 590 C 185 700 280 390 535 610 C 760 805 1060 395 1220 625" stroke="#A55B3D" strokeWidth="0.8" strokeDasharray="3 9" fill="none" opacity="0.34" />
      <path d="M 980 700 C 970 520 1170 470 1240 335" stroke="#BC852D" strokeWidth="0.8" strokeDasharray="3 9" fill="none" opacity="0.38" />
      {/* Scattered dots */}
      <circle cx="240" cy="160" r="2.5" fill="#C4973B" opacity="0.5" />
      <circle cx="420" cy="80"  r="2"   fill="#B85C3A" opacity="0.4" />
      <circle cx="700" cy="130" r="3"   fill="#3D5A4C" opacity="0.4" />
      <circle cx="900" cy="90"  r="2"   fill="#4A5580" opacity="0.45" />
      <circle cx="1050" cy="200" r="2.5" fill="#C4973B" opacity="0.4" />
      <circle cx="150" cy="380" r="2"   fill="#B85C3A" opacity="0.35" />
      <circle cx="500" cy="340" r="2.5" fill="#4A5580" opacity="0.4" />
      <circle cx="800" cy="380" r="2"   fill="#C4973B" opacity="0.4" />
      <circle cx="1000" cy="320" r="3"  fill="#B85C3A" opacity="0.35" />
      <circle cx="300" cy="560" r="2"   fill="#3D5A4C" opacity="0.4" />
      <circle cx="650" cy="600" r="2.5" fill="#C4973B" opacity="0.35" />
      <circle cx="950" cy="560" r="2"   fill="#4A5580" opacity="0.4" />
      {/* Cross marks */}
      <g opacity="0.25" stroke="#8A8278" strokeWidth="1.2" strokeLinecap="round">
        <line x1="48" y1="110" x2="56" y2="118"/><line x1="56" y1="110" x2="48" y2="118"/>
        <line x1="760" y1="60" x2="768" y2="68"/><line x1="768" y1="60" x2="760" y2="68"/>
        <line x1="1140" y1="440" x2="1148" y2="448"/><line x1="1148" y1="440" x2="1140" y2="448"/>
        <line x1="380" y1="640" x2="388" y2="648"/><line x1="388" y1="640" x2="380" y2="648"/>
      </g>
      {/* Decorative circles */}
      <circle cx="1130" cy="620" r="45" stroke="#D8D3C8" strokeWidth="1" fill="none" opacity="0.6" />
      <circle cx="60" cy="630" r="28" stroke="#D8D3C8" strokeWidth="1" fill="none" opacity="0.5" />
    </svg>
  );
}

/* ─── Hero floating card component ─────────────────────────────── */
function HeroNodeCard({ card, delay = 0 }: { card: typeof HERO_CARDS[0]; delay?: number }) {
  return (
    <div
      style={{
        background: '#FFFFFF',
        border: '1px solid #D8D3C8',
        borderRadius: 14,
        padding: '12px 14px',
        display: 'flex',
        alignItems: 'flex-start',
        gap: 10,
        boxShadow: '0 2px 16px rgba(0,0,0,0.07)',
        marginBottom: 16,
        animation: `float ${3.5 + delay * 0.5}s ${delay * 0.4}s ease-in-out infinite`,
      }}
    >
      <div style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: card.color, flexShrink: 0, marginTop: 3 }} />
      <div>
        <div style={{ fontFamily: 'Inter, sans-serif', fontWeight: 600, fontSize: 13, color: '#2C2C2C', lineHeight: 1.2 }}>{card.label}</div>
        <div style={{ fontFamily: 'Inter, sans-serif', fontWeight: 400, fontSize: 11, color: '#8A8278', lineHeight: 1.5, marginTop: 3 }}>
          {(card.desc as string[]).map((line, i) => (
            <div key={i}>{line}</div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ─── Node drawer chat panel ────────────────────────────────────── */
function NodeDrawer({
  node,
  messages,
  chatInput,
  chatLoading,
  onClose,
  onChange,
  onSend,
}: {
  node: any;
  messages: Array<{ role: string; text: string }>;
  chatInput: string;
  chatLoading: boolean;
  onClose: () => void;
  onChange: (v: string) => void;
  onSend: (e: React.FormEvent) => void;
}) {
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const typeColors: Record<string, string> = {
    concept: '#3D5A4C', competitor: '#4A5580', risk: '#B85C3A',
    opportunity: '#3D5A4C', market: '#C4973B',
  };
  const dotColor = typeColors[node.type?.toLowerCase()] || '#8A8278';
  const detailedAnalysis = node.detailed_analysis || [node.summary, node.metric].filter(Boolean).join(' ');

  return (
    <div
      className="anim-slide-right absolute inset-y-4 right-4 z-50 flex w-[360px] flex-col overflow-hidden rounded-2xl border border-[#d8d3c8] bg-white font-sans shadow-xl"
    >
      {/* Header */}
      <div style={{ padding: '16px 18px 14px', borderBottom: '1px solid #EDE9E2' }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ width: 12, height: 12, borderRadius: '50%', background: dotColor, flexShrink: 0, marginTop: 2 }} />
            <div>
              <div style={{ fontFamily: 'Inter', fontWeight: 700, fontSize: 15, color: '#2C2C2C' }}>{node.label}</div>
              <div style={{ fontFamily: 'DM Mono, monospace', fontSize: 10, color: dotColor, textTransform: 'uppercase', letterSpacing: '0.08em', marginTop: 2 }}>{node.type}</div>
            </div>
          </div>
          <button
            onClick={onClose}
            style={{ background: '#F5F2EE', border: 'none', borderRadius: 8, width: 28, height: 28, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#8A8278', transition: 'background 0.15s' }}
            onMouseOver={(e) => (e.currentTarget.style.background = '#EDE9E2')}
            onMouseOut={(e) => (e.currentTarget.style.background = '#F5F2EE')}
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Chat messages */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '14px 18px', display: 'flex', flexDirection: 'column', gap: 10 }}>
        {detailedAnalysis && (
          <article style={{ border: '1px solid #EDE9E2', borderRadius: 12, background: '#F9F7F4', padding: '12px 13px' }}>
            <div style={{ color: dotColor, fontFamily: 'DM Mono, monospace', fontSize: 9, fontWeight: 700, letterSpacing: '0.11em', textTransform: 'uppercase' }}>
              Detailed analysis
            </div>
            <p style={{ margin: '7px 0 0', color: '#4A4A4A', fontFamily: 'Inter, sans-serif', fontSize: 12, lineHeight: 1.65, whiteSpace: 'pre-wrap' }}>
              {detailedAnalysis}
            </p>
          </article>
        )}
        {messages.length === 0 && (
          <div style={{ padding: '13px 14px', background: '#F5F2EE', border: '1px solid #EDE9E2', borderRadius: 12, color: '#766F66', fontFamily: 'Inter', fontSize: 12, lineHeight: 1.6 }}>
            <strong style={{ display: 'block', color: '#2C2C2C', marginBottom: 4 }}>What this means for your idea</strong>
            The analysis above is tied to your original query. Ask a follow-up and the AI will respond specifically about <strong>{node.label}</strong>.
          </div>
        )}
        {messages.map((msg, idx) => (
          <div
            key={idx}
            style={{
              padding: '10px 14px',
              borderRadius: 12,
              fontSize: 12,
              lineHeight: 1.65,
              fontFamily: 'Inter',
              ...(msg.role === 'user' ? {
                background: '#3D5A4C',
                color: '#FFFFFF',
                alignSelf: 'flex-end',
                maxWidth: '85%',
                borderBottomRightRadius: 4,
              } : {
                background: '#F5F2EE',
                color: '#4A4A4A',
                border: '1px solid #EDE9E2',
                alignSelf: 'flex-start',
                maxWidth: '90%',
                borderBottomLeftRadius: 4,
              }),
            }}
          >
            {msg.text}
          </div>
        ))}
        {chatLoading && (
          <div style={{ display: 'flex', gap: 5, alignItems: 'center', padding: '8px 14px', background: '#F5F2EE', borderRadius: 12, width: 'fit-content', border: '1px solid #EDE9E2' }}>
            {[0, 1, 2].map((i) => (
              <div key={i} style={{ width: 5, height: 5, borderRadius: '50%', background: '#3D5A4C', opacity: 0.7, animation: `pulse-ring 1.2s ${i * 0.2}s ease-in-out infinite` }} />
            ))}
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <form
        onSubmit={onSend}
        style={{ padding: '12px 16px', borderTop: '1px solid #EDE9E2', display: 'flex', gap: 8, alignItems: 'center' }}
      >
        <input
          type="text"
          value={chatInput}
          onChange={(e) => onChange(e.target.value)}
          placeholder="Ask about this node…"
          style={{
            flex: 1, background: '#F5F2EE', border: '1px solid #D8D3C8',
            borderRadius: 10, padding: '9px 14px', fontSize: 12,
            fontFamily: 'Inter', color: '#2C2C2C', outline: 'none',
            transition: 'border-color 0.15s',
          }}
          onFocus={(e) => (e.target.style.borderColor = '#3D5A4C')}
          onBlur={(e) => (e.target.style.borderColor = '#D8D3C8')}
        />
        <button
          type="submit"
          disabled={chatLoading}
          style={{
            background: '#3D5A4C', border: 'none', borderRadius: 10,
            width: 36, height: 36, cursor: chatLoading ? 'default' : 'pointer',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: '#FFFFFF', opacity: chatLoading ? 0.6 : 1,
            transition: 'background 0.15s, opacity 0.15s',
            flexShrink: 0,
          }}
          onMouseOver={(e) => { if (!chatLoading) (e.currentTarget as HTMLElement).style.background = '#2D4439'; }}
          onMouseOut={(e) => { (e.currentTarget as HTMLElement).style.background = '#3D5A4C'; }}
        >
          <Send size={14} />
        </button>
      </form>
    </div>
  );
}

type SimulationFields = {
  concept: string;
  targetUser: string;
  coreProblem: string;
  expectedPricePoint: string;
  acquisitionChannel: string;
};

const EMPTY_GRAPH: GraphData = { nodes: [], edges: [] };
const EMPTY_SIMULATION_FIELDS: SimulationFields = {
  concept: '',
  targetUser: '',
  coreProblem: '',
  expectedPricePoint: '',
  acquisitionChannel: '',
};

function createStructuredBrief(fields: SimulationFields) {
  return JSON.stringify(
    {
      business_simulation: {
        concept: fields.concept.trim(),
        target_user: fields.targetUser.trim(),
        core_problem: fields.coreProblem.trim(),
        expected_price_point: fields.expectedPricePoint.trim(),
        acquisition_channel: fields.acquisitionChannel.trim(),
      },
    },
    null,
    2,
  );
}

function StructuredQuestionnaire({
  onSubmit,
  initialFields,
  onFieldsChange,
  requestError,
}: {
  onSubmit: (fields: SimulationFields) => void;
  initialFields: SimulationFields;
  onFieldsChange: (fields: SimulationFields) => void;
  requestError: string | null;
}) {
  const [fields, setFields] = useState<SimulationFields>(initialFields);
  const [hasAttemptedSubmit, setHasAttemptedSubmit] = useState(false);
  const hasMissingField = Object.values(fields).some((value) => !value.trim());

  const updateField = (field: keyof SimulationFields, value: string) => {
    const next = { ...fields, [field]: value };
    setFields(next);
    onFieldsChange(next);
  };

  const fieldStyle = (field: keyof SimulationFields): React.CSSProperties => ({
    width: '100%',
    boxSizing: 'border-box',
    border: `1px solid ${hasAttemptedSubmit && !fields[field].trim() ? '#D66A75' : '#D8D3C8'}`,
    borderRadius: 12,
    background: '#FFFEFD',
    outline: 'none',
    padding: '11px 13px',
    color: '#2C2C2C',
    fontFamily: 'Inter, sans-serif',
    fontSize: 14,
    lineHeight: 1.45,
    transition: 'border-color 160ms ease, box-shadow 160ms ease',
  });

  const renderField = (
    field: keyof SimulationFields,
    label: string,
    placeholder: string,
    multiline = false,
  ) => (
    <label key={field} style={{ display: 'block' }}>
      <span style={{ display: 'block', marginBottom: 7, fontFamily: 'Inter, sans-serif', fontWeight: 600, fontSize: 13, color: '#3B3936' }}>
        {label} <span style={{ color: '#B85C3A' }}>*</span>
      </span>
      {multiline ? (
        <textarea
          required
          value={fields[field]}
          onChange={(event) => updateField(field, event.target.value)}
          placeholder={placeholder}
          rows={3}
          style={{ ...fieldStyle(field), resize: 'vertical', minHeight: 94 }}
        />
      ) : (
        <input
          required
          value={fields[field]}
          onChange={(event) => updateField(field, event.target.value)}
          placeholder={placeholder}
          style={fieldStyle(field)}
        />
      )}
    </label>
  );

  return (
    <section className="relative flex min-h-[calc(100vh-64px)] flex-1 items-center justify-center overflow-hidden px-5 py-10">
      <OrganicBg />
      <form
        className="relative z-10 w-full max-w-[760px] rounded-3xl border border-[#d8d3c8] bg-white/95 p-6 shadow-[0_20px_60px_rgba(59,49,36,0.12)] backdrop-blur-sm sm:p-9"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          setHasAttemptedSubmit(true);
          if (!hasMissingField) onSubmit(fields);
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
          <span className="flex h-9 w-9 items-center justify-center rounded-full bg-[#edf5ef] text-[#405e4b]"><Sparkles size={17} /></span>
          <span style={{ fontFamily: 'DM Mono, monospace', fontSize: 10, letterSpacing: '0.16em', color: '#766F66', textTransform: 'uppercase' }}>Ground your analysis</span>
        </div>
        <h1 style={{ margin: 0, fontFamily: 'Playfair Display, serif', fontWeight: 600, fontSize: 'clamp(30px, 4vw, 42px)', lineHeight: 1.08, color: '#292724', letterSpacing: '-0.03em' }}>
          Start with a structured business brief.
        </h1>
        <p style={{ margin: '12px 0 26px', maxWidth: 600, fontFamily: 'Inter, sans-serif', fontSize: 15, lineHeight: 1.65, color: '#766F66' }}>
          Give Prudex the five essentials. We’ll turn them into a clear, data-rich decision map instead of guessing from a vague prompt.
        </p>

        {(hasAttemptedSubmit && hasMissingField) || requestError ? (
          <div role="alert" style={{ marginBottom: 20, border: '1px solid #efb8bd', borderRadius: 12, background: '#fff5f5', color: '#A64752', padding: '10px 12px', fontFamily: 'Inter, sans-serif', fontSize: 13 }}>
            {requestError || 'Please complete all fields to simulate.'}
          </div>
        ) : null}

        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          {renderField('concept', 'The Concept', 'e.g., Mobile sensory-deprivation pods')}
          {renderField('targetUser', 'Target User', 'e.g., Corporate employees in Tier-1 cities')}
          <div className="sm:col-span-2">
            {renderField('coreProblem', 'The Core Problem', 'e.g., High stress and no space for deep rest during work hours', true)}
          </div>
          {renderField('expectedPricePoint', 'Expected Price Point', 'e.g., $20 for a 30-min session')}
          {renderField('acquisitionChannel', 'Acquisition Channel', 'e.g., B2B HR partnerships and LinkedIn ads')}
        </div>

        <div className="mt-7 flex flex-col gap-4 border-t border-[#ede9e2] pt-6 sm:flex-row sm:items-center sm:justify-between">
          <p style={{ margin: 0, maxWidth: 300, fontFamily: 'Inter, sans-serif', fontSize: 12, lineHeight: 1.5, color: '#8A8278' }}>
            All five inputs shape this private simulation and its knowledge map.
          </p>
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#2c2c2c] px-5 py-3 font-semibold text-white transition-colors hover:bg-[#405e4b] focus:outline-none focus:ring-2 focus:ring-[#405e4b] focus:ring-offset-2"
            style={{ fontFamily: 'Inter, sans-serif', fontSize: 14 }}
          >
            Run Prudex Simulation <ArrowRight size={15} />
          </button>
        </div>
      </form>
    </section>
  );
}

/* ─── Main page ─────────────────────────────────────────────────── */
export default function Home() {
  const [prompt, setPrompt] = useState('');
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState<'questionnaire' | 'loading' | 'graph'>('questionnaire');
  const [requestError, setRequestError] = useState<string | null>(null);
  const [questionnaireDraft, setQuestionnaireDraft] = useState<SimulationFields>(EMPTY_SIMULATION_FIELDS);
  const [graphData, setGraphData] = useState<GraphData | null>(null);
  const [selectedNode, setSelectedNode] = useState<any | null>(null);
  const [analysisContext, setAnalysisContext] = useState('');
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<Array<{ role: string; text: string }>>([]);
  const [conversationHistory, setConversationHistory] = useState<Array<{ role: string; text: string }>>([]);
  const [chatLoading, setChatLoading] = useState(false);

  const openQuestionnaire = () => {
    setSelectedNode(null);
    setRequestError(null);
    setQuestionnaireDraft(EMPTY_SIMULATION_FIELDS);
    setView('questionnaire');
  };

  const handleGenerate = async (fields: SimulationFields) => {
    if (loading) return;
    const structuredPrompt = createStructuredBrief(fields);
    setPrompt(structuredPrompt);
    setSelectedNode(null);
    setRequestError(null);
    setView('loading');
    setLoading(true);
    try {
      const res = await fetch('http://localhost:8000/api/generate-graph', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt: structuredPrompt }),
      });
      if (!res.ok) {
        const errorBody = await res.json().catch(() => null);
        const detail = typeof errorBody?.detail === 'string' ? errorBody.detail : null;
        throw new Error(detail || `The local API returned an error (${res.status}).`);
      }
      const data: GraphData = await res.json();
      const graphWithPrompt = { ...data, prompt: structuredPrompt };
      await saveSessionGraph(graphWithPrompt);
      setGraphData(graphWithPrompt);
      setAnalysisContext(structuredPrompt);
      setChatMessages([]);
      setConversationHistory([{ role: 'user', text: structuredPrompt }]);
      setView('graph');
    } catch (err) {
      console.error(err);
      const message = err instanceof Error ? err.message : 'We could not start the simulation. Check that the local API is running and try again.';
      setRequestError(message);
      setView('questionnaire');
    } finally {
      setLoading(false);
    }
  };

  const handleNodeClick = (node: any) => {
    setSelectedNode(node);
    setChatInput('');
    setChatMessages([]);
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || !selectedNode || chatLoading) return;
    const userText = chatInput;
    setChatInput('');
    setChatMessages((prev) => [...prev, { role: 'user', text: userText }]);
    setConversationHistory((prev) => [...prev, { role: 'user', text: userText }]);
    setChatLoading(true);
    try {
      const res = await fetch('http://localhost:8000/api/chat-node', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ node: selectedNode, user_message: userText, idea: analysisContext, history: conversationHistory.length ? conversationHistory : [{ role: 'user', text: analysisContext }] }),
      });
      if (!res.ok) throw new Error('Unable to continue this analysis');
      const data = await res.json();
      const reply = data.reply || 'I could not generate a response for this point.';
      setChatMessages((prev) => [...prev, { role: 'assistant', text: reply }]);
      setConversationHistory((prev) => [...prev, { role: 'assistant', text: reply }]);
    } catch (err) {
      console.error(err);
      setChatMessages((prev) => [...prev, { role: 'assistant', text: 'I could not continue this analysis just now. Please try again.' }]);
    }
    finally { setChatLoading(false); }
  };

  const handleNuke = async () => {
    if (confirm('End session and destroy all local graph data?')) {
      await nukeSession();
      setGraphData(null);
      setSelectedNode(null);
      setView('questionnaire');
    }
  };

  return (
    <main style={{ minHeight: '100vh', background: '#F5F2EE', display: 'flex', flexDirection: 'column', fontFamily: 'Inter, sans-serif' }}>

      {/* ── Navigation ─────────────────────────────────────────── */}
      <nav className="site-nav" style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '0 48px', height: 64,
        background: 'rgba(245, 242, 238, 0.85)',
        backdropFilter: 'blur(12px)',
        borderBottom: '1px solid #EDE9E2',
        position: 'sticky', top: 0, zIndex: 100,
      }}>
        {/* Logo */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <LogoMark size={28} />
          <span style={{ fontFamily: 'Playfair Display, serif', fontWeight: 600, fontSize: 22, color: '#292724', letterSpacing: '-0.025em' }}>Prudex</span>
        </div>

        {/* Nav links */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 32 }}>
          {['Method', 'Use Cases', 'Journal', 'Docs'].map((item) => (
            <a key={item} href="#" style={{ fontFamily: 'Inter', fontSize: 14, fontWeight: 500, color: '#4A4A4A', textDecoration: 'none', transition: 'color 0.15s' }}
              onMouseOver={(e) => (e.currentTarget.style.color = '#2C2C2C')}
              onMouseOut={(e) => (e.currentTarget.style.color = '#4A4A4A')}
            >{item}</a>
          ))}
        </div>

        {/* CTA / Session actions */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          {view === 'graph' && graphData && (
            <button
              onClick={handleNuke}
              style={{
                display: 'flex', alignItems: 'center', gap: 6,
                background: 'transparent', border: '1px solid #D8D3C8',
                borderRadius: 10, padding: '7px 14px', cursor: 'pointer',
                fontFamily: 'Inter', fontSize: 13, color: '#8A8278',
                transition: 'all 0.15s',
              }}
              onMouseOver={(e) => { (e.currentTarget as HTMLElement).style.borderColor = '#B85C3A'; (e.currentTarget as HTMLElement).style.color = '#B85C3A'; }}
              onMouseOut={(e) => { (e.currentTarget as HTMLElement).style.borderColor = '#D8D3C8'; (e.currentTarget as HTMLElement).style.color = '#8A8278'; }}
            >
              <Trash2 size={13} /> End Session
            </button>
          )}
          <button
            onClick={openQuestionnaire}
            style={{
              display: 'flex', alignItems: 'center', gap: 8,
              background: '#2C2C2C', border: 'none',
              borderRadius: 10, padding: '9px 18px', cursor: 'pointer',
              fontFamily: 'Inter', fontWeight: 600, fontSize: 14, color: '#FFFFFF',
              transition: 'background 0.15s',
            }}
            onMouseOver={(e) => ((e.currentTarget as HTMLElement).style.background = '#3D5A4C')}
            onMouseOut={(e) => ((e.currentTarget as HTMLElement).style.background = '#2C2C2C')}
          >
            Start mapping <ArrowRight size={14} />
          </button>
        </div>
      </nav>

      {/* ── Content area ───────────────────────────────────────── */}
      {view === 'questionnaire' ? (
        <StructuredQuestionnaire
          onSubmit={handleGenerate}
          initialFields={questionnaireDraft}
          onFieldsChange={setQuestionnaireDraft}
          requestError={requestError}
        />
      ) : view === 'loading' ? (
        <section className="graph-view-enter flex flex-1 flex-col bg-[#f5f2ee] px-4 pb-5 sm:px-8 sm:pb-8">
          <div className="mb-4 border-b border-[#ede9e2] py-4 pb-3">
            <h1 className="m-0 font-serif text-xl font-semibold text-[#2c2c2c]">Building your Prudex map</h1>
            <p className="mt-1 font-sans text-xs text-[#8a8278]">Structuring your inputs into an explorable decision map…</p>
          </div>
          <div className="relative min-h-[75vh] flex-1 overflow-hidden rounded-2xl border border-[#d8d3c8] bg-[#fffefd] shadow-[0_4px_32px_rgba(0,0,0,0.07)]">
            <GraphCanvas data={EMPTY_GRAPH} onNodeClick={() => undefined} />
            <div className="absolute inset-0 z-10 grid place-items-center bg-[#fffefd]/80 backdrop-blur-[1px]">
              <div className="flex flex-col items-center gap-4 rounded-2xl border border-[#d8d3c8] bg-white px-8 py-7 text-center shadow-lg">
                <Loader2 size={26} className="animate-spin text-[#405e4b]" />
                <div>
                  <p className="m-0 font-serif text-lg font-semibold text-[#2c2c2c]">Mapping the essentials</p>
                  <p className="mt-1 font-sans text-[13px] text-[#766f66]">Creating decision paths and metrics.</p>
                </div>
              </div>
            </div>
          </div>
        </section>
      ) : null}

      {false ? (
        /* HERO */
        <section style={{ flex: 1, overflow: 'hidden', minHeight: 'calc(100vh - 64px)', position: 'relative' }}>
          <OrganicBg />

          {/* 3-column layout */}
          <div className="hero-layout" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', height: '100%', minHeight: 'calc(100vh - 64px)', padding: '48px 32px', position: 'relative', zIndex: 5 }}>

            {/* Left column — node cards */}
            <div className="hero-orbit hero-orbit-left" style={{ display: 'flex', flexDirection: 'column', gap: 0, width: 172, flexShrink: 0 }}>
              {HERO_CARDS.filter((_, i) => i < 3).map((card, i) => (
                <div key={card.id}>
                  <HeroNodeCard card={card} delay={i} />
                  {i < 2 && (
                    <div style={{
                      background: '#EDE9E2', border: '1px solid #D8D3C8',
                      borderRadius: 20, padding: '3px 10px', fontSize: 11,
                      fontFamily: 'Inter, sans-serif', color: '#4A4A4A',
                      whiteSpace: 'nowrap', display: 'inline-block',
                      marginBottom: 16, marginLeft: 20,
                    }}>
                      {i === 0 ? 'sparks' : 'informs'}
                    </div>
                  )}
                </div>
              ))}
              {/* collaborates pill */}
              <div style={{
                background: '#EDE9E2', border: '1px solid #D8D3C8',
                borderRadius: 20, padding: '3px 10px', fontSize: 11,
                fontFamily: 'Inter, sans-serif', color: '#4A4A4A',
                display: 'inline-block', marginLeft: 20,
              }}>collaborates</div>
            </div>

            {/* Center hero content */}
            <div className="hero-center" style={{ flex: 1, textAlign: 'center', maxWidth: 520, padding: '0 32px' }}>
            <div className="anim-fade-up" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 7, marginBottom: 24 }}>
              <LogoMark size={70} />
              <div style={{ fontFamily: 'Playfair Display, serif', fontSize: 36, fontWeight: 600, color: '#292724', letterSpacing: '-0.04em', lineHeight: 1 }}>Prudex</div>
              <div style={{ fontFamily: 'DM Mono, monospace', fontSize: 9, letterSpacing: '0.32em', color: '#766F66', textTransform: 'uppercase' }}>3D Knowledge Graphs</div>
            </div>
            {/* Eyebrow */}
            <p className="anim-fade-up" style={{ fontFamily: 'DM Mono, monospace', fontSize: 11, letterSpacing: '0.18em', color: '#8A8278', textTransform: 'uppercase', marginBottom: 24 }}>
              MAP IDEAS &nbsp;•&nbsp; CONNECT KNOWLEDGE &nbsp;•&nbsp; BUILD CLARITY
            </p>

            {/* Headline */}
            <h1 className="anim-fade-up-1" style={{
              fontFamily: 'Playfair Display, serif',
              fontWeight: 700, fontSize: 'clamp(36px, 5vw, 58px)',
              color: '#2C2C2C', lineHeight: 1.1, letterSpacing: '-0.02em',
              marginBottom: 20,
            }}>
              Find the shape of your{' '}
              <span style={{ color: '#3D5A4C' }}>next decision.</span>
            </h1>

            {/* Sub */}
            <p className="anim-fade-up-2" style={{
              fontFamily: 'Inter', fontSize: 16, color: '#8A8278',
              lineHeight: 1.65, marginBottom: 36,
            }}>
              Prudex turns scattered business information into a living knowledge graph.<br />
              Trace relationships, test assumptions, and move forward with conviction.
            </p>

            {/* Search bar */}
            <form className="anim-fade-up-3" onSubmit={(event) => event.preventDefault()}
              style={{
                display: 'flex', alignItems: 'center', gap: 0,
                background: '#FFFFFF', border: '1px solid #D8D3C8',
                borderRadius: 14, padding: '6px 6px 6px 16px',
                boxShadow: '0 4px 24px rgba(0,0,0,0.08)',
                marginBottom: 36,
              }}
            >
              <Search size={16} style={{ color: '#C4B89A', flexShrink: 0 }} />
              <input
                type="text"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Describe an idea, market, or decision to explore…"
                style={{
                  flex: 1, background: 'transparent', border: 'none', outline: 'none',
                  fontFamily: 'Inter', fontSize: 14, color: '#2C2C2C',
                  padding: '8px 12px',
                }}
              />
              <button
                type="submit"
                disabled={loading}
                style={{
                  display: 'flex', alignItems: 'center', gap: 8,
                  background: '#2C2C2C', border: 'none', borderRadius: 10,
                  padding: '11px 20px', cursor: loading ? 'default' : 'pointer',
                  fontFamily: 'Inter', fontWeight: 600, fontSize: 14, color: '#FFFFFF',
                  opacity: loading ? 0.7 : 1, transition: 'background 0.15s, opacity 0.15s',
                  flexShrink: 0,
                }}
                onMouseOver={(e) => { if (!loading) (e.currentTarget as HTMLElement).style.background = '#3D5A4C'; }}
                onMouseOut={(e) => { (e.currentTarget as HTMLElement).style.background = '#2C2C2C'; }}
              >
                {loading ? <Loader2 size={15} style={{ animation: 'spin 1s linear infinite' }} /> : <>Map the idea <ArrowRight size={14} /></>}
              </button>
            </form>

            {/* Feature pills */}
            <div className="anim-fade-up-3" style={{ display: 'flex', justifyContent: 'center', gap: 28, flexWrap: 'wrap' }}>
              {[
                { icon: <Sparkles size={14} />, text: 'Trace meaningful signals' },
                { icon: <Layers size={14} />,   text: 'Bring sources together' },
                { icon: <Network size={14} />,  text: 'Explore every connection' },
              ].map(({ icon, text }) => (
                <div key={text} style={{ display: 'flex', alignItems: 'center', gap: 8, fontFamily: 'Inter', fontSize: 12, color: '#8A8278' }}>
                  <span style={{ color: '#3D5A4C' }}>{icon}</span>
                  {text}
                </div>
              ))}
              </div>
            </div>

            {/* Right column — node cards */}
            <div className="hero-orbit hero-orbit-right" style={{ display: 'flex', flexDirection: 'column', gap: 0, width: 172, flexShrink: 0, alignItems: 'flex-end' }}>
              {HERO_CARDS.filter((_, i) => i >= 3).map((card, i) => (
                <div key={card.id} style={{ width: '100%' }}>
                  {i < 2 && (
                    <div style={{
                      background: '#EDE9E2', border: '1px solid #D8D3C8',
                      borderRadius: 20, padding: '3px 10px', fontSize: 11,
                      fontFamily: 'Inter, sans-serif', color: '#4A4A4A',
                      whiteSpace: 'nowrap', display: 'inline-block',
                      marginBottom: 12, marginLeft: 20,
                    }}>
                      {i === 0 ? 'organises' : 'feeds'}
                    </div>
                  )}
                  <HeroNodeCard card={card} delay={i + 3} />
                </div>
              ))}
              <div style={{
                background: '#EDE9E2', border: '1px solid #D8D3C8',
                borderRadius: 20, padding: '3px 10px', fontSize: 11,
                fontFamily: 'Inter, sans-serif', color: '#4A4A4A',
                display: 'inline-block', marginLeft: 20,
              }}>reveals</div>
            </div>

          </div>
        </section>
      ) : view === 'graph' && graphData ? (
        /* GRAPH VIEW */
        <section className="graph-view-enter flex flex-1 flex-col bg-[#f5f2ee] px-8 pb-8">
          {/* Graph header strip */}
          <div className="mb-4 flex items-center justify-between border-b border-[#ede9e2] py-4 pb-3">
            <div>
              <h2 style={{ fontFamily: 'Playfair Display, serif', fontWeight: 600, fontSize: 20, color: '#2C2C2C', margin: 0 }}>Prudex knowledge map</h2>
              <p style={{ fontFamily: 'Inter', fontSize: 12, color: '#8A8278', margin: '2px 0 0' }}>
                {graphData.nodes?.length ?? 0} analysis nodes · {graphData.edges?.length ?? 0} decision paths · select any node to explore
              </p>
            </div>
            <div style={{ display: 'flex', gap: 10 }}>
              <button
                onClick={openQuestionnaire}
                style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  background: '#FFFFFF', border: '1px solid #D8D3C8',
                  borderRadius: 10, padding: '8px 14px', cursor: 'pointer',
                  fontFamily: 'Inter', fontSize: 13, color: '#4A4A4A',
                  transition: 'all 0.15s',
                }}
                onMouseOver={(e) => ((e.currentTarget as HTMLElement).style.borderColor = '#2C2C2C')}
                onMouseOut={(e) => ((e.currentTarget as HTMLElement).style.borderColor = '#D8D3C8')}
              >
                <Search size={13} /> New Graph
              </button>
            </div>
          </div>

          {/* Graph canvas */}
          <div className="relative min-h-[75vh] flex-1">
            <div className="relative min-h-[75vh] flex-1 overflow-hidden rounded-2xl border border-[#d8d3c8] bg-[#fffefd] shadow-[0_4px_32px_rgba(0,0,0,0.07)]">
              <GraphCanvas data={graphData} selectedNodeId={selectedNode?.id} onNodeClick={handleNodeClick} />
            </div>

            {/* Node drawer */}
            {selectedNode && (
              <NodeDrawer
                node={selectedNode}
                messages={chatMessages}
                chatInput={chatInput}
                chatLoading={chatLoading}
                onClose={() => setSelectedNode(null)}
                onChange={setChatInput}
                onSend={handleSendMessage}
              />
            )}
          </div>
        </section>
      ) : null}
    </main>
  );
}
