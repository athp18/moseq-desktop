import { useState, useEffect, useRef, useCallback } from 'react'
import { useStepRunner } from '../../hooks/useStepRunner'
import { LogViewer } from '../LogViewer'
import { getBackendUrl } from '../../hooks/useBackend'
import { StepPanelProps } from '../../App'
import styles from './StepPanel.module.css'
import cStyles from './CorrelatePanel.module.css'

interface SheetSummary {
  n_sessions: number
  n_animals: number
  timepoints: string[]
  columns: string[]
  preview: (string | null)[][]
  path?: string
}

interface MeasuresSummary {
  name: string
  n_rows: number
  n_animals: number
  has_timepoint: boolean
  measures: string[]
}

interface IntegrateStatus {
  analysis_ready: boolean
  samples: SheetSummary | null
  measures: MeasuresSummary[]
  results: boolean
}

interface Results {
  timepoint: string | null
  method: string
  features: number[]
  measures: string[]
  r: (number | null)[][]
  q: (number | null)[][]
  n: (number | null)[][]
  n_tests: number
  n_significant: number
  missing_sessions: string[]
  sources: { name: string; n_animals: number; measures: string[] }[]
}

function stars(q: number | null): string {
  if (q == null) return ''
  if (q < 0.001) return '***'
  if (q < 0.01) return '**'
  if (q < 0.05) return '*'
  return ''
}

export function CorrelatePanel({ projectPath, onComplete }: StepPanelProps) {
  const [status, setStatus] = useState<IntegrateStatus | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const [results, setResults] = useState<Results | null>(null)
  const [built, setBuilt] = useState<{ missing: number } | null>(null)

  const [timepoint, setTimepoint] = useState('')
  const [nSyllables, setNSyllables] = useState(20)
  const [method, setMethod] = useState<'spearman' | 'pearson'>('spearman')

  const heatmapRef = useRef<HTMLDivElement>(null)

  const loadStatus = useCallback(async () => {
    try {
      const url = await getBackendUrl()
      const res = await fetch(`${url}/integrate/status?base_dir=${encodeURIComponent(projectPath)}`)
      if (!res.ok) return
      const s: IntegrateStatus = await res.json()
      setStatus(s)
      if (!s.results) setResults(null)
    } catch { /* backend not ready */ }
  }, [projectPath])

  const onRunDone = useCallback(() => {
    loadStatus()
    onComplete()
  }, [loadStatus, onComplete])

  const { running, logs, error, run, cancel } = useStepRunner(onRunDone)

  useEffect(() => { loadStatus() }, [loadStatus])

  // Default to the first non-baseline timepoint when one exists
  useEffect(() => {
    const tps = status?.samples?.timepoints ?? []
    if (tps.length && !tps.includes(timepoint)) {
      setTimepoint(tps.find(t => !/^(bsl|baseline)$/i.test(t)) ?? tps[0])
    }
    if (!tps.length && timepoint) setTimepoint('')
  }, [status?.samples?.timepoints])

  useEffect(() => {
    if (status?.results) loadResults()
  }, [status?.results])

  useEffect(() => {
    if (results) renderHeatmap(results)
  }, [results])

  async function loadResults() {
    try {
      const url = await getBackendUrl()
      const res = await fetch(`${url}/integrate/results?base_dir=${encodeURIComponent(projectPath)}`)
      if (res.ok) setResults(await res.json())
    } catch { /* ignore */ }
  }

  async function postTable(endpoint: string, title: string) {
    const sourcePath = await window.moseq.openFile(title)
    if (!sourcePath) return
    setProblems([])
    try {
      const url = await getBackendUrl()
      const res = await fetch(`${url}/integrate/${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_dir: projectPath, source_path: sourcePath })
      })
      if (!res.ok) {
        const body = await res.json().catch(() => null)
        const detail = body?.detail
        setProblems(detail?.problems ?? [typeof detail === 'string' ? detail : `Request failed (${res.status})`])
        return
      }
      await loadStatus()
      onComplete()
    } catch (e) {
      setProblems([String(e)])
    }
  }

  async function buildFromIndex() {
    if (status?.samples && !window.confirm('Replace the current sample sheet with one built from the index?')) return
    setProblems([])
    try {
      const url = await getBackendUrl()
      const res = await fetch(`${url}/integrate/samples/from_index`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_dir: projectPath })
      })
      const body = await res.json().catch(() => null)
      if (!res.ok) {
        const detail = body?.detail
        setProblems(detail?.problems ?? [typeof detail === 'string' ? detail : `Request failed (${res.status})`])
        return
      }
      setBuilt({ missing: body.missing_timepoints ?? 0 })
      await loadStatus()
      onComplete()
    } catch (e) {
      setProblems([String(e)])
    }
  }

  async function reloadSheet() {
    setBuilt(null)
    await loadStatus()
  }

  async function removeMeasures(name: string) {
    const url = await getBackendUrl()
    await fetch(`${url}/integrate/measures/remove`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ base_dir: projectPath, name })
    })
    await loadStatus()
    onComplete()
  }

  function runCorrelation() {
    run('correlate', projectPath, {
      timepoint: timepoint || null,
      n_syllables: nSyllables,
      method
    })
  }

  async function renderHeatmap(data: Results) {
    if (!heatmapRef.current) return
    const Plotly = (await import('plotly.js-dist-min')).default
    const y = data.features.map(f => `Syl ${f}`)
    const text = data.q.map(row => row.map(stars))

    Plotly.react(heatmapRef.current, [{
      z: data.r,
      x: data.measures,
      y,
      text: text as unknown as string[],
      customdata: data.q as unknown as number[],
      type: 'heatmap' as const,
      zmin: -1,
      zmax: 1,
      zmid: 0,
      colorscale: [[0, '#3b82f6'], [0.5, '#161616'], [1, '#ef4444']],
      texttemplate: '%{text}',
      textfont: { color: '#f5f5f5', size: 11 },
      colorbar: {
        title: { text: data.method === 'spearman' ? 'ρ' : 'r', font: { color: '#888' } },
        tickfont: { color: '#888', size: 10 },
        thickness: 12,
      },
      hovertemplate: '%{y} × %{x}<br>r = %{z:.2f}<br>q = %{customdata:.3g}<extra></extra>',
      xgap: 1,
      ygap: 1,
    } as Plotly.Data], {
      paper_bgcolor: 'transparent',
      plot_bgcolor: 'transparent',
      font: { color: '#888' },
      xaxis: { tickfont: { color: '#aaa', size: 10 }, tickangle: -35, side: 'bottom', automargin: true },
      yaxis: { tickfont: { color: '#aaa', size: 10 }, autorange: 'reversed', automargin: true },
      margin: { t: 8, r: 20, b: 40, l: 40 },
      height: Math.max(360, data.features.length * 22 + 140),
    }, { displayModeBar: false, responsive: true })
  }

  const samples = status?.samples
  const measures = status?.measures ?? []
  const canRun = !!status?.analysis_ready && !!samples && measures.length > 0 && !running

  const hits = results
    ? results.features.flatMap((f, i) =>
        results.measures.map((m, j) => ({ f, m, r: results.r[i][j], q: results.q[i][j], n: results.n[i][j] }))
      ).filter(h => h.q != null && h.q < 0.05).sort((a, b) => (a.q ?? 1) - (b.q ?? 1))
    : []

  return (
    <div className={cStyles.container}>
      <h2 className={styles.heading}>Correlate</h2>
      <p className={styles.description}>
        Link each animal's syllable usage to other measurements, such as behavioral assay scores,
        lesion volume or histology. A sample sheet ties recording sessions to animals; measures
        tables hold one row per animal.
      </p>

      {status && !status.analysis_ready && (
        <p className={cStyles.notice}>
          Syllable statistics aren't computed yet. Run Compute Analysis in the Analyze step before correlating.
        </p>
      )}

      {problems.length > 0 && (
        <div className={cStyles.problems}>
          <strong>That file couldn't be loaded:</strong>
          <ul>{problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
        </div>
      )}

      {/* Sample sheet */}
      <section className={cStyles.section}>
        <div className={cStyles.sectionHeader}>
          <h3 className={cStyles.sectionTitle}>Sample sheet</h3>
          <div className={cStyles.headerBtns}>
            <button className={cStyles.secondaryBtn} onClick={buildFromIndex}
              title="One row per session: session name, ear tag (SubjectName), timepoint if the name shows it, and group">
              Build from index
            </button>
            <button className={cStyles.secondaryBtn}
              onClick={() => postTable('samples', 'Choose a sample sheet')}>
              {samples ? 'Replace' : 'Load CSV'}
            </button>
          </div>
        </div>
        {built && samples?.path && (
          <div className={cStyles.notice}>
            Built from the index and saved to <code>{samples.path}</code>.{' '}
            {built.missing > 0
              ? <>{built.missing} of {samples.n_sessions} sessions have no timepoint yet. Fill in the <code>timepoint</code> column (BSL, 7DPI, 30DPI), save, then reload.</>
              : <>Timepoints were read from the session names; check they look right.</>}
            <div className={cStyles.noticeBtns}>
              <button className={cStyles.secondaryBtn} onClick={() => window.moseq.openPath(samples.path!)}>Open file</button>
              <button className={cStyles.secondaryBtn} onClick={reloadSheet}>Reload</button>
            </div>
          </div>
        )}
        {samples ? (
          <>
            <p className={cStyles.meta}>
              {samples.n_sessions} sessions · {samples.n_animals} animals
              {samples.timepoints.length > 0 && <> · timepoints: {samples.timepoints.join(', ')}</>}
            </p>
            <div className={cStyles.tableWrap}>
              <table className={cStyles.table}>
                <thead>
                  <tr>{samples.columns.map(c => <th key={c}>{c}</th>)}</tr>
                </thead>
                <tbody>
                  {samples.preview.map((row, i) => (
                    <tr key={i}>{row.map((v, j) => <td key={j}>{v ?? ''}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
            {samples.n_sessions > samples.preview.length && (
              <p className={cStyles.hint}>Showing the first {samples.preview.length} rows.</p>
            )}
          </>
        ) : (
          <p className={cStyles.hint}>
            One row per recording session. Required columns: <code>session</code> (session name
            or uuid from the index) and <code>animal_id</code>. Optional: <code>timepoint</code>,{' '}
            <code>group</code>, and any other covariates. <strong>Build from index</strong> fills in
            sessions and ear tags for you.
          </p>
        )}
      </section>

      {/* Measures */}
      <section className={cStyles.section}>
        <div className={cStyles.sectionHeader}>
          <h3 className={cStyles.sectionTitle}>Measures</h3>
          <button className={cStyles.secondaryBtn}
            onClick={() => postTable('measures', 'Choose a measures table')}>
            Add table
          </button>
        </div>
        {measures.length > 0 ? (
          <ul className={cStyles.measureList}>
            {measures.map(m => (
              <li key={m.name} className={cStyles.measureItem}>
                <div>
                  <div className={cStyles.measureName}>{m.name}</div>
                  <div className={cStyles.meta}>
                    {m.n_animals} animals{m.has_timepoint ? ' · per timepoint' : ''} · {m.measures.join(', ')}
                  </div>
                </div>
                <button className={cStyles.removeBtn} title="Remove table"
                  onClick={() => removeMeasures(m.name)}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className={cStyles.hint}>
            One row per animal, with an <code>animal_id</code> column and one numeric column per
            measurement. Add a <code>timepoint</code> column if the values were taken at several timepoints.
          </p>
        )}
      </section>

      {/* Run */}
      <section className={cStyles.section}>
        <div className={cStyles.controls}>
          {samples && samples.timepoints.length > 0 && (
            <>
              <label className={cStyles.controlLabel}>Behavior from</label>
              <select className={cStyles.controlSelect} value={timepoint}
                onChange={e => setTimepoint(e.target.value)} disabled={running}>
                {samples.timepoints.map(t => <option key={t} value={t}>{t}</option>)}
              </select>
            </>
          )}
          <label className={cStyles.controlLabel}>Top syllables</label>
          <input type="number" className={cStyles.controlInput} min={2} max={100}
            value={nSyllables} disabled={running}
            onChange={e => setNSyllables(Math.max(2, +e.target.value || 2))} />
          <label className={cStyles.controlLabel}>Method</label>
          <select className={cStyles.controlSelect} value={method} disabled={running}
            onChange={e => setMethod(e.target.value as 'spearman' | 'pearson')}>
            <option value="spearman">Spearman</option>
            <option value="pearson">Pearson</option>
          </select>
        </div>
        <div className={styles.actions}>
          {!running ? (
            <button className={styles.runButton} disabled={!canRun}
              style={canRun ? undefined : { opacity: 0.4, cursor: 'not-allowed' }}
              onClick={runCorrelation}>
              {status?.results ? 'Re-run Correlation' : 'Run Correlation'}
            </button>
          ) : (
            <button className={styles.cancelButton} onClick={() => cancel('correlate')}>Cancel</button>
          )}
        </div>
        {error && <p className={styles.error}>{error}</p>}
        {(running || logs.length > 0) && <LogViewer lines={logs} running={running} />}
      </section>

      {/* Results */}
      {results && (
        <section className={cStyles.section}>
          <h3 className={cStyles.sectionTitle}>Results</h3>
          <p className={cStyles.meta}>
            {results.n_significant} of {results.n_tests} syllable–measure pairs significant at q &lt; 0.05
            {results.timepoint && <> · behavior from {results.timepoint}</>}
            {' '}· {results.method === 'spearman' ? 'Spearman' : 'Pearson'}, FDR within each measure
          </p>
          {results.missing_sessions.length > 0 && (
            <p className={cStyles.notice}>
              {results.missing_sessions.length} session(s) in the sample sheet had no modeled data and were skipped.
            </p>
          )}
          <div ref={heatmapRef} className={cStyles.plot} />
          <p className={cStyles.hint}>* q &lt; 0.05 · ** q &lt; 0.01 · *** q &lt; 0.001</p>

          {hits.length > 0 && (
            <div className={cStyles.tableWrap}>
              <table className={cStyles.table}>
                <thead>
                  <tr><th>Syllable</th><th>Measure</th><th>r</th><th>q</th><th>n</th></tr>
                </thead>
                <tbody>
                  {hits.map(h => (
                    <tr key={`${h.f}-${h.m}`}>
                      <td>{h.f}</td>
                      <td>{h.m}</td>
                      <td className={(h.r ?? 0) > 0 ? cStyles.pos : cStyles.neg}>{h.r?.toFixed(2)}</td>
                      <td>{h.q != null ? h.q.toPrecision(2) : ''}</td>
                      <td>{h.n}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
