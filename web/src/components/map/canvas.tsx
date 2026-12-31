/**
 * The picture of a map: boxes for kinds of things, lines for how they link. Drawn with React Flow (MIT), loaded only
 * when the picture is opened. Boxes find their own place; a person presses one to change it, and draws a line from the
 * dot on one box to another to link them. Everything here can also be done from the list, which is there for a keyboard,
 * a screen reader and a phone.
 */
import "@xyflow/react/dist/style.css";
import {
  Background,
  BaseEdge,
  type Connection,
  Controls,
  type Edge,
  EdgeLabelRenderer,
  type EdgeProps,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from "@xyflow/react";
import { type CSSProperties, useEffect, useMemo } from "react";
import { cn } from "@/lib/cn";
import { type Box, draw, type Line, pathOf, WIDTH } from "./layout";
import type { Editing } from "./types";

type ThingNode = Node<{ box: Box; open: (kind: string) => void }, "thing">;

const dot = "size-3! border-2! border-card! bg-brand!";

function Thing({ data: { box, open } }: NodeProps<ThingNode>) {
  return (
    <div
      style={{ width: WIDTH, height: box.height }}
      className={cn(
        "overflow-hidden rounded-xl ring-1",
        box.own ? "bg-card shadow-sm ring-brand/45" : "bg-background ring-border",
      )}
    >
      <Handle type="target" position={Position.Left} className={dot} aria-hidden />
      <button
        type="button"
        onClick={() => open(box.key)}
        className="nodrag nopan block size-full rounded-xl px-3.5 py-2.5 text-start hover:bg-muted"
      >
        <span className="flex items-center gap-2">
          {box.own ? <span className="size-2 shrink-0 rounded-full bg-brand" aria-hidden /> : null}
          <span className="min-w-0 flex-1 truncate text-sm font-semibold">{box.title}</span>
        </span>
        <span className="block text-[12.5px] leading-[18px] text-muted-foreground">{box.sub}</span>
        {box.lines.length ? (
          <span className="mt-2 block border-t border-border pt-1.5 text-[13px]">
            {box.lines.map((l) => (
              <span key={l} className="block truncate leading-5 text-foreground/80">
                {l}
              </span>
            ))}
            {box.more ? <span className="block leading-5 text-muted-foreground">and {box.more} more</span> : null}
          </span>
        ) : null}
      </button>
      <Handle type="source" position={Position.Right} className={dot} aria-hidden />
    </div>
  );
}

type OwnEdge = Edge<{ line: Line; press: (id: string) => void }, "way">;

/** A line along the way the layout found for it, so it never runs behind a box. */
function Way({ id, data, style, markerStart, markerEnd, interactionWidth }: EdgeProps<OwnEdge>) {
  if (!data) return null;
  const { line, press } = data;
  return (
    <>
      <BaseEdge
        id={id}
        path={pathOf(line.way)}
        style={style}
        markerStart={markerStart}
        markerEnd={markerEnd}
        interactionWidth={interactionWidth}
      />
      {line.label ? (
        <EdgeLabelRenderer>
          <button
            type="button"
            tabIndex={-1}
            onClick={() => press(id)}
            style={{ transform: `translate(-50%, -50%) translate(${line.words.x}px,${line.words.y}px)` }}
            className="nodrag nopan pointer-events-auto absolute max-w-44 truncate rounded-md bg-card px-1.5 text-[12.5px] leading-6 font-medium hover:bg-accent"
          >
            {line.label}
          </button>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
}

const types = { thing: Thing };
const lines = { way: Way };
const look = {
  "--xy-background-color": "transparent",
  "--xy-edge-stroke": "var(--input)",
  "--xy-attribution-background-color": "transparent",
  "--xy-controls-button-background-color": "var(--card)",
  "--xy-controls-button-background-color-hover": "var(--background)",
  "--xy-controls-button-color": "var(--foreground)",
  "--xy-controls-button-color-hover": "var(--foreground)",
  "--xy-controls-button-border-color": "var(--border)",
  "--xy-connectionline-stroke": "var(--brand)",
  "--xy-connectionline-stroke-width": 2,
} as CSSProperties;

function Picture({ editing, onOpen, onLink, onLine }: Props) {
  const { nodes, edges } = useMemo(() => {
    const { boxes, lines } = draw(editing);
    const nodes: ThingNode[] = boxes.map((box) => ({
      id: box.key,
      type: "thing",
      position: { x: box.x, y: box.y },
      data: { box, open: onOpen },
      width: WIDTH,
      height: box.height,
    }));
    const at = new Map(boxes.map((b) => [b.key, b.x]));
    const edges: OwnEdge[] = lines.map((l) => {
      // Drawn from left to right whichever way it is kept, so no line doubles back round its own box.
      const flip = (at.get(l.from) ?? 0) > (at.get(l.to) ?? 0);
      return {
        id: l.id,
        type: "way" as const,
        data: { line: l, press: onLine },
        source: flip ? l.to : l.from,
        target: flip ? l.from : l.to,
        style: l.own ? { stroke: "var(--brand)", strokeWidth: 1.75 } : { strokeDasharray: "4 4" },
        [flip ? "markerStart" : "markerEnd"]: l.own
          ? { type: MarkerType.ArrowClosed, color: "var(--brand)", width: 16, height: 16 }
          : undefined,
        selectable: l.own,
        focusable: false,
        interactionWidth: l.own ? 24 : 0,
        className: l.own ? "cursor-pointer" : undefined,
      };
    });
    return { nodes, edges };
  }, [editing, onOpen, onLine]);
  const flow = useReactFlow();
  const drawn = nodes.map((n) => n.id).join();
  // biome-ignore lint/correctness/useExhaustiveDependencies: fits again when a box comes or goes, not at every change
  useEffect(() => {
    const t = setTimeout(() => flow.fitView({ padding: "28px", maxZoom: 1, duration: 200 }), 60);
    return () => clearTimeout(t);
  }, [drawn]);
  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={types}
      edgeTypes={lines}
      onConnect={(c: Connection) => c.source !== c.target && onLink(c.source, c.target)}
      onEdgeClick={(_, edge) => onLine(edge.id)}
      nodesDraggable={false}
      nodesFocusable={false}
      edgesFocusable={false}
      deleteKeyCode={null}
      connectionRadius={36}
      minZoom={0.25}
      maxZoom={1.5}
      fitView
      fitViewOptions={{ padding: "28px", maxZoom: 1 }}
      // The page itself scrolls under the wheel; zooming is on the buttons, or with Ctrl or Cmd held down.
      zoomOnScroll={false}
      preventScrolling={false}
      style={look}
      className="[&_[class*=attribution]_a]:inline-flex [&_[class*=attribution]_a]:min-h-6 [&_[class*=attribution]_a]:items-center"
    >
      <Background color="var(--border)" gap={20} />
      <Controls showInteractive={false} position="bottom-left" />
    </ReactFlow>
  );
}

interface Props {
  editing: Editing;
  /** A box was pressed. */
  onOpen: (kind: string) => void;
  /** A line was drawn from one box to another. */
  onLink: (from: string, to: string) => void;
  /** An own link was pressed. */
  onLine: (id: string) => void;
}

export default function MapCanvas(props: Props) {
  return (
    <ReactFlowProvider>
      <Picture {...props} />
    </ReactFlowProvider>
  );
}
