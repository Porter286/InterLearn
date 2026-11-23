import {
  Background, BaseEdge, Controls, Handle, MarkerType, Position, ReactFlow, useNodesState,
  type Edge, type EdgeProps, type FitViewOptions, type Node, type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useMemo, useSyncExternalStore } from 'react'
import type { CourseGraph, GraphEdge, GraphTopic, RelationType } from '../api'

const RELATIONS = {
  PREREQUISITE_OF: { label: 'Prerequisite for', color: '#6945be', className: 'prerequisite' },
  PART_OF: { label: 'Part of', color: '#235e9d', className: 'part-of' },
  RELATED_TO: { label: 'Related to', color: '#536485', className: 'related' },
} satisfies Record<RelationType, { label: string; color: string; className: string }>

export function relationLabel(type: RelationType) {
  return RELATIONS[type].label
}

type KnowledgeNode = Node<{ topic: GraphTopic; external: boolean }, 'knowledge'>
type KnowledgeEdge = Edge<{ bend: number }, 'smoothstep' | 'parallel'>
const fitOptions: FitViewOptions = { padding: '9%', maxZoom: 1.15 }

function TopicNode({ data }: NodeProps<KnowledgeNode>) {
  return (
    <div className={`knowledge-node ${data.external ? 'knowledge-node-external' : ''}`}>
      <span>{data.topic.course_code}</span>
      <strong title={data.topic.title}>{data.topic.title}</strong>
      <Handle type="target" id="left-in" position={Position.Left} isConnectable={false} />
      <Handle type="source" id="right-out" position={Position.Right} isConnectable={false} />
      <Handle type="target" id="right-in" position={Position.Right} isConnectable={false} />
      <Handle type="source" id="left-out" position={Position.Left} isConnectable={false} />
      <Handle type="target" id="top-in" position={Position.Top} isConnectable={false} />
      <Handle type="source" id="bottom-out" position={Position.Bottom} isConnectable={false} />
      <Handle type="source" id="top-out" position={Position.Top} isConnectable={false} />
      <Handle type="target" id="bottom-in" position={Position.Bottom} isConnectable={false} />
    </div>
  )
}

const nodeTypes = { knowledge: TopicNode }

function ParallelEdge({ id, sourceX, sourceY, targetX, targetY, data, style, markerEnd, label,
  labelStyle, labelBgStyle, interactionWidth }: EdgeProps<KnowledgeEdge>) {
  const dx = targetX - sourceX
  const dy = targetY - sourceY
  const length = Math.hypot(dx, dy) || 1
  const bend = data?.bend ?? 0
  const offsetX = -dy / length * bend
  const offsetY = dx / length * bend
  const path = `M ${sourceX},${sourceY} C ${sourceX + dx / 3 + offsetX},${sourceY + dy / 3 + offsetY}
    ${targetX - dx / 3 + offsetX},${targetY - dy / 3 + offsetY} ${targetX},${targetY}`
  return <BaseEdge id={id} path={path} style={style} markerEnd={markerEnd} label={label}
    labelX={(sourceX + targetX) / 2 + offsetX * .75} labelY={(sourceY + targetY) / 2 + offsetY * .75}
    labelStyle={labelStyle} labelBgStyle={labelBgStyle} interactionWidth={interactionWidth} />
}

const edgeTypes = { parallel: ParallelEdge }

function layout(graph: CourseGraph, compact: boolean): KnowledgeNode[] {
  const local = graph.nodes.filter(node => node.course_code === graph.course.code)
  const localIds = new Set(local.map(node => node.id))
  const external = graph.nodes.filter(node => !localIds.has(node.id))
  const nodeAt = (topic: GraphTopic, position: { x: number; y: number }): KnowledgeNode => ({
    id: String(topic.id), type: 'knowledge', position,
    data: { topic, external: !localIds.has(topic.id) }, ariaLabel: `${topic.title}, ${topic.course_code}`,
  })
  if (compact) return [...local, ...external].map((topic, index) =>
    nodeAt(topic, { x: (index % 2) * 198, y: Math.floor(index / 2) * 114 }))

  const ranks = new Map(local.map(node => [node.id, 0]))
  const targets = new Map<number, number[]>()
  const incoming = new Map(local.map(node => [node.id, 0]))
  for (const edge of graph.edges) {
    const { source_topic_id: from, target_topic_id: to } = edge
    if (edge.relation_type !== 'PREREQUISITE_OF' || !localIds.has(from) || !localIds.has(to)) continue
    targets.set(from, [...(targets.get(from) ?? []), to])
    incoming.set(to, (incoming.get(to) ?? 0) + 1)
  }
  const queue = local.filter(node => incoming.get(node.id) === 0).map(node => node.id)
  for (let i = 0; i < queue.length; i++) {
    const from = queue[i]
    for (const to of targets.get(from) ?? []) {
      ranks.set(to, Math.max(ranks.get(to) ?? 0, (ranks.get(from) ?? 0) + 1))
      const count = (incoming.get(to) ?? 0) - 1
      incoming.set(to, count)
      if (count === 0) queue.push(to)
    }
  }

  const maxRank = Math.max(0, ...ranks.values())
  const rows = new Map<number, number>()
  const localNodes = local.map(topic => {
    const column = (ranks.get(topic.id) ?? 0) % 4
    const row = rows.get(column) ?? 0
    rows.set(column, row + 1)
    return nodeAt(topic, { x: column * 303, y: row * 121 })
  })

  const localRows = new Map(localNodes.map(node => [node.data.topic.id, node.position.y / 121]))
  const preferredRows = new Map<number, number>()
  for (const edge of graph.edges) {
    const { source_topic_id: source, target_topic_id: target } = edge
    if (localIds.has(source) && !localIds.has(target)) preferredRows.set(target, localRows.get(source) ?? 0)
    if (localIds.has(target) && !localIds.has(source)) preferredRows.set(source, localRows.get(target) ?? 0)
  }
  const externalRows = new Set<number>()
  const externalNodes = external.map(topic => {
    let row = preferredRows.get(topic.id) ?? 0
    while (externalRows.has(row)) row++
    externalRows.add(row)
    return nodeAt(topic, { x: Math.min(maxRank + 1, 4) * 303, y: row * 121 })
  })
  return [...localNodes, ...externalNodes]
}

function toCanvasEdge(edge: GraphEdge, nodes: Map<number, KnowledgeNode>, selected: boolean, bend: number): KnowledgeEdge {
  const source = nodes.get(edge.source_topic_id)!
  const target = nodes.get(edge.target_topic_id)!
  const crossCourse = source.data.topic.course_code !== target.data.topic.course_code
  const directed = edge.relation_type !== 'RELATED_TO'
  const relation = RELATIONS[edge.relation_type]
  const color = crossCourse ? '#14736a' : relation.color
  const dx = target.position.x - source.position.x
  const dy = target.position.y - source.position.y
  const vertical = Math.abs(dx) < 110
  const sourceHandle = vertical ? (dy >= 0 ? 'bottom-out' : 'top-out') : (dx > 0 ? 'right-out' : 'left-out')
  const targetHandle = vertical ? (dy >= 0 ? 'top-in' : 'bottom-in') : (dx > 0 ? 'left-in' : 'right-in')
  return {
    id: String(edge.id), source: source.id, target: target.id, sourceHandle, targetHandle,
    type: bend ? 'parallel' : 'smoothstep', data: { bend }, selected,
    style: { stroke: color, strokeWidth: selected ? 3.6 : 2, strokeDasharray: crossCourse ? '7 5' : undefined },
    markerEnd: directed ? { type: MarkerType.ArrowClosed, color, width: 18, height: 18 } : undefined,
    label: crossCourse ? 'Cross-course' : undefined,
    labelStyle: { fill: color, fontSize: 13, fontWeight: 700 },
    labelBgStyle: { fill: '#fff', fillOpacity: .96 },
    ariaLabel: `${source.data.topic.title} · ${relation.label} · ${target.data.topic.title}`,
    interactionWidth: 24,
  }
}

function edgeBends(edges: GraphEdge[]) {
  const pairs = new Map<string, GraphEdge[]>()
  for (const edge of edges) {
    const [first, second] = [edge.source_topic_id, edge.target_topic_id].sort((a, b) => a - b)
    const key = `${first}/${second}`
    pairs.set(key, [...(pairs.get(key) ?? []), edge])
  }
  const bends = new Map<number, number>()
  for (const group of pairs.values()) {
    group.forEach((edge, index) => {
      const orientation = edge.source_topic_id < edge.target_topic_id ? 1 : -1
      bends.set(edge.id, (index - (group.length - 1) / 2) * 44 * orientation)
    })
  }
  return bends
}

export function GraphLegend() {
  return (
    <ul className="graph-legend" aria-label="Graph legend">
      <li><span className="legend-node" /> Current course</li>
      <li><span className="legend-node external" /> Linked course</li>
      {Object.values(RELATIONS).map(relation => (
        <li key={relation.className}><span className={`legend-edge ${relation.className}`} />{relation.label}</li>
      ))}
      <li><span className="legend-edge cross" />Cross-course</li>
    </ul>
  )
}

interface CanvasProps {
  graph: CourseGraph
  topicId?: number
  edgeId?: number
  onTopic: (id: number) => void
  onEdge: (id: number) => void
}

const compactQuery = '(max-width: 42rem)'
function subscribeToCompactLayout(callback: () => void) {
  const query = window.matchMedia(compactQuery)
  query.addEventListener('change', callback)
  return () => query.removeEventListener('change', callback)
}

export function GraphCanvas(props: CanvasProps) {
  const compact = useSyncExternalStore(subscribeToCompactLayout, () => window.matchMedia(compactQuery).matches)
  return <FlowViewport key={compact ? 'compact' : 'wide'} {...props} compact={compact} />
}

function FlowViewport({ graph, topicId, edgeId, onTopic, onEdge, compact }: CanvasProps & { compact: boolean }) {
  const positions = useMemo(() => layout(graph, compact), [graph, compact])
  const [nodes, , onNodesChange] = useNodesState(positions)
  const bends = useMemo(() => edgeBends(graph.edges), [graph.edges])
  const edges = useMemo(() => {
    const byId = new Map(nodes.map(node => [node.data.topic.id, node]))
    return graph.edges.map(edge => toCanvasEdge(edge, byId, edge.id === edgeId, bends.get(edge.id) ?? 0))
  }, [graph.edges, nodes, edgeId, bends])
  return (
    <div className={`network-canvas ${compact ? 'compact-network' : ''}`}
      aria-label="Interactive knowledge network" onKeyDownCapture={event => {
      if ((event.key !== 'Enter' && event.key !== ' ') || !(event.target instanceof Element)) return
      const element = event.target.closest('.react-flow__node, .react-flow__edge')
      const id = element?.getAttribute('data-id')
      if (!element || !id) return
      event.preventDefault()
      if (element.classList.contains('react-flow__node')) onTopic(Number(id))
      else onEdge(Number(id))
    }}>
      <ReactFlow<KnowledgeNode, KnowledgeEdge>
        nodes={nodes.map(node => ({ ...node, selected: node.data.topic.id === topicId }))}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onNodeClick={(_event, node) => onTopic(Number(node.id))}
        onEdgeClick={(_event, edge) => onEdge(Number(edge.id))}
        fitView fitViewOptions={fitOptions}
        minZoom={.2} maxZoom={2.2}
        nodesConnectable={false} edgesReconnectable={false} deleteKeyCode={null}
        zoomOnScroll={false}
      >
        <Background gap={19} color="#d4d9e8" />
        <Controls showInteractive={false} fitViewOptions={fitOptions} />
      </ReactFlow>
    </div>
  )
}
