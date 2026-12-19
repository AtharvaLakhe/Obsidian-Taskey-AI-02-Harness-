/** Display label and tone for a desktop goal's state. */
const STATE_LABEL: Record<string, { label: string; tone: 'accent' | 'warning' | 'success' | 'error' | 'neutral' }> = {
  starting: { label: 'Starting', tone: 'accent' },
  running: { label: 'Running', tone: 'accent' },
  needs_confirmation: { label: 'Needs your answer', tone: 'warning' },
  needs_input: { label: 'Needs your update', tone: 'warning' },
  done: { label: 'Finished', tone: 'success' },
  stopped: { label: 'Stopped', tone: 'neutral' },
  failed: { label: 'Failed', tone: 'error' },
}

export function stateLabel(state: string) {
  return STATE_LABEL[state] ?? { label: state, tone: 'neutral' as const }
}

