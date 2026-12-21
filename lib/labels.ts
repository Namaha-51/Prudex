// Plain-English names for what the board shows. The API keeps its own fixed
// titles and status codes; only the words on screen change here.
import type { GraphData } from '@/lib/types';

type BoardNode = GraphData['nodes'][number];

const GROUP_NAMES: Record<string, string> = {
  'Commercial Viability': 'Can this make money?',
  'Customer Desirability': 'Will people want it?',
  'Operational Feasibility': 'Can you deliver it?',
};

export const CHAT_SOURCE = 'Founder conversation';

/** The title the API gave the card. Layout order depends on it, so sort by this one. */
export function rawTitle(node: BoardNode): string {
  return node.node_title?.trim() || node.node_verdict?.trim() || node.label;
}

export function cardTitle(node: BoardNode): string {
  const title = rawTitle(node);
  return GROUP_NAMES[title] ?? title;
}

export function cardStatus(node: BoardNode): BoardNode['node_status'] {
  if (node.node_status === 'GREEN' || node.node_status === 'RED' || node.node_status === 'GREY') return node.node_status;
  if (Number(node.level) === 4 || node.sentiment_type === 'red' || node.node_type === 'drop_off') return 'RED';
  if (Number(node.level) === 3 || node.node_type === 'solution') return 'GREEN';
  return 'GREY';
}

/** What kind of card this is, in a few words. */
export function cardKind(node: BoardNode): string {
  const status = cardStatus(node);
  if (status === 'RED') return 'What could go wrong';
  if (status === 'GREEN') return 'What helps you';
  if (node.source_tag === CHAT_SOURCE) return 'Note from your chat';
  return Number(node.level) === 1 ? 'Main question' : 'What must be true';
}
