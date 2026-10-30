'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CircleUserRound, Crosshair, ShieldCheck } from 'lucide-react';
import { drag } from 'd3-drag';
import { select } from 'd3-selection';
import { zoom, zoomIdentity } from 'd3-zoom';
import type { GraphData as PrudexGraphData } from '@/lib/storage';

interface GraphCanvasProps {
  data: PrudexGraphData;
  selectedNodeId?: string;
  onNodeClick: (node: PrudexGraphData['nodes'][number]) => void;
}

type BoardNode = PrudexGraphData['nodes'][number] & { x: number; y: number };
type BoardLink = { source: BoardNode; target: BoardNode; relationship: string; injected?: boolean; color?: string };
type BoardPosition = Pick<BoardNode, 'x' | 'y'>;

const BOARD_WIDTH = 3400;
const BOARD_HEIGHT = 1800;
const CARD_WIDTH = 340;
const CARD_HEIGHT = 174;
const CHEAT_WIDTH = 660;
const CHEAT_MIN_HEIGHT = 680;
const CHEAT_X = BOARD_WIDTH + 240;
const CHEAT_Y = 340;
const CONTENT_WIDTH = CHEAT_X + CHEAT_WIDTH + 130;

const CARD_STYLES: Record<PrudexGraphData['nodes'][number]['node_type'], { accent: string; surface: string }> = {
  core: { accent: '#000000', surface: '#FFFFFF' },
  icp: { accent: '#4F46E5', surface: '#FFFFFF' },
  trade_off: { accent: '#A16207', surface: '#FFFFFF' },
  drop_off: { accent: '#B91C1C', surface: '#FFFFFF' },
  solution: { accent: '#15803D', surface: '#FFFFFF' },
};

function nodeType(node: PrudexGraphData['nodes'][number]) {
  return node.node_type in CARD_STYLES ? node.node_type : 'core';
}

function nodeVerdict(node: PrudexGraphData['nodes'][number]) {
  return node.node_verdict?.trim() || node.label;
}

function isFrictionNode(node: BoardNode) {
  return node.node_type === 'drop_off' || /drop[\s-]?off|objection|friction|risk/i.test(nodeVerdict(node));
}

function isFrictionLink(link: BoardLink) {
  return isFrictionNode(link.target) || /drop[\s-]?off|objection|friction|risk/i.test(link.relationship);
}

function isPersonaSignal(node: BoardNode) {
  return Boolean(node.persona_name?.trim() && node.first_person_sentiment?.trim() && Number(node.level) >= 3 && node.node_type !== 'solution');
}

function personaGhostPosition(node: BoardNode, index: number) {
  const side = index % 2 === 0 ? 1 : -1;
  return { x: node.x + (side === 1 ? CARD_WIDTH + 82 : -82), y: node.y + 56, side };
}

function shortText(value: string, limit: number) {
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
}

function wrapText(value: string, maxCharacters: number, maxLines: number) {
  const words = value.trim().split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let line = '';
  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word;
    if (candidate.length <= maxCharacters || !line) {
      line = candidate;
      continue;
    }
    lines.push(line);
    line = word;
    if (lines.length === maxLines - 1) break;
  }
  if (line && lines.length < maxLines) lines.push(line);
  const hasOverflow = words.join(' ').length > lines.join(' ').length;
  if (hasOverflow && lines.length) {
    lines[lines.length - 1] = `${lines[lines.length - 1].replace(/[.…]+$/, '').slice(0, maxCharacters - 1)}…`;
  }
  return lines;
}

function equallySpaced(count: number, min: number, max: number) {
  if (count <= 1) return [(min + max) / 2];
  return Array.from({ length: count }, (_, index) => min + ((max - min) * index) / (count - 1));
}

function createBoard(data: PrudexGraphData): { nodes: BoardNode[]; links: BoardLink[] } {
  const root = data.nodes.find((node) => Number(node.level) === 1) ?? data.nodes[0];
  if (!root) return { nodes: [], links: [] };

  const level = (node: PrudexGraphData['nodes'][number]) => Math.min(4, Math.max(1, Number(node.level) || (node.id === root.id ? 1 : 3)));
  const sourceNodes = [...data.nodes].sort((a, b) => level(a) - level(b) || nodeVerdict(a).localeCompare(nodeVerdict(b)));
  const byId = new Map(sourceNodes.map((node) => [node.id, node]));
  const children = new Map<string, PrudexGraphData['nodes'][number][]>();

  data.edges.forEach((edge) => {
    const source = byId.get(String(edge.source));
    const target = byId.get(String(edge.target));
    if (!source || !target || level(target) !== level(source) + 1) return;
    children.set(source.id, [...(children.get(source.id) ?? []), target]);
  });

  const coordinates = new Map<string, BoardPosition>();
  coordinates.set(root.id, { x: (BOARD_WIDTH - CARD_WIDTH) / 2, y: 100 });
  const pillars = sourceNodes.filter((node) => level(node) === 2);
  const pillarCenters = equallySpaced(pillars.length, 560, BOARD_WIDTH - 560);
  pillars.forEach((pillar, index) => {
    const centerX = pillarCenters[index];
    coordinates.set(pillar.id, { x: centerX - CARD_WIDTH / 2, y: 540 });
    const reactions = children.get(pillar.id) ?? [];
    const reactionCenters = equallySpaced(reactions.length, centerX - 270, centerX + 270);
    reactions.forEach((reaction, reactionIndex) => {
      const reactionCenter = reactionCenters[reactionIndex];
      coordinates.set(reaction.id, { x: reactionCenter - CARD_WIDTH / 2, y: 1010 });
      (children.get(reaction.id) ?? []).forEach((outcome, outcomeIndex) => {
        coordinates.set(outcome.id, {
          x: reactionCenter - CARD_WIDTH / 2 + (outcomeIndex % 2 === 0 ? -130 : 130),
          y: 1480 + Math.floor(outcomeIndex / 2) * 310,
        });
      });
    });
  });

  sourceNodes.filter((node) => !coordinates.has(node.id)).forEach((node, index) => {
    const column = index % 5;
    const row = Math.floor(index / 5);
    coordinates.set(node.id, { x: 180 + column * 470, y: 1040 + row * 330 });
  });

  // Conversation additions are placed beside their active parent after the
  // normal hierarchy is laid out. This keeps their connector visible while
  // avoiding a graph-wide layout reset.
  data.edges.filter((edge) => edge.injected).forEach((edge, index) => {
    const source = byId.get(String(edge.source));
    const target = byId.get(String(edge.target));
    const sourcePosition = source ? coordinates.get(source.id) : undefined;
    if (!target || !sourcePosition) return;
    const side = index % 2 === 0 ? 1 : -1;
    coordinates.set(target.id, {
      x: sourcePosition.x + side * (CARD_WIDTH + 150),
      y: sourcePosition.y + CARD_HEIGHT + 210 + Math.floor(index / 2) * 42,
    });
  });

  const nodes: BoardNode[] = sourceNodes.map((node) => ({ ...node, ...coordinates.get(node.id)! }));
  const boardNodeById = new Map(nodes.map((node) => [node.id, node]));
  const linkedTargets = new Set<string>();
  const links: BoardLink[] = [];
  data.edges.forEach((edge) => {
    const source = boardNodeById.get(String(edge.source));
    const target = boardNodeById.get(String(edge.target));
    if (!source || !target) return;
    const isHierarchyLink = level(target) === level(source) + 1;
    if ((!edge.injected && !isHierarchyLink) || (!edge.injected && linkedTargets.has(target.id))) return;
    linkedTargets.add(target.id);
    links.push({ source, target, relationship: edge.relationship || 'connects', injected: edge.injected, color: edge.color });
  });
  nodes.filter((node) => node.id !== root.id && !linkedTargets.has(node.id)).forEach((node) => {
    const parent = nodes.find((candidate) => level(candidate) === level(node) - 1) ?? boardNodeById.get(root.id)!;
    links.push({ source: parent, target: node, relationship: level(node) === 2 ? 'frames focus' : 'reveals signal' });
  });
  return { nodes, links };
}

function edgePath(link: BoardLink) {
  const startX = link.source.x + CARD_WIDTH / 2;
  const startY = link.source.y + CARD_HEIGHT;
  const endX = link.target.x + CARD_WIDTH / 2;
  const endY = link.target.y;
  const bend = Math.max(160, Math.abs(endY - startY) * 0.46);
  return {
    path: `M ${startX} ${startY} C ${startX} ${startY + bend}, ${endX} ${endY - bend}, ${endX} ${endY}`,
    labelX: (startX + endX) / 2,
    labelY: (startY + endY) / 2,
  };
}

function labelPillPath(x: number, y: number, width: number) {
  const left = x - width / 2;
  const right = x + width / 2;
  return `M ${left + 12} ${y - 15} H ${right - 12} Q ${right} ${y - 15} ${right} ${y - 3} V ${y + 3} Q ${right} ${y + 15} ${right - 12} ${y + 15} H ${left + 12} Q ${left} ${y + 15} ${left} ${y + 3} V ${y - 3} Q ${left} ${y - 15} ${left + 12} ${y - 15} Z`;
}

export default function GraphCanvas({ data, selectedNodeId, onNodeClick }: GraphCanvasProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const worldRef = useRef<SVGGElement>(null);
  const nodeElementRefs = useRef(new Map<string, SVGGElement>());
  const cheatSheetRef = useRef<SVGGElement>(null);
  const hasInitialisedZoom = useRef(false);
  const initialBoard = useMemo(() => createBoard(data), [data]);
  const [nodePositions, setNodePositions] = useState<Record<string, BoardPosition>>({});
  const [cheatSheetPosition, setCheatSheetPosition] = useState<BoardPosition>({ x: CHEAT_X, y: CHEAT_Y });
  const board = useMemo(() => {
    const nodes = initialBoard.nodes.map((node) => ({ ...node, ...nodePositions[node.id] }));
    const nodesById = new Map(nodes.map((node) => [node.id, node]));
    data.edges.filter((edge) => edge.injected).forEach((edge, index) => {
      const source = nodesById.get(String(edge.source));
      const target = nodesById.get(String(edge.target));
      // If the user has dragged the active persona, spawn its conversation
      // insight relative to that live position—not the original board layout.
      if (!source || !target || nodePositions[target.id] || !nodePositions[source.id]) return;
      const side = index % 2 === 0 ? 1 : -1;
      target.x = source.x + side * (CARD_WIDTH + 150);
      target.y = source.y + CARD_HEIGHT + 210 + Math.floor(index / 2) * 42;
    });
    return {
      nodes,
      links: initialBoard.links.map((link) => ({
        ...link,
        source: nodesById.get(link.source.id) ?? link.source,
        target: nodesById.get(link.target.id) ?? link.target,
      })),
    };
  }, [initialBoard, nodePositions, data.edges]);
  const summary = data.board_summary ?? {
    mvp_definition: 'A focused business decision map.',
    north_star_metric: 'Founders reaching a useful first decision.',
    cheat_sheet_notes: ['Open a card to explore the evidence.', 'Keep the first workflow narrow.', 'Turn insights into a founder decision.'],
  };
  const playbookBuildLines = wrapText(summary.mvp_definition, 72, 8);
  const playbookSignalHeadingY = 105 + playbookBuildLines.length * 24 + 34;
  const playbookSignalLines = wrapText(summary.north_star_metric, 72, 8);
  const playbookNotesHeadingY = playbookSignalHeadingY + 30 + playbookSignalLines.length * 24 + 34;
  const playbookNotes = summary.cheat_sheet_notes.slice(0, 4).reduce<{ rows: { index: number; lines: string[]; y: number }[]; nextY: number }>((layout, note, index) => {
    const lines = wrapText(note, 70, 4);
    return {
      rows: [...layout.rows, { index, lines, y: layout.nextY }],
      nextY: layout.nextY + lines.length * 20 + 16,
    };
  }, { rows: [], nextY: playbookNotesHeadingY + 32 }).rows;
  const lastPlaybookNote = playbookNotes[playbookNotes.length - 1];
  const playbookHeight = Math.max(CHEAT_MIN_HEIGHT, (lastPlaybookNote?.y ?? playbookNotesHeadingY) + (lastPlaybookNote?.lines.length ?? 0) * 20 + 58);
  const personaSignals = board.nodes.filter(isPersonaSignal).map((node, index) => ({ node, ...personaGhostPosition(node, index) }));

  useEffect(() => {
    const svg = svgRef.current;
    const world = worldRef.current;
    if (!svg || !world) return;
    const svgSelection = select(svg);
    const zoomBehavior = zoom<SVGSVGElement>()
      .scaleExtent([0.1, 4])
      .on('zoom', (event) => world.setAttribute('transform', event.transform.toString()));
    svgSelection.call(zoomBehavior);
    svgSelection.on('dblclick.zoom', null);
    if (!hasInitialisedZoom.current) {
      const { width, height } = svg.getBoundingClientRect();
      const initialScale = Math.max(0.12, Math.min(0.68, (width - 120) / CONTENT_WIDTH, (height - 120) / BOARD_HEIGHT));
      const initialTransform = zoomIdentity
        .translate((width - CONTENT_WIDTH * initialScale) / 2, (height - BOARD_HEIGHT * initialScale) / 2)
        .scale(initialScale);
      svgSelection.call(zoomBehavior.transform, initialTransform);
      hasInitialisedZoom.current = true;
    }
    return () => { svgSelection.on('.zoom', null); };
  }, [initialBoard.nodes.length]);

  useEffect(() => {
    const world = worldRef.current;
    if (!world) return;
    const bindDrag = (element: SVGGElement | null, position: BoardPosition, updatePosition: (nextPosition: BoardPosition) => void) => {
      if (!element) return;
      const cardDrag = drag<SVGGElement, unknown>()
        .container(() => world)
        .subject(() => ({ ...position }))
        .clickDistance(4)
        .on('start', (event) => {
          event.sourceEvent?.stopPropagation();
          select(element).style('cursor', 'grabbing');
        })
        .on('drag', (event) => updatePosition({ x: event.x, y: event.y }))
        .on('end', () => select(element).style('cursor', 'grab'));
      select(element).call(cardDrag);
    };
    board.nodes.forEach((node) => {
      bindDrag(nodeElementRefs.current.get(node.id) ?? null, node, (nextPosition) => {
        setNodePositions((current) => ({ ...current, [node.id]: nextPosition }));
      });
    });
    bindDrag(cheatSheetRef.current, cheatSheetPosition, setCheatSheetPosition);
  }, [board.nodes, cheatSheetPosition]);

  return (
    <div className="relative h-screen w-screen overflow-hidden bg-white">
      <svg ref={svgRef} aria-label="Prudex decision map canvas" className="h-screen w-screen touch-none bg-white" width="100%" height="100%" role="application">
        <defs>
          <pattern id="blueprint-dot-grid" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="0.9" fill="#D1D5DB" opacity="0.9" /></pattern>
          <filter id="card-shadow" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="4" stdDeviation="5.5" floodColor="#000000" floodOpacity="0.08" /></filter>
          <filter id="edge-glow" x="-30%" y="-30%" width="160%" height="160%"><feDropShadow dx="0" dy="0" stdDeviation="2" floodColor="#D1D5DB" floodOpacity="0.78" /></filter>
          <filter id="danger-glow" x="-40%" y="-40%" width="180%" height="180%"><feDropShadow dx="0" dy="0" stdDeviation="3" floodColor="#B91C1C" floodOpacity="0.42" /></filter>
          <marker id="arrow-light" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto"><path d="M 0 0 L 8 4 L 0 8 z" fill="#111827" /></marker>
          <marker id="arrow-danger" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto"><path d="M 0 0 L 8 4 L 0 8 z" fill="#B91C1C" /></marker>
          <marker id="arrow-success" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto"><path d="M 0 0 L 8 4 L 0 8 z" fill="#15803D" /></marker>
          <marker id="arrow-neutral" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto"><path d="M 0 0 L 8 4 L 0 8 z" fill="#6B7280" /></marker>
        </defs>
        <rect width="100%" height="100%" fill="url(#blueprint-dot-grid)" />

        <g ref={worldRef}>
          {board.links.map((link) => {
            const { path, labelX, labelY } = edgePath(link);
            const friction = isFrictionLink(link);
            const accent = link.color ?? (friction ? '#B91C1C' : '#111827');
            const isDanger = accent === '#B91C1C' || accent === '#E82034';
            const marker = accent === '#62d59c' || accent === '#15803D' ? 'url(#arrow-success)' : accent === '#a3a3a3' || accent === '#6B7280' ? 'url(#arrow-neutral)' : isDanger ? 'url(#arrow-danger)' : 'url(#arrow-light)';
            const label = shortText(link.relationship, 28);
            const labelWidth = Math.max(128, label.length * 8 + 34);
            return <g key={`${link.source.id}-${link.target.id}`}>
              <path d={path} fill="none" stroke={accent} strokeWidth={isDanger ? 2.7 : 2.2} strokeLinecap="round" opacity="0.94" filter={isDanger ? 'url(#danger-glow)' : 'url(#edge-glow)'} markerEnd={marker} />
              <path d={labelPillPath(labelX, labelY, labelWidth)} fill="#FFFFFF" stroke={accent} strokeOpacity="0.62" strokeWidth="1" />
              <text x={labelX} y={labelY + 4.5} textAnchor="middle" fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="13" fontWeight="700">{label}</text>
            </g>;
          })}

          {personaSignals.map(({ node, x, y, side }) => {
            const friction = isFrictionNode(node);
            const accent = friction ? '#B91C1C' : '#6B7280';
            const noteEdgeX = node.x + (side === 1 ? CARD_WIDTH : 0);
            const personaEdgeX = x - side * 33;
            return <path key={`persona-link-${node.id}`} d={`M ${noteEdgeX} ${node.y + 58} C ${noteEdgeX + side * 40} ${node.y + 58}, ${personaEdgeX - side * 20} ${y}, ${personaEdgeX} ${y}`} fill="none" stroke={accent} strokeWidth="2" strokeDasharray="5 5" strokeLinecap="round" filter={friction ? 'url(#danger-glow)' : 'url(#edge-glow)'} />;
          })}

          {board.nodes.map((node) => {
            const kind = nodeType(node);
            const style = CARD_STYLES[kind];
            const selected = node.id === selectedNodeId;
            const verdictLines = wrapText(nodeVerdict(node), 19, 3);
            const textStartY = CARD_HEIGHT / 2 - ((verdictLines.length - 1) * 22) / 2 + 7;
            return <g
              key={node.id}
              ref={(element) => { if (element) nodeElementRefs.current.set(node.id, element); else nodeElementRefs.current.delete(node.id); }}
              transform={`translate(${node.x} ${node.y})`}
              role="button"
              tabIndex={0}
              aria-pressed={selected}
              aria-label={`Open ${nodeVerdict(node)}`}
              style={{ cursor: 'grab' }}
              onClick={() => onNodeClick(node)}
              onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onNodeClick(node); } }}
            >
              <rect width={CARD_WIDTH} height={CARD_HEIGHT} rx="14" fill={style.surface} stroke="#111827" strokeWidth="1" filter="url(#card-shadow)" />
              <rect x="0" y="0" width="4" height={CARD_HEIGHT} rx="2" fill={style.accent} />
              <path d={`M 20 25 H ${CARD_WIDTH - 20}`} stroke="#E5E7EB" strokeWidth="1" />
              <text x={CARD_WIDTH / 2} y={textStartY} textAnchor="middle" fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="26" fontWeight="800" letterSpacing="-0.7">
                {verdictLines.map((line, index) => <tspan key={`${line}-${index}`} x={CARD_WIDTH / 2} dy={index === 0 ? 0 : 22}>{line}</tspan>)}
              </text>
              <text x="22" y={CARD_HEIGHT - 21} fill={style.accent} fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="10" fontWeight="800" letterSpacing="1.6">{kind.replace('_', ' ').toUpperCase()}</text>
            </g>;
          })}

          {personaSignals.map(({ node, x, y }) => {
            const friction = isFrictionNode(node);
            const accent = friction ? '#B91C1C' : '#6B7280';
            const AvatarIcon = friction ? AlertTriangle : CircleUserRound;
            return <g
              key={`persona-${node.id}`}
              role="button"
              tabIndex={0}
              aria-label={`Open ${node.persona_name}'s perspective on ${nodeVerdict(node)}`}
              style={{ cursor: 'pointer' }}
              onClick={() => onNodeClick(node)}
              onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onNodeClick(node); } }}
            >
              <text x={x} y={y - 47} textAnchor="middle" fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="13" fontWeight="800">{shortText(node.persona_name ?? '', 24)}</text>
              <circle cx={x} cy={y} r="34" fill="#FFFFFF" stroke={accent} strokeWidth="1.5" filter={friction ? 'url(#danger-glow)' : 'url(#edge-glow)'} />
              <AvatarIcon x={x - 10} y={y - 10} width="20" height="20" color={accent} strokeWidth={2.2} aria-hidden="true" />
              <text x={x} y={y + 53} textAnchor="middle" fill="#6B7280" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="10" fontWeight="700" letterSpacing="0.2">{shortText(node.persona_type ?? '', 27)}</text>
            </g>;
          })}

          <g ref={cheatSheetRef} transform={`translate(${cheatSheetPosition.x} ${cheatSheetPosition.y})`} style={{ cursor: 'grab' }}>
            <rect width={CHEAT_WIDTH} height={playbookHeight} rx="16" fill="#FFFFFF" stroke="#111827" strokeWidth="1" filter="url(#card-shadow)" />
            <rect x="0" y="0" width="4" height={playbookHeight} rx="2" fill="#000000" />
            <Crosshair x="28" y="28" width="24" height="24" color="#000000" strokeWidth={1.8} aria-hidden="true" />
            <text x="68" y="47" fill="#000000" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="20" fontWeight="800" letterSpacing="1.3">FOUNDER PLAYBOOK</text>
            <path d={`M 26 67 H ${CHEAT_WIDTH - 26}`} stroke="#E5E7EB" />
            <text x="30" y="86" fill="#6B7280" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="13" fontWeight="800" letterSpacing="1.7">DAY-1 BUILD</text>
            {playbookBuildLines.map((line, index) => <text key={`build-${line}-${index}`} x="30" y={105 + index * 24} fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="17" fontWeight="600">{line}</text>)}
            <text x="30" y={playbookSignalHeadingY} fill="#6B7280" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="13" fontWeight="800" letterSpacing="1.7">SUCCESS SIGNAL</text>
            {playbookSignalLines.map((line, index) => <text key={`signal-${line}-${index}`} x="30" y={playbookSignalHeadingY + 30 + index * 24} fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="17" fontWeight="600">{line}</text>)}
            <ShieldCheck x="30" y={playbookNotesHeadingY - 15} width="19" height="19" color="#15803D" strokeWidth={2} aria-hidden="true" />
            <text x="58" y={playbookNotesHeadingY} fill="#6B7280" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="13" fontWeight="800" letterSpacing="1.7">FOUNDER MOVES</text>
            {playbookNotes.map(({ index, lines, y }) => <g key={`note-${index}`}>
              <circle cx="36" cy={y - 6} r="4" fill="#15803D" />
              {lines.map((line, lineIndex) => <text key={`${line}-${lineIndex}`} x="52" y={y + lineIndex * 20} fill="#374151" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="15" fontWeight="500">{line}</text>)}
            </g>)}
            <text x="30" y={playbookHeight - 26} fill="#9CA3AF" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="12" fontWeight="700" letterSpacing="1.3">DRAG TO REPOSITION</text>
          </g>
        </g>
      </svg>
    </div>
  );
}
