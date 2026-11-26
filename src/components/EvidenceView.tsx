import { Download, Radio, RefreshCw, RotateCcw, ShieldAlert } from 'lucide-react'

export type EvalReport = {
  generated_at: string
  status: string
  params_version: string
  scenario_count: number
  holdout_fraction: number
  holdout_count: number
  warning_lead_time: {
    cargoshield_median_min: number | null
    cargoshield_ci95_min?: [number, number] | null
    fixed_threshold_8c_median_min: number | null
    rate_of_rise_median_min?: number | null
    improvement_vs_8c_min?: number | null
    improvement_vs_ror_min?: number | null
    fault_runs_evaluated: number
  }
  cause_attribution: {
    overall_accuracy: number
    overall_ci95?: [number, number]
    holdout_accuracy: number
    holdout_ci95?: [number, number]
    chance_baseline: number
    confusion_matrix: Record<string, Record<string, number>>
    holdout_confusion_matrix: Record<string, Record<string, number>>
  }
  false_alarm_rate: {
    healthy_runs: number
    cargoshield_rate: number
    cargoshield_ci95?: [number, number]
    threshold_8c_rate: number
    rate_of_rise_rate?: number
  }
  policy_impact?: {
    human_reaction_delay_min: number
    endangered_consignments_total: number
    saved_do_nothing_pct: number
    saved_fixed_8c_pct: number
    saved_rate_of_rise_pct: number
    saved_cargoshield_pct: number
  }
  perturbation_sensitivity?: {
    perturbation_pct: number
    runs_per_direction: number
    minus_20_cause_acc: number
    plus_20_cause_acc: number
    minus_20_lead_min: number | null
    plus_20_lead_min: number | null
    minus_20_false_alarm: number
    plus_20_false_alarm: number
  }
  stream_chaos_checks?: {
    duplicates_ignored: number
    out_of_order_accepted: number
    late_dropped_gt_60s: number
    crash_recovery_preserved: boolean
  }
  latency_benchmarks: {
    trucks: number
    partitions: number
    events_processed: number
    p50_ms: number
    p95_ms: number
    wall_ms: number
    throughput_events_per_sec: number
  }[]
  latency_bottleneck_note: string
  calibration: {
    bucket: string
    count: number
    mean_predicted_p: number
    empirical_rate: number
  }[]
  modeled_avoidable_loss: {
    mean_inr: number
    max_inr: number
    params_version: string
    disclaimer: string
  }
  deliberate_failure_cases: Record<
    string,
    {
      scenario_id: string
      seed: number
      reported_status: string
      reported_confidence: string
      reported_cause: string
      ttl_band_min: number[] | null
      recommendation: string
      valid_samples_in_window: number
    }
  >
}

export type TopicStatsResponse = {
  topics: Record<string, { partitions: number; count: number; per_partition: Record<string, number> }>
  normalizer: { valid_count: number; dedupe_count: number; dlq_count: number }
  recent: {
    'telemetry.dlq': { partition: number; key: string; payload: Record<string, unknown> }[]
    'sim.control': { partition: number; key: string; payload: Record<string, unknown> }[]
    'fleet.dispatch'?: { partition: number; key: string; payload: Record<string, unknown> }[]
  }
}

export function EvidenceView({
  evalData,
  topicStats,
  crashStatus,
  onReload,
  onDownload,
  onProbeDlq,
  onCrashRestart,
}: {
  evalData: EvalReport | null
  topicStats: TopicStatsResponse | null
  crashStatus: string
  onReload: () => void
  onDownload: () => void
  onProbeDlq: () => void
  onCrashRestart: () => void
}) {
  if (!evalData) {
    return (
      <div className="evidence-page">
        <div className="evidence-title">
          <div>
            <div className="date-line">GENERATED EVALUATION</div>
            <h1>Evidence &amp; benchmarks</h1>
            <p>Run <code>make eval</code> to generate /results/evaluation.json.</p>
          </div>
          <button className="button-secondary" onClick={onReload}><RefreshCw size={15} /> Reload</button>
        </div>
      </div>
    )
  }

  const classes = Object.keys(evalData.cause_attribution.confusion_matrix)
  const predClasses = Array.from(
    new Set([
      ...classes,
      ...Object.values(evalData.cause_attribution.confusion_matrix).flatMap((r) => Object.keys(r)),
    ])
  )

  return (
    <div className="evidence-page">
      <div className="evidence-title">
        <div>
          <div className="date-line">MEASURED FROM /EVAL/RUN_ALL.PY · {evalData.params_version}</div>
          <h1>Evidence &amp; statistical evaluation</h1>
          <p>
            {evalData.scenario_count} seeded scenarios ({evalData.holdout_count} fixed 20% hold-out) with 95% confidence intervals, ±20% model-mismatch test, and 1,000-truck scaling.
          </p>
        </div>
        <div className="heading-actions">
          <button className="button-secondary" onClick={onReload}><RefreshCw size={15} /> Refresh</button>
          <button className="button-secondary" onClick={onDownload}><Download size={15} /> Export JSON</button>
        </div>
      </div>

      <div className="evidence-stats">
        <article>
          <span>WARNING LEAD TIME</span>
          <b>{evalData.warning_lead_time.cargoshield_median_min ?? '—'} min</b>
          <small>
            vs {evalData.warning_lead_time.fixed_threshold_8c_median_min ?? '—'}m (8°C) ·{' '}
            {evalData.warning_lead_time.rate_of_rise_median_min ?? '—'}m (Rate-of-Rise)
          </small>
        </article>
        <article>
          <span>CAUSE ACCURACY (HOLD-OUT N={evalData.holdout_count})</span>
          <b>
            {(evalData.cause_attribution.overall_accuracy * 100).toFixed(1)}% /{' '}
            {(evalData.cause_attribution.holdout_accuracy * 100).toFixed(1)}%
          </b>
          <small>
            {evalData.cause_attribution.holdout_ci95
              ? `95% CI ${(evalData.cause_attribution.holdout_ci95[0] * 100).toFixed(1)}–${(evalData.cause_attribution.holdout_ci95[1] * 100).toFixed(1)}%`
              : `vs ${(evalData.cause_attribution.chance_baseline * 100).toFixed(1)}% chance`}
          </small>
        </article>
        <article>
          <span>HEALTHY FALSE ALARMS (N={evalData.false_alarm_rate.healthy_runs})</span>
          <b>{(evalData.false_alarm_rate.cargoshield_rate * 100).toFixed(1)}%</b>
          <small>
            vs {(evalData.false_alarm_rate.threshold_8c_rate * 100).toFixed(1)}% (8°C) ·{' '}
            {((evalData.false_alarm_rate.rate_of_rise_rate ?? 0) * 100).toFixed(1)}% (Rate-of-Rise)
          </small>
        </article>
        <article>
          <span>CONSIGNMENTS SAVED (POLICY)</span>
          <b>{evalData.policy_impact ? `${evalData.policy_impact.saved_cargoshield_pct}%` : '—'}</b>
          <small>
            {evalData.policy_impact
              ? `vs ${evalData.policy_impact.saved_fixed_8c_pct}% (8°C) · ${evalData.policy_impact.saved_rate_of_rise_pct}% (RoR) w/ ${evalData.policy_impact.human_reaction_delay_min}m delay`
              : 'Simulated policy comparison'}
          </small>
        </article>
      </div>

      {evalData.perturbation_sensitivity && (
        <section className="panel eval-panel" style={{ marginBottom: '12px' }}>
          <div className="panel-heading">
            <div>
              <h3>Model-mismatch &amp; stream chaos verification</h3>
              <p>Simulator physical constants &amp; damage curves perturbed ±20% against un-tuned estimator defaults</p>
            </div>
          </div>
          <div className="eval-table">
            <div className="eval-row eval-head">
              <span>TEST</span><span>CAUSE ACCURACY</span><span>MEDIAN LEAD TIME</span><span>HEALTHY FALSE ALARMS</span><span>STREAM INTEGRITY</span>
            </div>
            <div className="eval-row">
              <b>−20% Simulator Perturb</b>
              <span>{(evalData.perturbation_sensitivity.minus_20_cause_acc * 100).toFixed(1)}%</span>
              <span>{evalData.perturbation_sensitivity.minus_20_lead_min ?? '—'} min</span>
              <span>{(evalData.perturbation_sensitivity.minus_20_false_alarm * 100).toFixed(1)}%</span>
              <span>{evalData.stream_chaos_checks?.crash_recovery_preserved ? 'Crash recovery OK' : '—'}</span>
            </div>
            <div className="eval-row">
              <b>+20% Simulator Perturb</b>
              <span>{(evalData.perturbation_sensitivity.plus_20_cause_acc * 100).toFixed(1)}%</span>
              <span>{evalData.perturbation_sensitivity.plus_20_lead_min ?? '—'} min</span>
              <span>{(evalData.perturbation_sensitivity.plus_20_false_alarm * 100).toFixed(1)}%</span>
              <span>
                {evalData.stream_chaos_checks
                  ? `Dupes ignored: ${evalData.stream_chaos_checks.duplicates_ignored} · Late dropped: ${evalData.stream_chaos_checks.late_dropped_gt_60s}`
                  : '—'}
              </span>
            </div>
          </div>
        </section>
      )}

      <div className="evidence-grid">
        <section className="panel eval-panel">
          <div className="panel-heading">
            <div>
              <h3>Latency scaling (1, 100, 1,000 trucks)</h3>
              <p>{evalData.latency_bottleneck_note}</p>
            </div>
          </div>
          <LatencySvgChart rows={evalData.latency_benchmarks} />
          <div className="eval-table">
            <div className="eval-row eval-head">
              <span>FLEET</span><span>WORKERS</span><span>EVENTS</span><span>p50 (ms)</span><span>p95 (ms)</span><span>EV/SEC</span>
            </div>
            {evalData.latency_benchmarks.map((row) => (
              <div className="eval-row" key={row.trucks}>
                <b>{row.trucks} trucks</b>
                <span>{row.partitions}</span>
                <span>{row.events_processed}</span>
                <span>{row.p50_ms}</span>
                <span>{row.p95_ms}</span>
                <span>{row.throughput_events_per_sec}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="panel eval-panel">
          <div className="panel-heading">
            <div>
              <h3>Risk calibration reliability</h3>
              <p>Predicted p_arrival_after_loss vs empirical post-loss arrival rate</p>
            </div>
          </div>
          <CalibrationSvgChart rows={evalData.calibration} />
          <div className="eval-table">
            <div className="eval-row eval-head">
              <span>BUCKET</span><span>SAMPLES</span><span>MEAN PREDICTED</span><span>EMPIRICAL RATE</span>
            </div>
            {evalData.calibration.map((row) => (
              <div className="eval-row" key={row.bucket}>
                <b>{row.bucket}</b>
                <span>{row.count}</span>
                <span>{row.count ? `${(row.mean_predicted_p * 100).toFixed(1)}%` : '—'}</span>
                <span>{row.count ? `${(row.empirical_rate * 100).toFixed(1)}%` : '—'}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="evidence-grid">
        <section className="panel eval-panel">
          <div className="panel-heading">
            <div>
              <h3>Cause confusion matrix (all {evalData.scenario_count} runs)</h3>
              <p>Rows = injected ground truth · Columns = predicted cause</p>
            </div>
          </div>
          <div className="cm-wrap">
            <table className="cm-table">
              <thead>
                <tr>
                  <th>Truth \ Pred</th>
                  {predClasses.map((p) => <th key={p}>{p}</th>)}
                </tr>
              </thead>
              <tbody>
                {classes.map((t) => (
                  <tr key={t}>
                    <th>{t}</th>
                    {predClasses.map((p) => {
                      const val = evalData.cause_attribution.confusion_matrix[t]?.[p] || 0
                      return (
                        <td key={p} className={t === p && val > 0 ? 'cm-diag' : val > 0 ? 'cm-off' : ''}>
                          {val}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel eval-panel">
          <div className="panel-heading">
            <div>
              <h3>Deliberate failure cases</h3>
              <p>When telemetry is missing or unmodeled, CargoShield reports LOW CONFIDENCE instead of guessing</p>
            </div>
          </div>
          <div className="failure-cards">
            {Object.entries(evalData.deliberate_failure_cases).map(([k, fc]) => (
              <div className="failure-card" key={k}>
                <div className="failure-top">
                  <b>{k.toUpperCase()} ({fc.scenario_id})</b>
                  <span className="status-tag low-confidence">{fc.reported_status}</span>
                </div>
                <p>Cause: <b>{fc.reported_cause}</b> · Valid samples in window: <b>{fc.valid_samples_in_window}</b></p>
                <p>Action: {fc.recommendation}</p>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="panel eval-panel">
        <div className="panel-heading">
          <div>
            <h3>Streaming Topic Graph, DLQ &amp; Crash-Restart Proof</h3>
            <p>Live local topics keyed by vehicle_id + processor.state changelog recovery</p>
          </div>
          <div className="heading-actions">
            <button className="button-secondary" onClick={onCrashRestart}>
              <RotateCcw size={14} /> Kill &amp; Restart Processor
            </button>
            <button className="button-secondary" onClick={onProbeDlq}>
              <ShieldAlert size={14} /> Send Malformed Event to DLQ
            </button>
          </div>
        </div>
        {crashStatus && <div className="dlq-log" style={{ background: '#e6f3ee', borderColor: '#b7dfd0', color: '#1b664f' }}>{crashStatus}</div>}
        {topicStats ? (
          <>
            <div className="topic-grid">
              {Object.entries(topicStats.topics).map(([name, info]) => (
                <div className="topic-card" key={name}>
                  <div className="topic-name"><Radio size={12} /> {name}</div>
                  <b>{info.count} msgs</b>
                  <small>{info.partitions} partition{info.partitions > 1 ? 's' : ''}</small>
                </div>
              ))}
            </div>
            <div className="dlq-summary">
              <span>Normalizer valid: <b>{topicStats.normalizer.valid_count}</b></span>
              <span>Deduplicated: <b>{topicStats.normalizer.dedupe_count}</b></span>
              <span>DLQ routed: <b>{topicStats.normalizer.dlq_count}</b></span>
            </div>
            {topicStats.recent['telemetry.dlq'].length > 0 && (
              <div className="dlq-log">
                <b>Latest telemetry.dlq record:</b>
                <code>{JSON.stringify(topicStats.recent['telemetry.dlq'][topicStats.recent['telemetry.dlq'].length - 1].payload)}</code>
              </div>
            )}
          </>
        ) : (
          <p className="topic-offline">Start live gateway (`make demo`) to inspect real-time topic partitions, crash-restart recovery, and DLQ probes.</p>
        )}
      </section>
    </div>
  )
}

function CalibrationSvgChart({ rows }: { rows: EvalReport['calibration'] }) {
  const valid = rows.filter((r) => r.count > 0)
  const w = 340
  const h = 155
  const pad = { l: 34, r: 16, t: 12, b: 24 }
  const x = (p: number) => pad.l + p * (w - pad.l - pad.r)
  const y = (p: number) => pad.t + (1 - p) * (h - pad.t - pad.b)
  const line = valid.map((r, i) => `${i === 0 ? 'M' : 'L'}${x(r.mean_predicted_p)} ${y(r.empirical_rate)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="mini-eval-svg" role="img" aria-label="Calibration reliability curve">
      <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} stroke="#b4c4cc" strokeDasharray="4 4" strokeWidth="1.2" />
      {line && <path d={line} fill="none" stroke="#108b88" strokeWidth="2.3" />}
      {valid.map((r) => (
        <circle key={r.bucket} cx={x(r.mean_predicted_p)} cy={y(r.empirical_rate)} r="4" fill="#102a43" />
      ))}
      <text x={x(0)} y={h - 6} className="axis-label">0%</text>
      <text x={x(0.5)} y={h - 6} textAnchor="middle" className="axis-label">Predicted risk</text>
      <text x={x(1)} y={h - 6} textAnchor="end" className="axis-label">100%</text>
      <text x={4} y={y(1) + 4} className="axis-label">100%</text>
      <text x={4} y={y(0)} className="axis-label">0%</text>
    </svg>
  )
}

function LatencySvgChart({ rows }: { rows: EvalReport['latency_benchmarks'] }) {
  const maxMs = Math.max(10, ...rows.map((r) => r.p95_ms))
  const w = 340
  const h = 155
  const pad = { l: 36, r: 16, t: 16, b: 24 }
  const colW = (w - pad.l - pad.r) / Math.max(1, rows.length)
  const y = (v: number) => pad.t + (1 - v / maxMs) * (h - pad.t - pad.b)
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="mini-eval-svg" role="img" aria-label="Latency scaling p50 and p95 bar chart">
      {rows.map((r, i) => {
        const cx = pad.l + i * colW + colW * 0.5
        return (
          <g key={r.trucks}>
            <rect x={cx - 18} y={y(r.p50_ms)} width="15" height={Math.max(2, h - pad.b - y(r.p50_ms))} fill="#108b88" rx="2" />
            <rect x={cx + 2} y={y(r.p95_ms)} width="15" height={Math.max(2, h - pad.b - y(r.p95_ms))} fill="#102a43" rx="2" />
            <text x={cx} y={h - 6} textAnchor="middle" className="axis-label">{r.trucks} trucks</text>
          </g>
        )
      })}
      <text x={4} y={pad.t + 4} className="axis-label">{Math.round(maxMs)}ms</text>
      <text x={4} y={h - pad.b} className="axis-label">0ms</text>
    </svg>
  )
}
