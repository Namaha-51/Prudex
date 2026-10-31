'use client';

import { useState } from 'react';
import { Bot, Loader2, Send } from 'lucide-react';
import type { GraphData } from '@/lib/storage';

type Message = { id: string; role: 'user' | 'assistant'; text: string };

type MarketOracleChatProps = {
  graph: GraphData;
  idea: string;
};

function OracleReply({ text }: { text: string }) {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  return <div className="space-y-2.5">{lines.map((line, index) => {
    if (line.startsWith('###')) {
      return <h3 key={`${index}-${line}`} className="pt-1 text-xs font-bold uppercase tracking-[0.12em] text-black">{line.replace(/^#+\s*/, '').replace(/\*\*/g, '')}</h3>;
    }
    if (line.startsWith('- ')) {
      return <div key={`${index}-${line}`} className="flex gap-2 text-sm leading-6 text-zinc-800"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-black" /><span>{line.slice(2)}</span></div>;
    }
    return <p key={`${index}-${line}`} className="text-sm leading-6 text-zinc-800">{line}</p>;
  })}</div>;
}

export default function MarketOracleChat({ graph, idea }: MarketOracleChatProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);

  const send = async (event: React.FormEvent) => {
    event.preventDefault();
    const question = input.trim();
    if (!question || loading) return;
    const userMessage: Message = { id: `market-user-${Date.now()}`, role: 'user', text: question };
    setMessages((current) => [...current, userMessage]);
    setInput('');
    setLoading(true);
    try {
      const response = await fetch('http://localhost:8000/api/market-oracle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ idea, graph, user_message: question, history: messages.map(({ role, text }) => ({ role, text })) }),
      });
      if (!response.ok) throw new Error('The board-wide analysis service is unavailable.');
      const data = await response.json() as { reply?: string };
      setMessages((current) => [...current, { id: `market-assistant-${Date.now()}`, role: 'assistant', text: data.reply?.trim() || 'No board-wide answer was returned.' }]);
    } catch (error) {
      console.error(error);
      setMessages((current) => [...current, { id: `market-error-${Date.now()}`, role: 'assistant', text: 'The board-wide analysis service could not respond. Please try again.' }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-white text-[#111827]">
      <header className="border-b border-[#E5E7EB] px-5 py-4"><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.16em] text-zinc-500"><Bot size={14} className="text-black" /> Market Oracle</div><h2 className="mt-2 text-lg font-semibold tracking-[-0.03em] text-black">Ask about the entire map.</h2><p className="mt-1 text-xs leading-5 text-zinc-500">Responses weigh supportive signals and open constraints without taking one persona&apos;s side.</p></header>
      <div className="flex-1 space-y-3 overflow-y-auto px-5 py-5">{messages.length === 0 && <div className="rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] p-4 text-sm leading-6 text-zinc-700">Try: “Which condition most affects the next build decision?” or “Where does the route to market look strongest?”</div>}{messages.map((message) => <div key={message.id} className={message.role === 'user' ? 'ml-auto max-w-[88%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-black px-4 py-3 text-sm leading-6 text-white' : 'max-w-[94%] rounded-2xl rounded-bl-sm border border-[#E5E7EB] bg-white px-4 py-3 shadow-sm'}>{message.role === 'assistant' ? <OracleReply text={message.text} /> : message.text}</div>)}{loading && <div className="inline-flex items-center gap-2 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-3 py-2 text-xs text-zinc-600"><Loader2 size={14} className="animate-spin text-black" /> Reviewing the board…</div>}</div>
      <form onSubmit={send} className="flex gap-2 border-t border-[#E5E7EB] p-4"><input value={input} onChange={(event) => setInput(event.target.value)} placeholder="Ask about the board…" className="h-11 min-w-0 flex-1 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] px-3 text-sm text-black outline-none placeholder:text-zinc-400 focus:border-black" /><button type="submit" disabled={loading || !input.trim()} className="grid h-11 w-11 place-items-center rounded-xl bg-black text-white transition hover:bg-[#111827] disabled:cursor-not-allowed disabled:bg-zinc-300"><Send size={16} /></button></form>
    </div>
  );
}
