'use client';

import ForceGraph2D, { ForceGraphMethods } from 'react-force-graph-2d';
import * as d3 from 'd3-force';
import { useEffect, useMemo, useRef, useState } from 'react';
import { GraphData as PrudexGraphData } from '@/lib/storage';

interface GraphCanvasProps {
  data: PrudexGraphData;
  selectedNodeId?: string;
  onNodeClick: (node: PrudexGraphData['nodes'][number]) => void;
}

type CanvasNode = PrudexGraphData['nodes'][number] & {
  level: number;
  x?: number;
  y?: number;
  fx?: number;
  fy?: number;
  radius: number;
  fill: string;
  border: string;
  isRoot: boolean;
};

type CanvasLink = {
  source: CanvasNode;
  target: CanvasNode;
  relationship: string;
};

const TYPE_STYLES: Record<string, { fill: string; border: string }> = {
  concept: { fill: '#f1edff', border: '#765dd3' },
  market: { fill: '#fff3df', border: '#d49137' },
  customer_insight: { fill: '#fff0f1', border: '#d66a75' },
  competitor: { fill: '#eef5ff', border: '#5c8ed8' },
  risk: { fill: '#fff0f0', border: '#cf666c' },
  bottleneck: { fill: '#fff0f0', border: '#c65f66' },
  cost: { fill: '#edf5ff', border: '#5d91d8' },
  opportunity: { fill: '#ecf9f1', border: '#4ba77b' },
  projection: { fill: '#eef5ff', border: '#638fce' },
};
const FALLBACK_STYLE = { fill: '#f0f5f7', border: '#718390' };
const R = 50;
const LEVEL_GAP = 300;
const LEAF_VERTICAL_GAP = 270;
const MAX_LABEL_LINES = 4;
const TYPE_FALLBACK_LEVEL: Record<string, number> = {
  concept: 1,
  market: 2,
  customer_insight: 2,
  competitor: 3,
  risk: 3,
  bottleneck: 3,
  cost: 3,
  opportunity: 4,
  projection: 4,
};

function roundedRect(ctx: CanvasRenderingContext2D, x: number, y: number, width: number, height: number, radius: number) {
  const corner = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + corner, y);
  ctx.arcTo(x + width, y, x + width, y + height, corner);
  ctx.arcTo(x + width, y + height, x, y + height, corner);
  ctx.arcTo(x, y + height, x, y, corner);
  ctx.arcTo(x, y, x + width, y, corner);
  ctx.closePath();
}

function graphLevel(node: PrudexGraphData['nodes'][number], rootId: string) {
  const explicitLevel = Number(node.level);
  if (explicitLevel >= 1 && explicitLevel <= 4) return explicitLevel;
  return node.id === rootId ? 1 : TYPE_FALLBACK_LEVEL[node.type.toLowerCase()] ?? 3;
}

function makeGraphData(data: PrudexGraphData): { nodes: CanvasNode[]; links: CanvasLink[] } {
  const root = data.nodes.find((node) => Number(node.level) === 1) ?? data.nodes.find((node) => node.type.toLowerCase() === 'concept') ?? data.nodes[0];
  if (!root) return { nodes: [], links: [] };
  const nonRootNodes = data.nodes.filter((node) => node.id !== root.id);
  // A legacy or non-compliant response can mark every point as level two.
  // Repair it client-side so one bad response never produces a hub-and-spoke.
  const needsHierarchyRepair = nonRootNodes.length >= 18 && nonRootNodes.every((node) => graphLevel(node, root.id) === 2);
  const nonRootIndex = new Map(nonRootNodes.map((node, index) => [node.id, index]));

  const nodes: CanvasNode[] = data.nodes.map((node) => {
    const isRoot = node.id === root.id;
    const order = nonRootIndex.get(node.id) ?? 0;
    const level = isRoot ? 1 : needsHierarchyRepair ? order < 6 ? 2 : order < 18 ? 3 : 4 : graphLevel(node, root.id);
    const style = TYPE_STYLES[node.type.toLowerCase()] ?? FALLBACK_STYLE;

    return {
      ...node,
      level,
      // A consistent, large circle makes the map scannable and reserves a
      // predictable text area for every business point.
      radius: R,
      ...style,
      isRoot,
    };
  });

  const nodesById = new Map(nodes.map((node) => [node.id, node]));
  const linkedTargets = new Set<string>();
  const links: CanvasLink[] = [];

  // Trust only parent -> direct-child links. The backend emits this tree, but
  // this guard also repairs an older saved session instead of allowing a web.
  if (!needsHierarchyRepair) {
    data.edges.forEach((edge) => {
      const source = nodesById.get(String(edge.source));
      const target = nodesById.get(String(edge.target));
      if (!source || !target || source.level + 1 !== target.level || linkedTargets.has(target.id)) return;
      linkedTargets.add(target.id);
      links.push({ source, target, relationship: edge.relationship });
    });
  }

  if (needsHierarchyRepair) {
    const levelTwo = nodes.filter((node) => node.level === 2);
    const levelThree = nodes.filter((node) => node.level === 3);
    const levelFour = nodes.filter((node) => node.level === 4);
    levelTwo.forEach((node) => links.push({ source: nodesById.get(root.id)!, target: node, relationship: 'frames pillar' }));
    levelThree.forEach((node, index) => links.push({ source: levelTwo[Math.floor(index / 2) % levelTwo.length], target: node, relationship: 'includes component' }));
    levelFour.forEach((node, index) => {
      const parentIndex = index < levelTwo.length ? index * 2 : index % levelThree.length;
      links.push({ source: levelThree[parentIndex % levelThree.length], target: node, relationship: 'reveals metric' });
    });
  }

  nodes.filter((node) => !node.isRoot && !linkedTargets.has(node.id)).forEach((node) => {
    const parent = nodes.find((candidate) => candidate.level === node.level - 1) ?? nodesById.get(root.id)!;
    linkedTargets.add(node.id);
    links.push({ source: parent, target: node, relationship: node.level === 2 ? 'frames pillar' : node.level === 3 ? 'includes component' : 'reveals metric' });
  });

  const childrenById = new Map<string, CanvasNode[]>();
  links.forEach((link) => childrenById.set(link.source.id, [...(childrenById.get(link.source.id) ?? []), link.target]));
  const treeY = new Map<string, number>();
  const visited = new Set<string>();
  let nextLeafY = 0;
  const leafGap = LEAF_VERTICAL_GAP;
  const placeNode = (node: CanvasNode): number => {
    if (visited.has(node.id)) return treeY.get(node.id) ?? 0;
    visited.add(node.id);
    const children = childrenById.get(node.id) ?? [];
    if (!children.length) {
      const y = nextLeafY * leafGap;
      nextLeafY += 1;
      treeY.set(node.id, y);
      return y;
    }
    const childYs = children.map(placeNode);
    const y = childYs.reduce((sum, childY) => sum + childY, 0) / childYs.length;
    treeY.set(node.id, y);
    return y;
  };

  const rootY = placeNode(nodesById.get(root.id)!);
  nodes.filter((node) => !visited.has(node.id)).forEach(placeNode);
  nodes.forEach((node) => {
    // The tree's leaf positions become horizontal sibling positions, while
    // hierarchy levels advance down the whiteboard.
    node.x = (treeY.get(node.id) ?? 0) - rootY;
    node.y = (node.level - 1) * LEVEL_GAP;
    node.fx = node.x;
    node.fy = node.y;
  });

  return { nodes, links };
}

function nodeEdge(from: CanvasNode, to: CanvasNode) {
  const dx = (to.x ?? 0) - (from.x ?? 0);
  const dy = (to.y ?? 0) - (from.y ?? 0);
  const distance = Math.max(1, Math.hypot(dx, dy));
  return {
    x: (from.x ?? 0) + (dx / distance) * from.radius,
    y: (from.y ?? 0) + (dy / distance) * from.radius,
  };
}

function drawArrow(ctx: CanvasRenderingContext2D, start: { x: number; y: number }, end: { x: number; y: number }, globalScale: number) {
  const angle = Math.atan2(end.y - start.y, end.x - start.x);
  const size = 8 / globalScale;
  ctx.beginPath();
  ctx.moveTo(end.x, end.y);
  ctx.lineTo(end.x - size * Math.cos(angle - Math.PI / 6), end.y - size * Math.sin(angle - Math.PI / 6));
  ctx.lineTo(end.x - size * Math.cos(angle + Math.PI / 6), end.y - size * Math.sin(angle + Math.PI / 6));
  ctx.closePath();
  ctx.fill();
}

export default function GraphCanvas({ data, selectedNodeId, onNodeClick }: GraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods<CanvasNode, CanvasLink> | undefined>(undefined);
  const hasFittedInitialLayout = useRef(false);
  const [size, setSize] = useState({ width: 1, height: 1 });
  const graphData = useMemo(() => makeGraphData(data), [data]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const updateSize = () => setSize({ width: element.clientWidth, height: element.clientHeight });
    updateSize();
    const observer = new ResizeObserver(updateSize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;

    hasFittedInitialLayout.current = false;
    // Initial coordinates are deterministic tree positions. These forces are
    // defensive only; fixed x/y pins stop them from creating rubber-band motion.
    const charge = graph.d3Force('charge') as d3.ForceManyBody<CanvasNode> | undefined;
    const link = graph.d3Force('link') as d3.ForceLink<CanvasNode, CanvasLink> | undefined;
    charge?.strength(-3000);
    link?.distance(250);
    graph.d3Force('collide', d3.forceCollide<CanvasNode>().radius((node) => node.radius + 76).strength(1));
    graph.d3ReheatSimulation();
  }, [graphData]);

  return (
    <div ref={containerRef} className="relative h-full min-h-[75vh] w-full overflow-hidden bg-[#fffefd] bg-[radial-gradient(#e9e2d9_1px,transparent_1px)] [background-size:22px_22px]">
      <ForceGraph2D<CanvasNode, CanvasLink>
        ref={graphRef}
        graphData={graphData}
        width={size.width}
        height={size.height}
        backgroundColor="rgba(255, 254, 253, 0)"
        dagMode="td"
        dagLevelDistance={LEVEL_GAP}
        nodeCanvasObjectMode={() => 'replace'}
        nodeCanvasObject={(node, ctx, globalScale) => {
          const x = node.x ?? 0;
          const y = node.y ?? 0;
          const radius = node.radius;
          const selected = node.id === selectedNodeId;
          const metric = node.metric || 'Metric to validate';

          ctx.save();
          // Set the exact font before measuring. Canvas measurements are only
          // reliable when they use the same font as the final draw call.
          ctx.font = '10px Sans-Serif';

          const getLines = (label: string, canvasCtx: CanvasRenderingContext2D, maxWidth: number) => {
            const words = label.trim().split(/\s+/).filter(Boolean);
            const lines: string[] = [];
            let currentLine = '';

            for (const word of words) {
              const testLine = currentLine ? `${currentLine} ${word}` : word;

              if (canvasCtx.measureText(testLine).width <= maxWidth || !currentLine) {
                currentLine = testLine;
                continue;
              }

              lines.push(currentLine);
              // Reaching a fifth line is the only case where we abbreviate.
              if (lines.length === MAX_LABEL_LINES) return [...lines.slice(0, MAX_LABEL_LINES - 1), '...'];
              currentLine = word;
            }

            if (currentLine) lines.push(currentLine);
            if (!lines.length) return ['Untitled point'];
            return lines.length > MAX_LABEL_LINES
              ? [...lines.slice(0, MAX_LABEL_LINES - 1), '...']
              : lines;
          };
          if (selected) {
            ctx.beginPath();
            ctx.arc(x, y, radius + 8 / globalScale, 0, 2 * Math.PI);
            ctx.fillStyle = `${node.border}20`;
            ctx.fill();
          }
          ctx.beginPath();
          ctx.arc(x, y, radius, 0, 2 * Math.PI);
          ctx.fillStyle = node.fill;
          ctx.fill();
          ctx.lineWidth = 1.5 / globalScale;
          ctx.strokeStyle = node.border;
          ctx.stroke();

          ctx.fillStyle = '#202938';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          const lineHeight = 13;
          const lines = getLines(node.label, ctx, R * 1.7);
          const totalTextHeight = lines.length * lineHeight;
          const startY = y - totalTextHeight / 2 + lineHeight / 2;
          lines.forEach((line, index) => ctx.fillText(line, x, startY + index * lineHeight));

          // Each point carries its evidence or benchmark in a compact badge,
          // so the map is useful before the user opens the detail drawer.
          const metricFont = 9 / globalScale;
          const metricHeight = 20 / globalScale;
          const metricY = y + radius + 15 / globalScale;
          ctx.font = `600 ${metricFont}px Inter, ui-sans-serif, system-ui, sans-serif`;
          const metricWidth = ctx.measureText(metric).width + 10 / globalScale;
          roundedRect(ctx, x - metricWidth / 2, metricY - metricHeight / 2, metricWidth, metricHeight, 10 / globalScale);
          ctx.fillStyle = 'rgba(255, 255, 255, 0.96)';
          ctx.fill();
          ctx.lineWidth = 1 / globalScale;
          ctx.strokeStyle = node.border;
          ctx.stroke();
          ctx.fillStyle = '#334155';
          ctx.fillText(metric, x, metricY + 0.5 / globalScale);
          ctx.restore();
        }}
        nodePointerAreaPaint={(node, color, ctx) => {
          ctx.beginPath();
          ctx.arc(node.x ?? 0, node.y ?? 0, node.radius, 0, 2 * Math.PI);
          ctx.fillStyle = color;
          ctx.fill();
        }}
        linkColor={() => 'rgba(0, 0, 0, 0)'}
        linkWidth={0}
        linkCanvasObjectMode={() => 'after'}
        linkCanvasObject={(link, ctx, globalScale) => {
          const start = nodeEdge(link.source, link.target);
          const end = nodeEdge(link.target, link.source);
          const midpoint = { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 };
          const label = (link.relationship || 'relates to').slice(0, 24);
          const labelFont = 10 / globalScale;
          const labelHeight = 22 / globalScale;

          ctx.save();
          ctx.strokeStyle = '#52657b';
          ctx.fillStyle = '#52657b';
          ctx.lineWidth = 1.35 / globalScale;
          ctx.beginPath();
          ctx.moveTo(start.x, start.y);
          ctx.lineTo(end.x, end.y);
          ctx.stroke();
          drawArrow(ctx, start, end, globalScale);

          ctx.font = `500 ${labelFont}px Inter, ui-sans-serif, system-ui, sans-serif`;
          const labelWidth = Math.max(68 / globalScale, ctx.measureText(label).width + 20 / globalScale);
          roundedRect(ctx, midpoint.x - labelWidth / 2, midpoint.y - labelHeight / 2, labelWidth, labelHeight, 11 / globalScale);
          ctx.fillStyle = 'rgba(255, 255, 255, 0.98)';
          ctx.fill();
          ctx.lineWidth = 1 / globalScale;
          ctx.strokeStyle = '#aeb9c6';
          ctx.stroke();
          ctx.fillStyle = '#3d4d60';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(label, midpoint.x, midpoint.y + 0.5 / globalScale);
          ctx.restore();
        }}
        enableNodeDrag={true}
        enablePanInteraction={true}
        enableZoomInteraction={true}
        minZoom={0.25}
        maxZoom={2.25}
        warmupTicks={0}
        cooldownTicks={1}
        d3VelocityDecay={0.9}
        onNodeClick={(node) => onNodeClick(node)}
        onNodeDragEnd={(node) => {
          node.fx = node.x;
          node.fy = node.y;
        }}
        onEngineStop={() => {
          if (!hasFittedInitialLayout.current) {
            hasFittedInitialLayout.current = true;
            const root = graphData.nodes.find((node) => node.isRoot);
            window.setTimeout(() => {
              // Begin slightly below the root in world-space. That places the
              // first node at top centre with a close, readable zoom level.
              graphRef.current?.centerAt(root?.x ?? 0, (root?.y ?? 0) + 125, 0);
              graphRef.current?.zoom(1.8, 350);
            }, 120);
          }
        }}
      />
      <div className="pointer-events-none absolute bottom-5 right-6 rounded-full border border-[#e9e3da] bg-white/90 px-3 py-2 font-mono text-[9px] tracking-[0.14em] text-[#837a6f]">
        SELECT A CIRCLE TO EXPLORE
      </div>
    </div>
  );
}
