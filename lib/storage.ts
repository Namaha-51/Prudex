// Board persistence: IndexedDB in this browser as a fast cache, and the Prudex
// API (Postgres in production) as the copy that survives a cleared browser.
import localforage from 'localforage';
import { apiFetch } from '@/lib/api';
import type { GraphData } from '@/lib/types';

localforage.config({ name: 'Prudex', storeName: 'ephemeral_session_data' });

const ACTIVE_KEY = 'active_graph';

type BoardSummary = { id: string; title: string; created_at: string; updated_at: string };

export const newBoardId = (): string => crypto.randomUUID();

function boardTitle(graph: GraphData): string {
  try {
    const concept = JSON.parse(graph.prompt ?? '{}')?.business_simulation?.concept;
    if (typeof concept === 'string' && concept.trim()) return concept.trim().slice(0, 200);
  } catch { /* prompt is not JSON */ }
  return 'Untitled board';
}

/** Cache the board locally, then save it to the API. A failed upload is logged and retried on the next save. */
export const saveSessionGraph = async (graph: GraphData): Promise<void> => {
  await localforage.setItem(ACTIVE_KEY, graph);
  if (!graph.board_id) return;
  try {
    await apiFetch<BoardSummary>(`boards/${graph.board_id}`, { method: 'PUT', body: { title: boardTitle(graph), graph } });
  } catch (error) {
    console.warn('Board saved in this browser only; the server copy failed.', error);
  }
};

/** The board to resume: this browser's cached copy, else the latest one saved to the API. */
export const getSessionGraph = async (): Promise<GraphData | null> => {
  const cached = await localforage.getItem<GraphData>(ACTIVE_KEY);
  if (cached) return cached;
  try {
    const [latest] = await apiFetch<BoardSummary[]>('boards');
    if (!latest) return null;
    const graph = await apiFetch<GraphData>(`boards/${latest.id}`);
    await localforage.setItem(ACTIVE_KEY, graph);
    return graph;
  } catch {
    return null;
  }
};

/** End the session: delete the board from the API and wipe this browser's copy. */
export const nukeSession = async (boardId?: string): Promise<void> => {
  if (boardId) {
    try {
      await apiFetch<void>(`boards/${boardId}`, { method: 'DELETE' });
    } catch (error) {
      console.warn('Could not delete the server copy of this board.', error);
    }
  }
  await localforage.clear();
  if (typeof window !== 'undefined') window.location.reload();
};
