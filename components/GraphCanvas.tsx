'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CircleUserRound, Crosshair } from 'lucide-react';
import { drag } from 'd3-drag';
import { select } from 'd3-selection';
import { zoom, zoomIdentity, type ZoomBehavior } from 'd3-zoom';
import type { GraphData as PrudexGraphData } from '@/lib/types';
import { cardKind, cardStatus, cardTitle, rawTitle } from '@/lib/labels';
import { savedBrief } from '@/lib/storage';
import CompetitorForesight from '@/components/CompetitorForesight';

interface GraphCanvasProps {
  data: PrudexGraphData;
  selectedNodeId?: string;
  /** Goes up by one each time the founder asks to see the competitor analysis; 0 means not asked yet. */
  competitorFocus: number;
  onNodeClick: (node: PrudexGraphData['nodes'][number], interaction: 'node' | 'persona') => void;
}

type BoardNode = PrudexGraphData['nodes'][number] & { x: number; y: number };
type BoardLink = { source: BoardNode; target: BoardNode; relationship: string; injected?: boolean; color?: string };
type BoardPosition = Pick<BoardNode, 'x' | 'y'>;

const BOARD_WIDTH = 7200;
const BOARD_HEIGHT = 2700;
// Tree nodeSize and separation distances are intentionally large: a maximum
// of three children per node can occupy each row without card or path overlap.
const NODE_SIZE = [380, 190] as const;
const [CARD_WIDTH, CARD_HEIGHT] = NODE_SIZE;
const TREE_DX = 720;
const TREE_DY = 600;
const CHEAT_WIDTH = 820;
const CHEAT_MIN_HEIGHT = 900;
const CHEAT_X = BOARD_WIDTH + 240;
const COMPETITOR_WIDTH = CHEAT_WIDTH;
const COMPETITOR_HEIGHT = CHEAT_MIN_HEIGHT;
// One column to the right of the trees: competitor analysis first, the founder's playbook right below it.
const COMPETITOR_X = CHEAT_X;
const COMPETITOR_Y = 120;
const CHEAT_Y = COMPETITOR_Y + COMPETITOR_HEIGHT + 80;
const CONTENT_WIDTH = BOARD_WIDTH;
// Space the top bar needs when the view moves to the competitor analysis.
const FOCUS_TOP = 88;

const STATUS_STYLES: Record<PrudexGraphData['nodes'][number]['node_status'], { accent: string; surface: string; border: string }> = {
  GREEN: { accent: '#15803D', surface: '#F0FDF4', border: '#22C55E' },
  RED: { accent: '#B91C1C', surface: '#FEF2F2', border: '#EF4444' },
  GREY: { accent: '#52525B', surface: '#FAFAFA', border: '#A1A1AA' },
};

function isFrictionNode(node: BoardNode) {
  return cardStatus(node) === 'RED';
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

// Largest type size at which the whole title fits the card without an ellipsis.
// Each step trades font size for characters per line, so long titles shrink
// instead of overflowing into the card's footer or a neighbour.
const TITLE_FITS = [
  { fontSize: 26, lineHeight: 22, maxCharacters: 19, maxLines: 3 },
  { fontSize: 22, lineHeight: 21, maxCharacters: 23, maxLines: 3 },
  { fontSize: 19, lineHeight: 20, maxCharacters: 27, maxLines: 4 },
] as const;

function fitTitle(value: string) {
  for (const fit of TITLE_FITS) {
    const lines = wrapText(value, fit.maxCharacters, fit.maxLines);
    if (!lines.some((line) => line.endsWith('…'))) return { ...fit, lines };
  }
  const last = TITLE_FITS[TITLE_FITS.length - 1];
  return { ...last, lines: wrapText(value, last.maxCharacters, last.maxLines) };
}

// Room on each side of a card for the persona avatar that sits beside it.
const CARD_GAP_X = 190;
const CARD_GAP_Y = 120;

// Where the two wide panels start. Cards added from a chat are kept clear of them.
const PANEL_AREAS = [
  { x: COMPETITOR_X, y: COMPETITOR_Y, width: COMPETITOR_WIDTH, height: COMPETITOR_HEIGHT },
  { x: CHEAT_X, y: CHEAT_Y, width: CHEAT_WIDTH, height: CHEAT_MIN_HEIGHT * 2 },
];

// Deterministic collision pass: walk cards top-to-bottom, left-to-right and push
// any card that overlaps an already placed one, or a panel, to the right of it. Tree rows
// keep their height, so the hierarchy still reads top-down.
function separateCards(coordinates: Map<string, BoardPosition>) {
  const ids = [...coordinates.keys()].sort((a, b) => coordinates.get(a)!.y - coordinates.get(b)!.y || coordinates.get(a)!.x - coordinates.get(b)!.x);
  const placed: BoardPosition[] = [];
  ids.forEach((id) => {
    const position = { ...coordinates.get(id)! };
    for (let guard = 0; guard < ids.length; guard += 1) {
      const blocker = placed.find((other) => Math.abs(other.y - position.y) < CARD_HEIGHT + CARD_GAP_Y && position.x < other.x + CARD_WIDTH + CARD_GAP_X && other.x < position.x + CARD_WIDTH + CARD_GAP_X);
      const panel = PANEL_AREAS.find((area) => position.y < area.y + area.height && area.y < position.y + CARD_HEIGHT && position.x < area.x + area.width && area.x < position.x + CARD_WIDTH);
      if (!blocker && !panel) break;
      position.x = Math.max(blocker ? blocker.x + CARD_WIDTH + CARD_GAP_X : 0, panel ? panel.x + panel.width + CARD_GAP_X : 0);
    }
    coordinates.set(id, position);
    placed.push(position);
  });
}

function equallySpaced(count: number, min: number, max: number) {
  if (count <= 1) return [(min + max) / 2];
  return Array.from({ length: count }, (_, index) => min + ((max - min) * index) / (count - 1));
}

function createBoard(data: PrudexGraphData): { nodes: BoardNode[]; links: BoardLink[] } {
  if (!data.nodes.length) return { nodes: [], links: [] };
  const level = (node: PrudexGraphData['nodes'][number]) => Math.min(4, Math.max(1, Number(node.level) || 2));
  const sourceNodes = [...data.nodes].sort((a, b) => level(a) - level(b) || rawTitle(a).localeCompare(rawTitle(b)));
  const byId = new Map(sourceNodes.map((node) => [node.id, node]));
  const children = new Map<string, PrudexGraphData['nodes'][number][]>();

  data.edges.forEach((edge) => {
    const source = byId.get(String(edge.source));
    const target = byId.get(String(edge.target));
    if (!source || !target || level(target) !== level(source) + 1) return;
    children.set(source.id, [...(children.get(source.id) ?? []), target]);
  });

  const coordinates = new Map<string, BoardPosition>();
  const pillars = sourceNodes.filter((node) => level(node) === 1);
  const pillarCenters = equallySpaced(pillars.length, TREE_DX * 1.25, BOARD_WIDTH - TREE_DX * 1.25);
  pillars.forEach((pillar, index) => {
    const centerX = pillarCenters[index];
    coordinates.set(pillar.id, { x: centerX - CARD_WIDTH / 2, y: 120 });
    const topics = children.get(pillar.id) ?? [];
    const topicCenters = equallySpaced(topics.length, centerX - TREE_DX * 0.62, centerX + TREE_DX * 0.62);
    topics.forEach((topic, topicIndex) => {
      const topicCenter = topicCenters[topicIndex];
      coordinates.set(topic.id, { x: topicCenter - CARD_WIDTH / 2, y: 120 + TREE_DY });
      const advantages = children.get(topic.id) ?? [];
      const advantageCenters = equallySpaced(advantages.length, topicCenter - TREE_DX * 0.34, topicCenter + TREE_DX * 0.34);
      advantages.forEach((advantage, advantageIndex) => {
        const advantageCenter = advantageCenters[advantageIndex];
        coordinates.set(advantage.id, { x: advantageCenter - CARD_WIDTH / 2, y: 120 + TREE_DY * 2 });
        const frictions = children.get(advantage.id) ?? [];
        frictions.forEach((friction, frictionIndex) => {
          coordinates.set(friction.id, {
            x: advantageCenter - CARD_WIDTH / 2 + (frictionIndex - (frictions.length - 1) / 2) * TREE_DX * 0.34,
            y: 120 + TREE_DY * 3,
          });
        });
      });
    });
  });

  sourceNodes.filter((node) => !coordinates.has(node.id)).forEach((node, index) => {
    const column = index % 5;
    const row = Math.floor(index / 5);
    coordinates.set(node.id, { x: 320 + column * (CARD_WIDTH + TREE_DX * 0.34), y: 120 + TREE_DY * 4 + row * (CARD_HEIGHT + TREE_DY * 0.22) });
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

  separateCards(coordinates);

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
  nodes.filter((node) => level(node) > 1 && !linkedTargets.has(node.id)).forEach((node) => {
    const parent = nodes.find((candidate) => level(candidate) === level(node) - 1);
    if (parent) links.push({ source: parent, target: node, relationship: 'leads to' });
  });
  return { nodes, links };
}

function edgePath(link: BoardLink) {
  const startX = link.source.x + CARD_WIDTH / 2;
  const startY = link.source.y + CARD_HEIGHT;
  const endX = link.target.x + CARD_WIDTH / 2;
  const endY = link.target.y;
  // A deterministic nudge gives every connector a hand-inked, organic bend
  // without causing paths to jump when React redraws the board.
  const signature = `${link.source.id}:${link.target.id}`.split('').reduce((total, character) => total + character.charCodeAt(0), 0);
  const sway = ((signature % 19) - 9) * 5;
  const bend = Math.max(150, Math.abs(endY - startY) * 0.42);
  const middleX = (startX + endX) / 2 + sway;
  const middleY = (startY + endY) / 2;
  return {
    path: `M ${startX} ${startY} C ${startX + sway * 0.3} ${startY + bend * 0.54}, ${middleX - sway * 0.5} ${middleY - 34}, ${middleX} ${middleY} S ${endX - sway * 0.3} ${endY - bend * 0.48}, ${endX} ${endY}`,
    sketchPath: `M ${startX + 3} ${startY + 1} C ${startX + sway * 0.3 + 5} ${startY + bend * 0.54 - 5}, ${middleX - sway * 0.5 - 6} ${middleY - 27}, ${middleX + 4} ${middleY - 2} S ${endX - sway * 0.3 + 5} ${endY - bend * 0.48 + 3}, ${endX + 2} ${endY - 1}`,
    labelX: middleX,
    labelY: middleY,
  };
}

function organicCardPath(width: number, height: number, seed: string) {
  const signature = seed.split('').reduce((total, character) => total + character.charCodeAt(0), 0);
  const wobble = (offset: number) => ((signature + offset * 11) % 7) - 3;
  const radius = 15;
  return `M ${radius + wobble(1)} ${2 + wobble(2) * 0.2} H ${width - radius + wobble(3)} Q ${width + wobble(4) * 0.25} ${2 + wobble(5) * 0.2} ${width + wobble(6) * 0.2} ${radius + wobble(7)} V ${height - radius + wobble(8)} Q ${width + wobble(9) * 0.2} ${height + wobble(10) * 0.2} ${width - radius + wobble(11)} ${height + wobble(12) * 0.2} H ${radius + wobble(13)} Q ${wobble(14) * 0.2} ${height + wobble(15) * 0.2} ${wobble(16) * 0.2} ${height - radius + wobble(17)} V ${radius + wobble(18)} Q ${wobble(19) * 0.2} ${2 + wobble(20) * 0.2} ${radius + wobble(21)} ${2 + wobble(22) * 0.2} Z`;
}

function labelPillPath(x: number, y: number, width: number) {
  const left = x - width / 2;
  const right = x + width / 2;
  return `M ${left + 12} ${y - 15} H ${right - 12} Q ${right} ${y - 15} ${right} ${y - 3} V ${y + 3} Q ${right} ${y + 15} ${right - 12} ${y + 15} H ${left + 12} Q ${left} ${y + 15} ${left} ${y + 3} V ${y - 3} Q ${left} ${y - 15} ${left + 12} ${y - 15} Z`;
}

export default function GraphCanvas({ data, selectedNodeId, competitorFocus, onNodeClick }: GraphCanvasProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const worldRef = useRef<SVGGElement>(null);
  const nodeElementRefs = useRef(new Map<string, SVGGElement>());
  const cheatSheetRef = useRef<SVGGElement>(null);
  const competitorRef = useRef<SVGGElement>(null);
  const hasInitialisedZoom = useRef(false);
  const zoomRef = useRef<ZoomBehavior<SVGSVGElement> | null>(null);
  const handledFocus = useRef(competitorFocus);
  const initialBoard = useMemo(() => createBoard(data), [data]);
  const [nodePositions, setNodePositions] = useState<Record<string, BoardPosition>>({});
  const [cheatSheetPosition, setCheatSheetPosition] = useState<BoardPosition>({ x: CHEAT_X, y: CHEAT_Y });
  const [competitorPosition, setCompetitorPosition] = useState<BoardPosition>({ x: COMPETITOR_X, y: COMPETITOR_Y });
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
  const summary = data.board_summary;
  const nodeTitles = new Map(data.nodes.map((node) => [node.id, cardTitle(node)]));
  const riskSteps = (summary.steps ?? []).map((step) => `${nodeTitles.get(step.target_node_id) ?? step.target_node_id}: ${step.concrete_action} Check: ${step.validation_metric} (${step.timeframe}).`);
  const playbookSections = [
    ...(riskSteps.length ? [{ title: 'FIX THESE RISKS FIRST', color: '#B91C1C', items: riskSteps }] : []),
    { title: 'NUMBERS TO TRACK', color: '#4F46E5', items: summary.core_kpis },
    { title: 'TARGETS TO TEST', color: '#A16207', items: summary.hard_data_metrics },
    { title: 'WHAT TO DO, STEP BY STEP', color: '#15803D', items: summary.tactical_execution },
  ].reduce<{ rows: { title: string; color: string; items: { index: number; lines: string[]; y: number }[]; headingY: number }[]; nextY: number }>((layout, section) => {
    const headingY = layout.nextY;
    const items = section.items.slice(0, 6).reduce<{ rows: { index: number; lines: string[]; y: number }[]; nextY: number }>((itemLayout, item, index) => {
      const lines = wrapText(item, 86, 4);
      return { rows: [...itemLayout.rows, { index, lines, y: itemLayout.nextY }], nextY: itemLayout.nextY + lines.length * 21 + 15 };
    }, { rows: [], nextY: headingY + 30 });
    return { rows: [...layout.rows, { title: section.title, color: section.color, items: items.rows, headingY }], nextY: items.nextY + 20 };
  }, { rows: [], nextY: 92 }).rows;
  const finalSection = playbookSections[playbookSections.length - 1];
  const finalItem = finalSection?.items[finalSection.items.length - 1];
  const playbookHeight = Math.max(CHEAT_MIN_HEIGHT, (finalItem?.y ?? 780) + (finalItem?.lines.length ?? 1) * 21 + 62);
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
    zoomRef.current = zoomBehavior;
    svgSelection.on('dblclick.zoom', null);
    if (!hasInitialisedZoom.current) {
      const { width, height } = svg.getBoundingClientRect();
      const initialScale = Math.max(0.24, Math.min(0.68, (width - 120) / CONTENT_WIDTH, (height - 120) / BOARD_HEIGHT));
      const initialTransform = zoomIdentity
        .translate((width - CONTENT_WIDTH * initialScale) / 2, (height - BOARD_HEIGHT * initialScale) / 2)
        .scale(initialScale);
      svgSelection.call(zoomBehavior.transform, initialTransform);
      hasInitialisedZoom.current = true;
    }
    return () => { svgSelection.on('.zoom', null); };
  }, [initialBoard.nodes.length]);

  // Move the view to the competitor analysis, wherever the founder has dragged it.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || !zoomRef.current || handledFocus.current === competitorFocus) return;
    handledFocus.current = competitorFocus;
    const { width, height } = svg.getBoundingClientRect();
    // Show the whole card when it stays readable; on a short screen keep the text readable and start at its top.
    const scale = Math.max(0.1, Math.min(1, (width - 48) / COMPETITOR_WIDTH, Math.max(0.8, (height - FOCUS_TOP - 24) / COMPETITOR_HEIGHT)));
    const target = zoomIdentity
      .translate((width - COMPETITOR_WIDTH * scale) / 2 - competitorPosition.x * scale, FOCUS_TOP - competitorPosition.y * scale)
      .scale(scale);
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    select(svg).transition().duration(reducedMotion ? 0 : 750).call(zoomRef.current.transform, target);
  }, [competitorFocus, competitorPosition]);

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
    bindDrag(competitorRef.current, competitorPosition, setCompetitorPosition);
  }, [board.nodes, cheatSheetPosition, competitorPosition]);

  return (
    <div className="relative h-screen w-full overflow-hidden bg-white">
      <svg ref={svgRef} aria-label="Prudex decision map canvas" className="h-screen w-full touch-none bg-white" width="100%" height="100%" role="application">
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
            const { path, sketchPath, labelX, labelY } = edgePath(link);
            const friction = isFrictionLink(link);
            const accent = link.color ?? (friction ? '#B91C1C' : '#111827');
            const isDanger = accent === '#B91C1C' || accent === '#E82034';
            const marker = accent === '#62d59c' || accent === '#15803D' ? 'url(#arrow-success)' : accent === '#a3a3a3' || accent === '#6B7280' ? 'url(#arrow-neutral)' : isDanger ? 'url(#arrow-danger)' : 'url(#arrow-light)';
            const label = shortText(link.relationship, 28);
            const labelWidth = Math.max(128, label.length * 8 + 34);
            return <g key={`${link.source.id}-${link.target.id}`}>
              <path d={sketchPath} fill="none" stroke={accent} strokeWidth="1" strokeLinecap="round" opacity="0.32" strokeDasharray="3 7" />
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
            const status = cardStatus(node);
            const style = STATUS_STYLES[status];
            const selected = node.id === selectedNodeId;
            const title = fitTitle(cardTitle(node));
            const textStartY = CARD_HEIGHT / 2 - ((title.lines.length - 1) * title.lineHeight) / 2 + 7;
            const consensus = status === 'RED' && (node.consensus_weight ?? 0) > 0 ? node.consensus_label || `Flagged by ${node.consensus_weight} voices` : '';
            const cardPath = organicCardPath(CARD_WIDTH, CARD_HEIGHT, node.id);
            return <g
              key={node.id}
              ref={(element) => { if (element) nodeElementRefs.current.set(node.id, element); else nodeElementRefs.current.delete(node.id); }}
              transform={`translate(${node.x} ${node.y})`}
              role="button"
              tabIndex={0}
              aria-pressed={selected}
              aria-label={`Open ${cardTitle(node)}`}
              style={{ cursor: 'grab' }}
              onClick={() => onNodeClick(node, 'node')}
              onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onNodeClick(node, 'node'); } }}
            >
              <path d={cardPath} fill={style.surface} stroke={style.border} strokeWidth={selected ? "3" : "1.5"} strokeLinejoin="round" filter="url(#card-shadow)" />
              <rect x="0" y="0" width="4" height={CARD_HEIGHT} rx="2" fill={style.accent} />
              <path d={`M 20 25 H ${CARD_WIDTH - 20}`} stroke={style.border} strokeOpacity="0.28" strokeWidth="1" />
              <text x={CARD_WIDTH / 2} y={textStartY} textAnchor="middle" fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize={title.fontSize} fontWeight="800" letterSpacing="-0.7">
                {title.lines.map((line, index) => <tspan key={`${line}-${index}`} x={CARD_WIDTH / 2} dy={index === 0 ? 0 : title.lineHeight}>{line}</tspan>)}
              </text>
              {consensus ? <text x={CARD_WIDTH - 22} y="18" textAnchor="end" fill={style.accent} fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="10" fontWeight="800" letterSpacing="1">{consensus.toUpperCase()}</text> : null}
              <text x="22" y={CARD_HEIGHT - 21} fill={style.accent} fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="10" fontWeight="800" letterSpacing="1.25">{cardKind(node).toUpperCase()}</text>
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
              aria-label={`Open ${node.persona_name}'s view on ${cardTitle(node)}`}
              style={{ cursor: 'pointer' }}
              onClick={() => onNodeClick(node, 'persona')}
              onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onNodeClick(node, 'persona'); } }}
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
            {playbookSections.map((section) => <g key={section.title}>
              <text x="30" y={section.headingY} fill="#6B7280" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="13" fontWeight="800" letterSpacing="1.35">{section.title}</text>
              {section.items.map(({ index, lines, y }) => <g key={`${section.title}-${index}`}>
                <circle cx="36" cy={y - 6} r="4" fill={section.color} />
                {lines.map((line, lineIndex) => <text key={`${line}-${lineIndex}`} x="52" y={y + lineIndex * 21} fill="#111827" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="16" fontWeight="600">{line}</text>)}
              </g>)}
            </g>)}
            <text x="30" y={playbookHeight - 26} fill="#9CA3AF" fontFamily="Inter, ui-sans-serif, system-ui, sans-serif" fontSize="12" fontWeight="700" letterSpacing="1.3">DRAG TO REPOSITION</text>
          </g>
          <g ref={competitorRef} transform={`translate(${competitorPosition.x} ${competitorPosition.y})`} style={{ cursor: 'grab' }}>
            <foreignObject width={COMPETITOR_WIDTH} height={COMPETITOR_HEIGHT} style={{ pointerEvents: 'auto' }}>
              <CompetitorForesight idea={savedBrief(data).concept} data={data.competitor_foresight} interviews={data.interviews ?? []} />
            </foreignObject>
          </g>
        </g>
      </svg>
    </div>
  );
}
