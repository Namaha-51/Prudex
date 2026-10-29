import localforage from 'localforage';

// Configure IndexedDB database instance
localforage.config({
  name: 'Prudex',
  storeName: 'ephemeral_session_data',
});

export interface GraphData {
  nodes: Array<{
    id: string;
    label: string;
    type: string;
    summary: string;
    metric?: string;
    detailed_analysis?: string;
    level?: number;
  }>;
  edges: Array<{ source: string; target: string; relationship: string }>;
  prompt?: string;
}

export const saveSessionGraph = async (data: GraphData): Promise<void> => {
  await localforage.setItem('active_graph', data);
};

export const getSessionGraph = async (): Promise<GraphData | null> => {
  return await localforage.getItem<GraphData>('active_graph');
};

export const saveChatHistory = async (nodeId: string, messages: any[]): Promise<void> => {
  await localforage.setItem(`chat_${nodeId}`, messages);
};

// The core PM Hook feature: Complete, unrecoverable local session wipe
export const nukeSession = async (): Promise<void> => {
  await localforage.clear();
  if (typeof window !== 'undefined') {
    window.location.reload();
  }
};
