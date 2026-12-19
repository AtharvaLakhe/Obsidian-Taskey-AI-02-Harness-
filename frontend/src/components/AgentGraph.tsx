import { useMemo } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import ReactFlow, { Background, BackgroundVariant, Controls, Handle, Position, type Edge, type Node } from 'reactflow'
import 'reactflow/dist/style.css'
import { X } from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { cx, timeOfDay } from '../lib/format'
import { SectionLabel, StatusDot } from './ui'
import type { AgentStatus } from '../types/contract'

type NodeData = { label: string; sub?: string; status: AgentStatus; at?: string | null }

function TaskeyNode({ data }: { data: NodeData }) {
  const { status } = data
  return (
    <div
      className={cx(
        'min-w-[180px] rounded-xl border px-3.5 py-3 transition-colors duration-500',
        status === 'running'
          ? 'border-accent/50 bg-accent/10 shadow-[0_0_0_1px_rgba(129,140,248,0.18),0_18px_40px_-26px_rgba(129,140,248,0.9)]'
          : status === 'completed'
            ? 'border-success/35 bg-success/[0.07]'
            : status === 'failed'
              ? 'border-error/45 bg-error/10'
              : status === 'waiting'
                ? 'border-warning/40 bg-warning/[0.07]'
                : 'border-line-strong bg-elevated/70',
      )}
    >
      <Handle type="target" position={Position.Left} />
      <div className="flex items-center gap-2">
        <StatusDot status={status} size={6} />
        <span
          className={cx(
            'text-[12.5px] font-medium uppercase tracking-[0.12em]',
            status === 'pending' ? 'text-muted/55' : 'text-text',
          )}
        >
          {data.label}
        </span>
      </div>
      {data.sub && <div className="mt-1 max-w-[190px] truncate text-[11px] text-muted/60">{data.sub}</div>}
      {data.at && <div className="tabnum mt-0.5 text-[10px] text-muted/35">{timeOfDay(data.at)}</div>}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

const nodeTypes = { taskey: TaskeyNode }

export function AgentGraph() {
  const open = useTaskey((s) => s.graphOpen)
  const setOpen = useTaskey((s) => s.setGraphOpen)
  const agents = useTaskey((s) => s.agents)
  const state = useTaskey((s) => s.state)
  const checkpoints = useTaskey((s) => s.checkpoints)
  const taskId = useTaskey((s) => s.taskId)

  const { nodes, edges } = useMemo(() => {
    const byId = Object.fromEntries(agents.map((a) => [a.id, a]))
    const st = (id: string): AgentStatus => byId[id]?.status ?? 'pending'

    const requestStatus: AgentStatus = taskId ? 'completed' : 'pending'
    const approvalStatus: AgentStatus =
      state === 'WAITING_FOR_APPROVAL'
        ? 'waiting'
        : ['PREPARING_CHECKOUT', 'WAITING_FOR_USER', 'CHECKOUT_READY'].includes(state)
          ? 'completed'
          : 'pending'
    const browserStatus: AgentStatus =
      state === 'PREPARING_CHECKOUT' ? 'running' : state === 'CHECKOUT_READY' ? 'completed' : 'pending'
    const checkoutStatus: AgentStatus = state === 'CHECKOUT_READY' ? 'completed' : 'pending'

    const n: Node<NodeData>[] = [
      { id: 'request', type: 'taskey', position: { x: 0, y: 190 }, data: { label: 'User Request', status: requestStatus, sub: taskId ? `task ${taskId}` : 'awaiting input' } },
      { id: 'orchestrator', type: 'taskey', position: { x: 230, y: 190 }, data: { label: 'Master Agent', status: st('orchestrator'), sub: byId.orchestrator?.current_task ?? 'Plans and sequences', at: byId.orchestrator?.started_at } },
      { id: 'research', type: 'taskey', position: { x: 470, y: 60 }, data: { label: 'Research', status: st('research'), sub: byId.research?.current_task ?? 'Provider listings', at: byId.research?.started_at } },
      { id: 'financial', type: 'taskey', position: { x: 470, y: 190 }, data: { label: 'Financial', status: st('financial'), sub: byId.financial?.current_task ?? 'True cost', at: byId.financial?.started_at } },
      { id: 'geographic', type: 'taskey', position: { x: 470, y: 320 }, data: { label: 'Geographic', status: st('geographic'), sub: byId.geographic?.current_task ?? 'Routes and distance', at: byId.geographic?.started_at } },
      { id: 'decision', type: 'taskey', position: { x: 715, y: 190 }, data: { label: 'Decision', status: st('decision'), sub: byId.decision?.current_task ?? 'Ranking', at: byId.decision?.started_at } },
      { id: 'verification', type: 'taskey', position: { x: 950, y: 190 }, data: { label: 'Verification', status: st('verification'), sub: byId.verification?.current_task ?? 'Live re-check', at: byId.verification?.started_at } },
      { id: 'approval', type: 'taskey', position: { x: 1185, y: 190 }, data: { label: 'User Approval', status: approvalStatus, sub: approvalStatus === 'waiting' ? 'Waiting on you' : 'Human gate' } },
      { id: 'browser', type: 'taskey', position: { x: 1420, y: 190 }, data: { label: 'Browser Execution', status: browserStatus, sub: 'Real provider page' } },
      { id: 'checkout', type: 'taskey', position: { x: 1655, y: 190 }, data: { label: 'Checkout Ready', status: checkoutStatus, sub: 'Stops before payment', at: checkpoints.find((c) => c.id === 'CP08')?.timestamp } },
    ]

    const link = (source: string, target: string, targetStatus: AgentStatus): Edge => {
      const active = targetStatus === 'running'
      const done = targetStatus === 'completed'
      return {
        id: `${source}-${target}`,
        source,
        target,
        animated: active,
        style: {
          stroke: active ? '#818CF8' : done ? 'rgba(52,211,153,0.5)' : 'rgba(248,250,252,0.12)',
          strokeWidth: active ? 1.8 : 1.2,
        },
      }
    }

    const e: Edge[] = [
      link('request', 'orchestrator', st('orchestrator')),
      link('orchestrator', 'research', st('research')),
      link('orchestrator', 'financial', st('financial')),
      link('orchestrator', 'geographic', st('geographic')),
      link('research', 'decision', st('decision')),
      link('financial', 'decision', st('decision')),
      link('geographic', 'decision', st('decision')),
      link('decision', 'verification', st('verification')),
      link('verification', 'approval', approvalStatus),
      link('approval', 'browser', browserStatus),
      link('browser', 'checkout', checkoutStatus),
    ]

    return { nodes: n, edges: e }
  }, [agents, state, taskId, checkpoints])

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.25 }}
          className="fixed inset-0 z-90 flex items-center justify-center bg-bg/80 p-6 backdrop-blur-md"
          onClick={() => setOpen(false)}
        >
          <motion.div
            initial={{ scale: 0.97, y: 14 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.97, y: 14 }}
            transition={{ duration: 0.3, ease: [0.3, 0, 0, 1] }}
            onClick={(e) => e.stopPropagation()}
            className="flex h-[80vh] w-full max-w-[1460px] flex-col overflow-hidden rounded-2xl border border-line-strong bg-surface/95 shadow-float"
          >
            <div className="flex items-center gap-3 border-b border-line px-5 py-3.5">
              <SectionLabel>Agent graph</SectionLabel>
              <span className="text-[10.5px] text-muted/45">
                Parallel work is drawn in parallel. Idle branches are never animated.
              </span>
              <button
                onClick={() => setOpen(false)}
                className="ml-auto flex h-7 w-7 items-center justify-center rounded-lg text-muted transition-colors hover:bg-white/[0.05] hover:text-text"
              >
                <X size={14} strokeWidth={2} />
              </button>
            </div>
            <div className="flex-1">
              <ReactFlow
                nodes={nodes}
                edges={edges}
                nodeTypes={nodeTypes}
                fitView
                fitViewOptions={{ padding: 0.08 }}
                proOptions={{ hideAttribution: false }}
                nodesDraggable={false}
                nodesConnectable={false}
                elementsSelectable={false}
                minZoom={0.3}
              >
                <Background variant={BackgroundVariant.Dots} gap={26} size={1} color="rgba(248,250,252,0.07)" />
                <Controls showInteractive={false} />
              </ReactFlow>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
