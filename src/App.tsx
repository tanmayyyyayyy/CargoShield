import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  Bell,
  Check,
  ChevronDown,
  Clock3,
  Download,
  MapPin,
  Menu,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Thermometer,
  Truck,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react'
import { EvidenceView, type EvalReport, type TopicStatsResponse } from './components/EvidenceView'
import { LeafletCorridorMap } from './components/LeafletCorridorMap'

type Status = 'SAFE' | 'AT RISK' | 'ACTION REQUIRED' | 'LOW CONFIDENCE'

type Shipment = {
  id: string
  name: string
  cargo_class: string
  drop_id?: string
  value_inr: number
  status: Status
  budget_pct: number
  ttl_min: number | null
  ttl_band_min: number[] | null
  eta_min: number
  p_arrival_after_loss: number
  confidence: string
}

type Plan = {
  name: string
  action?: string
  drops: string[]
  modeled_objective_inr: number
  current: boolean
  recommended: boolean
}

type Decision = {
  vehicle_id?: string
  scenario: string
  scenario_label: string
  generated_at: string
  mode: string
  banner: string
  params_version: string
  processing_ms?: number
  vehicle: {
    id: string
    route: string
    lat?: number
    lon?: number
    speed_kmph?: number
    reefer_power_pct?: number
    door_open?: boolean
    cargo_temp_c?: number
    next_stop: string
    eta_min: number
  }
  recommendation: {
    action: string
    text: string
    shipment_id: string
    reason: string
    current_objective_inr: number
    best_objective_inr: number
    avoidable_loss_inr: number
  }
  consignments: Shipment[]
  cause: {
    label: string
    scores: Record<string, number>
    signals: string[]
  }
  plans: Plan[]
  timeline: {
    minute: number
    temperature_c: number
    budget_pct: number
    eta_min: number
    low: number
    high: number
    projected?: boolean
  }[]
  evidence: {
    sample_count: number
    stale_after_sec: number
    last_event_sec: number
    watermark_dropped_count?: number
    source: string
  }
  fleet_join?: {
    joined_vehicles_count: number
    needs_relief: boolean
    selected_target: {
      target_type: string
      target_id: string
      target_label: string
      lat: number
      lon: number
      distance_km: number
      intercept_eta_min: number
      feasible_before_ttl: boolean
    } | null
    healthy_siblings: {
      vehicle_id: string
      lat: number
      lon: number
      route: string
    }[]
  } | null
  explanation?: {
    text: string
    label: string
    source: string
  } | null
}

type AlertItem = {
  id: string
  vehicle_id: string
  scenario: string
  action: string
  text: string
  cause: string
  avoidable_loss_inr: number
  timestamp: string
}

const SCENARIO_BUTTONS: { key: string; label: string; kind: 'fault' | 'neutral' }[] = [
  { key: 'compressor', label: 'Cooling Weakness', kind: 'fault' },
  { key: 'door', label: 'Door Left Open', kind: 'fault' },
  { key: 'traffic', label: 'Heavy Traffic', kind: 'fault' },
  { key: 'overlap', label: 'Multiple Issues', kind: 'fault' },
  { key: 'dropout', label: 'Sensor Offline', kind: 'fault' },
  { key: 'healthy', label: 'All Normal', kind: 'neutral' },
]

const STATUS_LABELS: Record<Status, string> = {
  SAFE: 'Safe',
  'AT RISK': 'Watch Closely',
  'ACTION REQUIRED': 'Act Now',
  'LOW CONFIDENCE': 'Low Signal',
}

function formatMoney(amountInr: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(Math.round(amountInr))
}

function formatTemp(tempC: number, unit: 'C' | 'F'): string {
  return unit === 'F' ? `${((tempC * 9) / 5 + 32).toFixed(1)}°F` : `${tempC.toFixed(1)}°C`
}

function worstStatus(consignments: Shipment[]): Status {
  if (consignments.some((c) => c.status === 'ACTION REQUIRED')) return 'ACTION REQUIRED'
  if (consignments.some((c) => c.status === 'LOW CONFIDENCE')) return 'LOW CONFIDENCE'
  if (consignments.some((c) => c.status === 'AT RISK')) return 'AT RISK'
  return 'SAFE'
}

function friendlyCauseName(label: string): string {
  const map: Record<string, string> = {
    compressor: 'Cooling unit losing power',
    door: 'Door opened off-route',
    delay: 'Heavy route traffic delay',
    mixed: 'Cooling issue + traffic delay',
    dropout: 'Temperature sensor offline',
    unknown: 'Unusual warming (unexplained)',
    healthy: 'All systems operating normally',
    uncertain: 'Stable — no active fault',
  }
  return map[label] || label
}

function friendlyPlanName(p: Plan): string {
  if (p.current) return 'Current Route (Keep as is)'
  if (p.action === 'DIVERT_COLD_STORE') return 'Stop at Cold Store CS1 First'
  if (p.action === 'DISPATCH_BACKUP') return 'Send Backup Refrigerated Van'
  if (p.recommended) return 'Recommended Delivery Order'
  return p.name
}

function App() {
  const [tempUnit, setTempUnit] = useState<'C' | 'F'>('C')
  const [showTech, setShowTech] = useState(false)

  // Single global store fed by WebSocket / static snapshot fallback
  const [vehicles, setVehicles] = useState<Record<string, Decision>>({})
  const [selectedVehicleId, setSelectedVehicleId] = useState<string>('TRK-007')
  const [scenario, setScenario] = useState('compressor')
  const [evalData, setEvalData] = useState<EvalReport | null>(null)
  const [topicStats, setTopicStats] = useState<TopicStatsResponse | null>(null)
  const [alerts, setAlerts] = useState<AlertItem[]>([])
  const [showAlerts, setShowAlerts] = useState(false)
  const [crashStatus, setCrashStatus] = useState('')
  const [error, setError] = useState('')
  const [tab, setTab] = useState<'dispatch' | 'evidence'>('dispatch')
  const [mobileNav, setMobileNav] = useState(false)
  const [showAllPlans, setShowAllPlans] = useState(false)
  const [notice, setNotice] = useState('')
  const [wsConnected, setWsConnected] = useState(false)
  const wsRef = useRef<WebSocket | null>(null)

  const data: Decision | null = vehicles[selectedVehicleId] ?? Object.values(vehicles)[0] ?? null

  const flashNotice = useCallback((msg: string) => {
    setNotice(msg)
    window.setTimeout(() => setNotice(''), 2500)
  }, [])

  const loadEvidence = useCallback(() => {
    fetch('/api/evidence')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => setEvalData(d.evaluation))
      .catch(() => {
        fetch('/results/evaluation.json')
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => { if (d) setEvalData(d) })
          .catch(() => {})
      })
    fetch('/api/topics').then((r) => (r.ok ? r.json() : null)).then((d) => { if (d) setTopicStats(d) }).catch(() => {})
    fetch('/api/alerts').then((r) => (r.ok ? r.json() : null)).then((d) => { if (d?.alerts) setAlerts(d.alerts) }).catch(() => {})
  }, [])

  useEffect(() => {
    loadEvidence()
  }, [loadEvidence])

  // WebSocket live connection
  useEffect(() => {
    let closed = false
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    try {
      const ws = new WebSocket(`${proto}//${window.location.host}/ws`)
      wsRef.current = ws
      ws.onopen = () => { if (!closed) setWsConnected(true) }
      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data)
          if (parsed?.type === 'decision' && parsed.data) {
            const dec = parsed.data as Decision
            const vid = dec.vehicle_id || dec.vehicle?.id || 'TRK-007'
            setVehicles((prev) => ({ ...prev, [vid]: dec }))
            setError('')
          }
        } catch {
          // ignore
        }
      }
      ws.onclose = () => { if (!closed) setWsConnected(false) }
      ws.onerror = () => { if (!closed) setWsConnected(false) }
      return () => { closed = true; ws.close() }
    } catch {
      setWsConnected(false)
      return undefined
    }
  }, [])

  // Multi-truck static snapshot fallback so 3 vehicles + fleet join render cleanly offline
  useEffect(() => {
    if (wsConnected && Object.keys(vehicles).length >= 3) return
    let live = true
    const fallbackFleet: { id: string; scn: string; route: string; lat: number; lon: number }[] = [
      { id: 'TRK-007', scn: scenario, route: 'R-12 · Jaipur to Ajmer', lat: 26.9124, lon: 75.7873 },
      { id: 'TRK-008', scn: 'healthy', route: 'R-08 · Jaipur Ring to Dudu', lat: 26.8224, lon: 75.6073 },
      { id: 'TRK-009', scn: 'traffic', route: 'R-19 · Pune to Mumbai', lat: 18.5224, lon: 73.8573 },
    ]
    Promise.all(
      fallbackFleet.map((f) =>
        fetch(`/results/scenarios/${f.scn}.json`)
          .then((r) => (r.ok ? r.json() : null))
          .then((d: Decision | null) =>
            d
              ? {
                  ...d,
                  vehicle_id: f.id,
                  vehicle: { ...d.vehicle, id: f.id, route: f.route, lat: f.lat, lon: f.lon },
                }
              : null
          )
      )
    )
      .then((list) => {
        if (!live) return
        const next: Record<string, Decision> = {}
        list.forEach((item) => {
          if (item) next[item.vehicle_id || 'TRK-007'] = item
        })
        if (Object.keys(next).length > 0) {
          setVehicles((prev) => ({ ...next, ...prev }))
          setError('')
        }
      })
      .catch(() => {
        if (live && !data) setError('Run `make eval` or `make demo` to load scenario streams.')
      })
    return () => { live = false }
  }, [scenario, wsConnected])

  const injectScenario = useCallback(
    async (cmd: string) => {
      setShowAllPlans(false)
      setScenario(cmd)
      try {
        const res = await fetch('/api/scenario', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ vehicle_id: selectedVehicleId, command: cmd }),
        })
        if (res.ok) {
          const body = await res.json()
          if (body.decision) {
            const dec = body.decision as Decision
            setVehicles((prev) => ({ ...prev, [selectedVehicleId]: dec }))
          }
          loadEvidence()
          flashNotice(`${cmd} applied to ${selectedVehicleId}`)
          return
        }
      } catch {
        // fallback
      }
      const snap = await fetch(`/results/scenarios/${cmd}.json`)
      if (snap.ok) {
        const dec = (await snap.json()) as Decision
        setVehicles((prev) => ({
          ...prev,
          [selectedVehicleId]: {
            ...dec,
            vehicle_id: selectedVehicleId,
            vehicle: { ...dec.vehicle, id: selectedVehicleId },
          },
        }))
        flashNotice(`${cmd} snapshot loaded`)
      }
    },
    [selectedVehicleId, flashNotice, loadEvidence]
  )

  const triggerReplay = async (speed: number) => {
    try {
      const res = await fetch(`/api/replay?speed=${speed}`, { method: 'POST' })
      if (res.ok) {
        flashNotice(`Replaying recorded decisions (${speed}x)`)
        return
      }
    } catch {
      // ignore
    }
    flashNotice('Showing latest recorded snapshot')
  }

  const probeDlq = async () => {
    try {
      const res = await fetch('/api/dlq-test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vehicle_id: selectedVehicleId, cargo_temp_c: 999.0 }),
      })
      if (res.ok) {
        loadEvidence()
        flashNotice('Malformed telemetry rejected & routed to telemetry.dlq')
      }
    } catch {
      flashNotice('Run `make demo` to test live DLQ routing')
    }
  }

  const triggerCrashRestart = async () => {
    try {
      const res = await fetch('/api/processor/crash-restart', { method: 'POST' })
      if (res.ok) {
        const body = await res.json()
        setCrashStatus(
          `Recovered ${body.recovered_vehicles} vehicles from ${body.changelog_records} processor.state changelog records. ` +
          `TRK-007 C-007-B budget preserved: ${body.budgets_before['C-007-B']?.toFixed(1)}% → ${body.budgets_after['C-007-B']?.toFixed(1)}%`
        )
        loadEvidence()
        flashNotice('Processor restarted — zero state lost')
        return
      }
    } catch {
      // offline
    }
    setCrashStatus('Run `make demo` to test live processor crash + changelog recovery.')
  }

  const download = () => {
    if (!data) return
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `cargoshield-${selectedVehicleId}-${data.scenario}.json`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  const isStale = !data || data.evidence.last_event_sec > (data.evidence.stale_after_sec || 60)
  const selectedConsignment =
    data?.consignments.find((s) => s.id === data.recommendation.shipment_id) || data?.consignments[0]
  const currentObj = data?.recommendation.current_objective_inr || 0
  const bestObj = data?.recommendation.best_objective_inr || 0
  const fleetIds = Object.keys(vehicles).length > 0 ? Object.keys(vehicles).sort() : ['TRK-007']

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><ShieldCheck size={22} /></div>
          <div>
            <strong>CargoShield</strong>
            <span>CONDENSE STREAMING · R-T-E-P</span>
          </div>
          <button className="icon-button mobile-close" onClick={() => setMobileNav(false)} aria-label="Close menu">
            <X size={18} />
          </button>
        </div>

        <div className="nav-label">PIPELINE VIEWS</div>
        <button onClick={() => { setTab('dispatch'); setMobileNav(false) }} className={`nav-item ${tab === 'dispatch' ? 'active' : ''}`}>
          <Activity size={17} /> Live Dispatch
        </button>
        <button onClick={() => { setTab('evidence'); loadEvidence(); setMobileNav(false) }} className={`nav-item ${tab === 'evidence' ? 'active' : ''}`}>
          <Radio size={17} /> Evidence &amp; Stream
        </button>

        <div className="nav-label second">DISPLAY</div>
        <button
          type="button"
          className={`tech-toggle-btn ${showTech ? 'on' : ''}`}
          onClick={() => setShowTech((v) => !v)}
        >
          <SlidersHorizontal size={14} />
          <span>Technical details</span>
          <b>{showTech ? 'ON' : 'OFF'}</b>
        </button>

        {showTech && (
          <div className="threshold-box">
            <div><span>SAFE</span><b>p &lt; 5%, margin &gt; 20m</b></div>
            <div><span>ACTION</span><b>p &gt; 30%</b></div>
            <div><span>STALE</span><b>&gt; 60s / &lt; 4 pts</b></div>
            <div><span>PARAMS</span><b>{data?.params_version || 'cfg-2026-11-26-b'}</b></div>
          </div>
        )}

        <div className="sidebar-bottom">
          <div className="prototype-tag">
            <span className={wsConnected ? 'ok' : ''} />
            {wsConnected ? 'GATEWAY STREAM LIVE' : 'STATIC SNAPSHOT MODE'}
          </div>
        </div>
      </aside>

      {mobileNav && <button className="scrim" aria-label="Close menu" onClick={() => setMobileNav(false)} />}

      <main className="main-area">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open menu">
            <Menu size={20} />
          </button>
          <div className="breadcrumbs">
            <b>{tab === 'dispatch' ? 'Cold-Chain Dispatch Control' : 'Evaluation & Condense Stream Graph'}</b>
          </div>

          <div className="topbar-right">
            <div className="unit-pill-group">
              <button className={tempUnit === 'C' ? 'active' : ''} onClick={() => setTempUnit('C')}>°C</button>
              <button className={tempUnit === 'F' ? 'active' : ''} onClick={() => setTempUnit('F')}>°F</button>
            </div>

            <div className="notif-wrap">
              <button className="icon-button notification" onClick={() => { setShowAlerts((v) => !v); loadEvidence() }} aria-label="Alerts">
                <Bell size={17} />
                {alerts.length > 0 && <i />}
              </button>
              {showAlerts && (
                <div className="alert-popover">
                  <div className="alert-pop-head">
                    <b>Recent Alerts ({alerts.length})</b>
                    <button className="icon-button" onClick={() => setShowAlerts(false)}><X size={14} /></button>
                  </div>
                  {alerts.length === 0 ? (
                    <div className="alert-empty">All trucks operating normally.</div>
                  ) : (
                    alerts.slice(0, 6).map((a) => (
                      <button
                        key={a.id}
                        className="alert-row"
                        onClick={() => { setSelectedVehicleId(a.vehicle_id); setTab('dispatch'); setShowAlerts(false) }}
                      >
                        <div><b>{a.vehicle_id}</b><span>{friendlyCauseName(a.cause)}</span></div>
                        <small>{a.text}</small>
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>

            <span className={`live-badge ${isStale ? 'stale' : 'live'}`}>
              {wsConnected ? <Wifi size={12} /> : <WifiOff size={12} />}
              {isStale ? 'LOW SIGNAL' : wsConnected ? 'LIVE' : 'DEMO'}
            </span>
          </div>
        </header>

        {tab === 'dispatch' ? (
          <>
            <div className="fleet-and-test-row">
              <div className="fleet-pills" role="group" aria-label="Select truck">
                {fleetIds.map((vid) => {
                  const v = vehicles[vid]
                  const st = v ? worstStatus(v.consignments) : 'SAFE'
                  return (
                    <button
                      key={vid}
                      onClick={() => { setSelectedVehicleId(vid); if (v?.scenario) setScenario(v.scenario) }}
                      className={`fleet-pill ${vid === selectedVehicleId ? 'active' : ''}`}
                    >
                      <Truck size={14} />
                      <b>{vid}</b>
                      <span className="fleet-route">{v?.vehicle.route.split('·').pop()?.trim() || ''}</span>
                      <i className={`dot-indicator ${st.toLowerCase().replaceAll(' ', '-')}`} title={STATUS_LABELS[st]} />
                    </button>
                  )
                })}
              </div>

              <div className="quick-actions-right">
                <button className="button-secondary" onClick={() => void triggerReplay(2)}><Play size={13} /> Replay 2x</button>
                <button className="button-secondary" onClick={download}><Download size={13} /> Export JSON</button>
              </div>
            </div>

            <div className="scenario-bar" role="group" aria-label="Test situations">
              <span className="scenario-bar-label">Simulate fault:</span>
              {SCENARIO_BUTTONS.map((btn) => (
                <button
                  key={btn.key}
                  onClick={() => injectScenario(btn.key)}
                  className={`scenario-pill ${(data?.scenario || scenario) === btn.key ? 'active' : ''} ${btn.kind}`}
                >
                  {btn.key === 'healthy' && <RotateCcw size={12} />}
                  {btn.label}
                </button>
              ))}
            </div>

            {error ? (
              <div className="error-box">
                {error}
                <button className="button-secondary" onClick={() => injectScenario(scenario)}><RefreshCw size={14} /> Retry</button>
              </div>
            ) : (
              data && (
                <>
                  <section className={`decision-panel ${data.recommendation.action === 'MONITOR' ? 'safe-panel' : data.mode === 'low' ? 'low-panel' : ''}`}>
                    <div className="decision-left">
                      <div className="decision-overline">
                        <span className={`status-dot ${data.recommendation.action === 'MONITOR' ? 'safe' : data.mode === 'low' ? 'low' : 'critical'}`} />
                        {data.recommendation.action === 'MONITOR'
                          ? 'ALL CARGO SAFE'
                          : data.mode === 'low'
                          ? 'CHECK SENSOR MANUALLY'
                          : 'ACTION NEEDED NOW'}
                        <span className="decision-divider">·</span>
                        <span>{data.vehicle.id}</span>
                        {data.vehicle.cargo_temp_c !== undefined && (
                          <>
                            <span className="decision-divider">·</span>
                            <span>{formatTemp(data.vehicle.cargo_temp_c, tempUnit)}</span>
                          </>
                        )}
                      </div>

                      <h2 className="act-now-headline">{data.recommendation.text}</h2>

                      <p className="decision-reason">
                        {friendlyCauseName(data.cause.label)}.{' '}
                        {selectedConsignment?.ttl_min != null
                          ? `Cargo stays safe for ~${Math.round(selectedConsignment.ttl_min)} min, while delivery takes ${Math.round(selectedConsignment.eta_min)} min.`
                          : `Delivery arrives in ${Math.round(data.vehicle.eta_min)} min with temperature inside the safe zone.`}
                      </p>

                      {data.fleet_join?.needs_relief && data.fleet_join.selected_target && (
                        <div className="fleet-join-banner">
                          <b>Cross-Vehicle Fleet Join (fleet.dispatch):</b> Nearest relief across {data.fleet_join.joined_vehicles_count} live trucks &amp; cold hubs is{' '}
                          <u>{data.fleet_join.selected_target.target_label}</u> ({data.fleet_join.selected_target.distance_km} km · ~{data.fleet_join.selected_target.intercept_eta_min} min intercept).
                        </div>
                      )}

                      <div className="decision-meta">
                        <span><Clock3 size={15} /> {Math.round(data.vehicle.eta_min)} min to next stop</span>
                        <span><MapPin size={15} /> {data.vehicle.route}</span>
                        {showTech && <span className="param-chip">params: {data.params_version}</span>}
                      </div>

                      {showTech && data.explanation && (
                        <div className="async-explanation">
                          <span className="exp-badge">{data.explanation.label}</span>
                          <p>{data.explanation.text}</p>
                        </div>
                      )}
                    </div>

                    <div className="loss-comparison">
                      <div className="loss-caption">MODELED EXPOSURE DIFFERENCE</div>
                      <div className="loss-value">{formatMoney(data.recommendation.avoidable_loss_inr)}</div>
                      <div className="loss-label">
                        {showTech
                          ? `Current minus best objective (${data.params_version})`
                          : 'Illustrative modeled risk reduction'}
                      </div>
                      <div className="loss-bars">
                        <div>
                          <span>Current</span>
                          <b>{formatMoney(currentObj)}</b>
                          <i className="bar current" style={{ width: '100%' }} />
                        </div>
                        <div>
                          <span>Best option</span>
                          <b>{formatMoney(bestObj)}</b>
                          <i
                            className="bar best"
                            style={{ width: `${currentObj > 0 ? Math.max(8, Math.min(100, (bestObj / currentObj) * 100)) : 8}%` }}
                          />
                        </div>
                      </div>
                    </div>
                  </section>

                  <section className="shipment-section">
                    <div className="section-title">
                      <h3>Cargo on this truck</h3>
                      <span>{data.consignments.length} CONSIGNMENTS · ILLUSTRATIVE SIMULATION PARAMETERS</span>
                    </div>
                    <div className="shipment-strip">
                      {data.consignments.map((s) => (
                        <article className={`shipment ${s.id === data.recommendation.shipment_id ? 'selected' : ''}`} key={s.id}>
                          <div className="shipment-top">
                            <div>
                              <div className="shipment-name-main">{s.name}</div>
                              <div className="shipment-id">{s.drop_id || s.id}{showTech ? ` · ${s.id}` : ''}</div>
                            </div>
                            <span className={`status-tag ${s.status.toLowerCase().replaceAll(' ', '-')}`}>
                              {STATUS_LABELS[s.status] || s.status}
                            </span>
                          </div>
                          <div className="shipment-bottom-simple">
                            <div>
                              <small>Safe for</small>
                              <b>{s.ttl_min === null ? '4h+' : `${Math.round(s.ttl_min)}m`}</b>
                            </div>
                            <div>
                              <small>Arrives in</small>
                              <b>{Math.round(s.eta_min)}m</b>
                            </div>
                            {showTech && (
                              <div>
                                <small>RISK*</small>
                                <b className={s.p_arrival_after_loss > 0.3 ? 'risk-high' : ''}>{Math.round(s.p_arrival_after_loss * 100)}%</b>
                              </div>
                            )}
                            <div className="budget">
                              <div className="budget-line"><small>Exposure left</small><b>{s.budget_pct}%</b></div>
                              <div className="budget-track"><i style={{ width: `${s.budget_pct}%` }} /></div>
                            </div>
                          </div>
                        </article>
                      ))}
                    </div>
                  </section>

                  <div className="analysis-grid">
                    <section className="panel timeline-panel">
                      <div className="panel-heading">
                        <div>
                          <h3>Temperature &amp; Forecast</h3>
                          <p>Safe range is 2°C – 8°C (dashed line shows projected trajectory)</p>
                        </div>
                      </div>
                      <ExposureChart points={data.timeline} tempUnit={tempUnit} />
                      <TTLCompare
                        ttlBand={selectedConsignment?.ttl_band_min ?? null}
                        eta={selectedConsignment?.eta_min ?? data.vehicle.eta_min}
                        confidence={selectedConsignment?.confidence ?? 'normal'}
                        showTech={showTech}
                      />
                    </section>

                    <section className="panel cause-panel">
                      <div className="panel-heading">
                        <div>
                          <h3>Why this is happening</h3>
                          <p>Root cause from live window + cross-vehicle fleet join</p>
                        </div>
                        <span className={`confidence-chip ${data.mode === 'low' ? 'low' : ''}`}>
                          {data.mode === 'low' ? 'LOW SIGNAL' : 'CLEAR SIGNAL'}
                        </span>
                      </div>

                      <div className="cause-main">
                        <div className="cause-symbol">
                          {data.mode === 'low' ? <ShieldAlert size={20} /> : <Thermometer size={20} />}
                        </div>
                        <div>
                          <strong>{friendlyCauseName(data.cause.label)}</strong>
                          <small>{data.vehicle.door_open ? 'Cargo door is currently open' : `Cooling unit at ${data.vehicle.reefer_power_pct ?? 78}% power`}</small>
                        </div>
                      </div>

                      {showTech && (
                        <div className="cause-scores">
                          {Object.entries(data.cause.scores).map(([name, value]) => (
                            <div className="score-row" key={name}>
                              <span>{name}</span>
                              <div className="score-track"><i style={{ width: `${Math.max(3, value * 100)}%` }} /></div>
                              <b>{value.toFixed(2)}</b>
                            </div>
                          ))}
                        </div>
                      )}

                      <LeafletCorridorMap
                        vehicleId={data.vehicle.id || selectedVehicleId}
                        lat={data.vehicle.lat}
                        lon={data.vehicle.lon}
                        recommendedDrops={data.plans[0]?.drops || []}
                        action={data.recommendation.action}
                        doorOpen={Boolean(data.vehicle.door_open)}
                        tempC={data.vehicle.cargo_temp_c}
                        fleetJoin={data.fleet_join}
                      />
                    </section>
                  </div>

                  <section className="panel plans-panel">
                    <div className="plans-head">
                      <div>
                        <h3>Best route options</h3>
                        <p>Enumerates drop sequences + cold-store diversion + nearest live backup truck</p>
                      </div>
                      {showTech && <span className="plan-count">{data.plans.length} OPTIONS · {data.params_version}</span>}
                    </div>
                    <div className="plans-table">
                      <div className="table-row table-head">
                        <span>OPTION</span>
                        <span>STOP ORDER</span>
                        <span>MODELED OBJECTIVE</span>
                        <span>STATUS</span>
                      </div>
                      {(showAllPlans ? data.plans : data.plans.slice(0, 3)).map((p, idx) => (
                        <div className={`table-row ${p.recommended ? 'recommended' : ''}`} key={`${p.name}-${idx}`}>
                          <span><b>{friendlyPlanName(p)}</b></span>
                          <span className="drop-sequence">
                            {p.drops.map((d, i) => (
                              <span key={`${d}-${i}`}>{i > 0 && <i>→</i>}{d}</span>
                            ))}
                          </span>
                          <span className="objective">{formatMoney(p.modeled_objective_inr)}</span>
                          <span>
                            {p.recommended ? (
                              <span className="recommended-tag"><Check size={12} /> BEST CHOICE</span>
                            ) : p.current ? (
                              <span className="current-tag">CURRENT</span>
                            ) : (
                              <span className="candidate-tag">ALTERNATIVE</span>
                            )}
                          </span>
                        </div>
                      ))}
                    </div>
                    <div className="plans-foot">
                      <span>Illustrative scenario comparison ({data.params_version}) — not clinical validity or guaranteed savings</span>
                      <button className="text-button" onClick={() => setShowAllPlans(!showAllPlans)}>
                        {showAllPlans ? 'Show top 3' : `See all ${data.plans.length} routes`} <ChevronDown size={13} />
                      </button>
                    </div>
                  </section>
                </>
              )
            )}
          </>
        ) : (
          <EvidenceView
            evalData={evalData}
            topicStats={topicStats}
            crashStatus={crashStatus}
            onReload={loadEvidence}
            onDownload={download}
            onProbeDlq={probeDlq}
            onCrashRestart={triggerCrashRestart}
          />
        )}

        {notice && <div className="toast"><Check size={15} />{notice}</div>}
      </main>
    </div>
  )
}

function ExposureChart({ points, tempUnit }: { points: Decision['timeline']; tempUnit: 'C' | 'F' }) {
  if (!points.length) return <div className="chart-empty">No temperature trace available.</div>
  const w = 760
  const h = 185
  const pad = { l: 46, r: 16, t: 16, b: 28 }
  const minT = Math.min(1, ...points.map((p) => p.temperature_c))
  const maxT = Math.max(9.5, ...points.map((p) => p.temperature_c))
  const x = (i: number) => pad.l + (i / (points.length - 1 || 1)) * (w - pad.l - pad.r)
  const y = (v: number) => pad.t + ((maxT - v) / (maxT - minT || 1)) * (h - pad.t - pad.b)

  const observedIdx = points.reduce((acc, p, idx) => (!p.projected ? idx : acc), 0)
  const obsPath = points.slice(0, observedIdx + 1).map((p, i) => `${i ? 'L' : 'M'}${x(i)} ${y(p.temperature_c)}`).join(' ')
  const projPath = points.slice(observedIdx).map((p, i) => `${i ? 'L' : 'M'}${x(observedIdx + i)} ${y(p.temperature_c)}`).join(' ')
  const fullPath = points.map((p, i) => `${i ? 'L' : 'M'}${x(i)} ${y(p.temperature_c)}`).join(' ')
  const area = `${fullPath} L${x(points.length - 1)} ${h - pad.b} L${x(0)} ${h - pad.b} Z`

  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Temperature history and forecast">
        <defs>
          <linearGradient id="chartFill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#11a6a0" stopOpacity=".19" />
            <stop offset="1" stopColor="#11a6a0" stopOpacity="0" />
          </linearGradient>
        </defs>
        <rect x={pad.l} y={y(8)} width={w - pad.l - pad.r} height={Math.max(0, y(2) - y(8))} fill="#e5f4f0" opacity=".65" />
        {[0, 1, 2, 3].map((i) => {
          const valC = maxT - (i * (maxT - minT)) / 3
          return (
            <g key={i}>
              <line x1={pad.l} x2={w - pad.r} y1={pad.t + (i * (h - pad.t - pad.b)) / 3} y2={pad.t + (i * (h - pad.t - pad.b)) / 3} className="gridline" />
              <text x="4" y={pad.t + (i * (h - pad.t - pad.b)) / 3 + 4} className="axis-label">
                {formatTemp(valC, tempUnit)}
              </text>
            </g>
          )
        })}
        <path d={area} fill="url(#chartFill)" />
        <path d={obsPath} className="temp-line" />
        {projPath && <path d={projPath} className="temp-line projected-line" />}
        <line x1={pad.l} x2={w - pad.r} y1={y(8)} y2={y(8)} className="threshold-line" />
        <line x1={x(observedIdx)} x2={x(observedIdx)} y1={pad.t} y2={h - pad.b} className="now-line" />
        <text x={Math.min(w - 50, x(observedIdx) + 5)} y={pad.t + 11} className="marker-label">NOW</text>
        {[0, observedIdx, points.length - 1].map((i, k) => (
          <text key={`${i}-${k}`} x={x(i)} y={h - 6} textAnchor={i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle'} className="axis-label">
            {`${Math.round(points[i].minute)}m`}
          </text>
        ))}
      </svg>
    </div>
  )
}

function TTLCompare({
  ttlBand,
  eta,
  confidence,
  showTech,
}: {
  ttlBand: number[] | null
  eta: number
  confidence: string
  showTech: boolean
}) {
  const max = Math.max(eta + 15, ttlBand?.[1] ?? eta + 15, 70)
  const band = ttlBand ?? [0, 0]
  return (
    <div className="ttl-compare">
      <div className="ttl-head">
        <b>{showTech ? 'TTL uncertainty band vs ETA' : 'Will cargo arrive before it warms up?'}</b>
        <span>{confidence === 'LOW CONFIDENCE' ? 'NOT ENOUGH DATA' : 'MINUTES FROM NOW'}</span>
      </div>
      <div className="ttl-track">
        {ttlBand && (
          <i
            className="ttl-band"
            style={{
              left: `${Math.min(100, (band[0] / max) * 100)}%`,
              width: `${Math.max(2, ((band[1] - band[0]) / max) * 100)}%`,
            }}
          />
        )}
        <i className="eta-marker" style={{ left: `${Math.min(99, (eta / max) * 100)}%` }} />
        <i className="zero-marker" />
      </div>
      <div className="ttl-labels">
        <span>Now</span>
        <span className="band-caption">{ttlBand ? `Safe window ${band[0]}–${band[1]}m` : 'Needs more readings'}</span>
        <span className="eta-caption" style={{ left: `${Math.min(97, (eta / max) * 100)}%` }}>Delivery {Math.round(eta)}m</span>
        <span>{Math.round(max)}m</span>
      </div>
    </div>
  )
}

export default App
