import localforage from 'localforage';

export type ChatMessage = { role: string; text: string };

// Configure IndexedDB database instance
localforage.config({
  name: 'Prudex',
  storeName: 'ephemeral_session_data',
});

export interface GraphData {
  nodes: Array<{
    id: string;
    label: string;
    node_verdict: string;
    type: string;
    node_type: 'core' | 'icp' | 'trade_off' | 'drop_off' | 'solution';
    summary: string;
    metric?: string;
    detailed_analysis?: string;
    persona_name?: string;
    persona_type?: string;
    persona_icon?: string;
    first_person_sentiment?: string;
    suggested_solution?: string;
    level?: number;
  }>;
  edges: Array<{
    source: string;
    target: string;
    relationship: string;
    injected?: boolean;
    color?: string;
  }>;
  board_summary: {
    mvp_definition: string;
    north_star_metric: string;
    cheat_sheet_notes: string[];
  };
  prompt?: string;
}

export const saveSessionGraph = async (data: GraphData): Promise<void> => {
  await localforage.setItem('active_graph', data);
};

export const getSessionGraph = async (): Promise<GraphData | null> => {
  return await localforage.getItem<GraphData>('active_graph');
};

export const saveChatHistory = async (nodeId: string, messages: ChatMessage[]): Promise<void> => {
  await localforage.setItem(`chat_${nodeId}`, messages);
};

// The core PM Hook feature: Complete, unrecoverable local session wipe
export const nukeSession = async (): Promise<void> => {
  await localforage.clear();
  if (typeof window !== 'undefined') {
    window.location.reload();
  }
};
