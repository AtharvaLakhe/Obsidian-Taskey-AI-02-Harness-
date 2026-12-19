import { FirstRun, KeySetup, needsSetup } from './components/KeySetup'
import { ProfileDialog } from './components/Profile'
import { CheckoutChip, CheckoutDialog } from './components/Checkout'
import { TripScreen } from './screens/TripScreen'
import { HarnessHome } from './screens/HarnessHome'
import { GoalScreen } from './screens/GoalScreen'
import { closeTrip, openGoal, openTrip, storedGoal, storedTrip, trackCheckout, useRuns } from './stores/useRuns'
import './automation.css'
import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Header, RecordedDataBanner } from './components/Header'
import { Footer } from './components/Footer'
import { AgentTray } from './components/AgentTray'
import { ApprovalWidget } from './components/ApprovalWidget'
import { AgentGraph } from './components/AgentGraph'
import { HotelMap } from './components/HotelMap'
import { HomeScreen } from './screens/HomeScreen'
import { ClarifyScreen } from './screens/ClarifyScreen'
import { WorkScreen } from './screens/WorkScreen'
import { ComparisonScreen } from './screens/ComparisonScreen'
import { CheckoutScreen } from './screens/CheckoutScreen'
import { useHealth } from './hooks/useTaskeyHooks'
import { useTaskey } from './stores/useTaskey'
import { api } from './services/api'
import { socket } from './services/socket'

const TASK_KEY = 'taskey.task_id'

export default function App() {
  const [library, setLibrary] = useState<'Saved' | 'Recent' | null>(null)
  const screen = useTaskey((s) => s.screen)
  const taskId = useTaskey((s) => s.taskId)
  const state = useTaskey((s) => s.state)
  const resumeTask = useTaskey((s) => s.resumeTask)
  const applySnapshot = useTaskey((s) => s.applySnapshot)
  const setScreen = useTaskey((s) => s.setScreen)
  const checkoutId = useTaskey((s) => s.checkout?.checkout_id ?? null)
  const tripId = useRuns((s) => s.tripId)
  const goalId = useRuns((s) => s.goalId)
  const setTrayOpen = useTaskey((s) => s.setTrayOpen)
  const trayOpen = useTaskey((s) => s.trayOpen)
  const reset = useTaskey((s) => s.reset)
  const noOptions = useTaskey((s) => s.state === 'WAITING_FOR_APPROVAL' && !s.hotels.length)

  const { retry, problem } = useHealth()

  // A reload must not lose a live run — the socket replays history for a known task.
  useEffect(() => {
    if (taskId) {
      try {
        sessionStorage.setItem(TASK_KEY, taskId)
      } catch {
        /* private mode */
      }
      return
    }
    let stored: string | null = null
    try {
      stored = sessionStorage.getItem(TASK_KEY)
    } catch {
      stored = null
    }
    if (!stored) return
    api
      .task(stored)
      .then((snap) => {
        resumeTask(snap.task_id, snap.state)
        applySnapshot(snap)
      })
      .catch(() => {
        try {
          sessionStorage.removeItem(TASK_KEY)
        } catch {
          /* ignore */
        }
      })
  }, [taskId, resumeTask, applySnapshot])

  // …and the same for a trip plan or a desktop goal, when no hotel task owns the screen.
  useEffect(() => {
    if (useTaskey.getState().taskId || useRuns.getState().tripId || useRuns.getState().goalId) return
    const goal = storedGoal()
    if (goal) {
      openGoal(goal)
      setScreen('goal')
      return
    }
    const stored = storedTrip()
    if (!stored) return
    openTrip(stored.id, stored.prefs)
    setScreen('trip')
  }, [setScreen])

  // Approving a hotel starts a real checkout run; follow it.
  useEffect(() => {
    if (checkoutId) trackCheckout(checkoutId, { open: false, label: 'Hotel stay' })
  }, [checkoutId])

  // Socket lifecycle follows the active task.
  useEffect(() => {
    if (!taskId) return
    socket.connect(taskId)
    return () => socket.disconnect()
  }, [taskId])

  // Reconcile against the authoritative snapshot on every state transition, and on a
  // slow heartbeat while a task is live — events carry deltas, the snapshot carries
  // the whole truth, and the two can arrive out of order.
  useEffect(() => {
    if (!taskId) return
    const pull = () =>
      api
        .task(taskId)
        .then((snap) => {
          if (useTaskey.getState().taskId === taskId) applySnapshot(snap)
        })
        .catch(() => undefined)
    void pull()
    if (state === 'CANCELLED' || state === 'FAILED' || state === 'CHECKOUT_READY') return
    const id = window.setInterval(pull, 4000)
    return () => window.clearInterval(id)
  }, [taskId, state, applySnapshot])

  // Global shortcut: the tray must be reachable from every screen.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'j') {
        e.preventDefault()
        setTrayOpen(!trayOpen)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [setTrayOpen, trayOpen])

  const [setup, setSetup] = useState(needsSetup)
  const health = useTaskey((s) => s.health)
  const connected = health?.olostep.configured
  const dataMode = useTaskey((s) => s.dataMode)
  if (setup && screen === 'home' && !taskId && !goalId && !tripId) {
    if (!health && !problem) return <main className="setup" role="status">Opening Taskey…</main>
    if (health) return <FirstRun onFinish={() => setSetup(false)} />
  }
  return (
    <>
      <ProfileDialog />
      <CheckoutDialog />
      <CheckoutChip />
      <div
        className={`taskey-field flex h-full flex-col overflow-hidden transition-[padding] duration-400 ease-[cubic-bezier(0.3,0,0,1)] ${
          trayOpen ? 'xl:pr-[440px]' : ''
        }`}
      >
        {problem && (
          <div className="service-warning" role="status">
            <span>{problem}</span>
            <button onClick={retry}>Retry now</button>
          </div>
        )}
        <RecordedDataBanner />
        <Header library={library} onLibrary={setLibrary} />

        <main className="relative flex min-h-0 flex-1 flex-col">
          {(state === 'CANCELLED' || state === 'FAILED' || state === 'CHECKOUT_READY' || noOptions) && (
            <button
              className="z-10 mx-auto mt-2 rounded-lg border border-line px-4 py-2 text-sm text-accent"
              onClick={() => {
                sessionStorage.removeItem(TASK_KEY)
                closeTrip()
                reset()
                // Hotel searches belong to the Travel skill — go back there.
                setScreen('travel')
              }}
            >
              Start new search
            </button>
          )}
          <AnimatePresence mode="wait">
            <motion.div
              key={screen}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.34, ease: [0.3, 0, 0, 1] }}
              className="flex min-h-0 flex-1 flex-col"
            >
              {(screen === 'home' || screen === 'desktop') && <HarnessHome />}
              {screen === 'travel' && (connected || dataMode === 'recorded'
                ? <HomeScreen library={library} onLibrary={setLibrary} />
                : <KeySetup retry={retry} problem={problem} />)}
              {screen === 'goal' && (goalId ? <GoalScreen /> : <HarnessHome />)}
              {screen === 'trip' && (tripId ? <TripScreen /> : <HomeScreen library={library} onLibrary={setLibrary} />)}
              {screen === 'clarify' && <ClarifyScreen />}
              {screen === 'work' && <WorkScreen />}
              {screen === 'compare' && <ComparisonScreen />}
              {screen === 'checkout' && <CheckoutScreen />}
            </motion.div>
          </AnimatePresence>
        </main>

        <ApprovalWidget />
        {screen !== 'home' && screen !== 'travel' && <Footer />}
      </div>

      <AgentTray />
      <AgentGraph />
      <HotelMap />
    </>
  )
}
