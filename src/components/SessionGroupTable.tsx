import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { getBackendUrl } from '../hooks/useBackend'
import styles from './SessionGroupTable.module.css'

interface SessionRow {
  uuid: string
  session_name: string
  subject_name: string
  group: string
  has_index: boolean
}

interface FromTableResult {
  key_column: string
  match_on: 'session_name' | 'subject_name'
  columns: string[]
  group_column: string | null
  assignments: Record<string, string>
  unmatched: string[]
  conflicts: string[]
}

interface Props {
  projectPath: string
  onSaved?: () => void
}

const GROUP_COLORS = ['#60a5fa', '#f59e0b', '#4ade80', '#f87171', '#a78bfa', '#fb923c', '#2dd4bf', '#f472b6']
const DEFAULT_GROUP = 'default'

export function SessionGroupTable({ projectPath, onSaved }: Props) {
  const [rows, setRows] = useState<SessionRow[]>([])
  const [edits, setEdits] = useState<Record<string, string>>({})   // uuid -> group
  const [extraGroups, setExtraGroups] = useState<string[]>([])     // created, not yet used
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [filter, setFilter] = useState('')
  const [groupFilter, setGroupFilter] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [savedAt, setSavedAt] = useState(false)
  const [newGroup, setNewGroup] = useState('')
  const [tableSource, setTableSource] = useState<string | null>(null)
  const [tableResult, setTableResult] = useState<FromTableResult | null>(null)
  const [tableError, setTableError] = useState<string | null>(null)
  const lastClicked = useRef<number | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const url = await getBackendUrl()
      const res = await fetch(`${url}/sessions/list?base_dir=${encodeURIComponent(projectPath)}`)
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body.detail || `Could not load sessions (${res.status})`)
      }
      setRows(await res.json())
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [projectPath])

  useEffect(() => { load() }, [load])

  const groupOf = useCallback((r: SessionRow) => edits[r.uuid] ?? r.group ?? DEFAULT_GROUP, [edits])

  // Every group in use or created, with counts, in first-seen order
  const groups = useMemo(() => {
    const counts = new Map<string, number>()
    rows.forEach(r => counts.set(groupOf(r), (counts.get(groupOf(r)) ?? 0) + 1))
    extraGroups.forEach(g => { if (!counts.has(g)) counts.set(g, 0) })
    return [...counts.entries()].map(([name, count]) => ({ name, count }))
  }, [rows, groupOf, extraGroups])

  const colorOf = useCallback((g: string) => {
    if (g === DEFAULT_GROUP) return '#555'
    const named = groups.map(x => x.name).filter(n => n !== DEFAULT_GROUP)
    return GROUP_COLORS[Math.max(0, named.indexOf(g)) % GROUP_COLORS.length]
  }, [groups])

  const visible = useMemo(() => {
    const q = filter.trim().toLowerCase()
    return rows.filter(r =>
      (!groupFilter || groupOf(r) === groupFilter) &&
      (!q || r.session_name.toLowerCase().includes(q) || r.subject_name.toLowerCase().includes(q))
    )
  }, [rows, filter, groupFilter, groupOf])

  const changed = rows.filter(r => edits[r.uuid] !== undefined && edits[r.uuid] !== r.group).length

  // ── Selection ──────────────────────────────────────────────────────────────

  function toggleRow(index: number, shift: boolean) {
    const uuid = visible[index].uuid
    const anchor = lastClicked.current  // read now: the updater below runs later
    setSelected(prev => {
      const next = new Set(prev)
      if (shift && anchor !== null && anchor < visible.length) {
        const [a, b] = [anchor, index].sort((x, y) => x - y)
        const on = !prev.has(uuid)
        for (let i = a; i <= b; i++) on ? next.add(visible[i].uuid) : next.delete(visible[i].uuid)
      } else {
        next.has(uuid) ? next.delete(uuid) : next.add(uuid)
      }
      return next
    })
    lastClicked.current = index
  }

  const allVisibleSelected = visible.length > 0 && visible.every(r => selected.has(r.uuid))

  function toggleAllVisible() {
    setSelected(prev => {
      const next = new Set(prev)
      visible.forEach(r => allVisibleSelected ? next.delete(r.uuid) : next.add(r.uuid))
      return next
    })
  }

  function selectSubject(subject: string) {
    if (!subject) return
    setSelected(new Set(rows.filter(r => r.subject_name === subject).map(r => r.uuid)))
  }

  // ── Editing ────────────────────────────────────────────────────────────────

  function assign(uuids: Iterable<string>, group: string) {
    const g = group.trim()
    if (!g) return
    setEdits(prev => {
      const next = { ...prev }
      for (const u of uuids) next[u] = g
      return next
    })
    setSavedAt(false)
  }

  function assignSelected(group: string) {
    assign(selected, group)
    setSelected(new Set())
  }

  function addGroup() {
    const g = newGroup.trim()
    if (!g) return
    if (selected.size > 0) assignSelected(g)
    else if (!groups.some(x => x.name === g)) setExtraGroups(prev => [...prev, g])
    setNewGroup('')
  }

  function renameGroup(from: string) {
    const to = window.prompt(`Rename group "${from}" to:`, from)?.trim()
    if (!to || to === from) return
    assign(rows.filter(r => groupOf(r) === from).map(r => r.uuid), to)
    setExtraGroups(prev => prev.map(g => (g === from ? to : g)))
    if (groupFilter === from) setGroupFilter(to)
  }

  function discard() {
    setEdits({})
    setExtraGroups([])
    setTableResult(null)
    setSavedAt(false)
  }

  async function save() {
    setSaving(true)
    try {
      const url = await getBackendUrl()
      const assignments: Record<string, string> = {}
      rows.forEach(r => { assignments[r.uuid] = groupOf(r) })
      const res = await fetch(`${url}/sessions/groups`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_dir: projectPath, assignments }),
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({}))
        throw new Error(body.detail || 'Could not save groups')
      }
      setEdits({})
      setExtraGroups([])
      setTableResult(null)
      setSavedAt(true)
      await load()
      onSaved?.()
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : String(e))
    } finally {
      setSaving(false)
    }
  }

  // ── Fill from a spreadsheet ────────────────────────────────────────────────

  async function fetchFromTable(source: string, groupColumn: string | null) {
    setTableError(null)
    try {
      const url = await getBackendUrl()
      const res = await fetch(`${url}/sessions/groups/from_table`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ base_dir: projectPath, source_path: source, group_column: groupColumn }),
      })
      const body = await res.json()
      if (!res.ok) throw new Error(body.detail || 'Could not read the table')
      setTableResult(body)
    } catch (e) {
      setTableResult(null)
      setTableError(e instanceof Error ? e.message : String(e))
    }
  }

  async function pickTable() {
    const path = await window.moseq.openFile('Choose a sample or behavior sheet with a group column')
    if (!path) return
    setTableSource(path)
    await fetchFromTable(path, null)
  }

  function applyTable() {
    if (!tableResult) return
    setEdits(prev => ({ ...prev, ...tableResult.assignments }))
    setSavedAt(false)
    setTableResult(null)
    setTableSource(null)
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  if (loading) return <div className={styles.loading}>Loading sessions…</div>
  if (loadError && rows.length === 0) return <div className={styles.errorBox}>{loadError}</div>
  if (rows.length === 0) {
    return <div className={styles.loading}>No sessions found yet. Extract some sessions first.</div>
  }

  const staged = !rows[0].has_index
  const nMatched = tableResult ? Object.keys(tableResult.assignments).length : 0

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <h3 className={styles.title}>Groups</h3>
        <span className={styles.muted}>
          {rows.length} session{rows.length !== 1 ? 's' : ''}
          {staged ? ' · saved now, written to the index when Aggregate runs' : ' · saved to moseq2-index.yaml'}
        </span>
      </div>

      {/* Group chips: click to filter, double-click to rename */}
      <div className={styles.chips}>
        <button
          className={`${styles.chip} ${groupFilter === null ? styles.chipActive : ''}`}
          onClick={() => setGroupFilter(null)}
        >
          All <span className={styles.chipCount}>{rows.length}</span>
        </button>
        {groups.map(g => (
          <button
            key={g.name}
            className={`${styles.chip} ${groupFilter === g.name ? styles.chipActive : ''}`}
            style={{ borderColor: colorOf(g.name) }}
            onClick={() => setGroupFilter(groupFilter === g.name ? null : g.name)}
            onDoubleClick={() => renameGroup(g.name)}
            title="Click to filter, double-click to rename"
          >
            <span className={styles.dot} style={{ background: colorOf(g.name) }} />
            {g.name} <span className={styles.chipCount}>{g.count}</span>
          </button>
        ))}
        <div className={styles.newGroup}>
          <input
            className={styles.input}
            value={newGroup}
            onChange={e => setNewGroup(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && addGroup()}
            placeholder={selected.size ? `New group for ${selected.size} selected` : 'New group'}
            spellCheck={false}
          />
          <button className={styles.ghostBtn} onClick={addGroup} disabled={!newGroup.trim()}>
            Add
          </button>
        </div>
      </div>

      {/* Toolbar */}
      <div className={styles.toolbar}>
        <input
          className={`${styles.input} ${styles.search}`}
          value={filter}
          onChange={e => setFilter(e.target.value)}
          placeholder="Filter by session or subject"
          spellCheck={false}
        />
        <button className={styles.ghostBtn} onClick={pickTable}>Fill from spreadsheet…</button>
        <div className={styles.spacer} />
        {changed > 0 && <span className={styles.unsaved}>{changed} unsaved</span>}
        <button className={styles.ghostBtn} onClick={discard} disabled={changed === 0 && extraGroups.length === 0}>
          Discard
        </button>
        <button className={styles.saveBtn} onClick={save} disabled={saving || changed === 0}>
          {saving ? 'Saving…' : savedAt && changed === 0 ? 'Saved ✓' : 'Save groups'}
        </button>
      </div>

      {/* Spreadsheet proposal */}
      {(tableResult || tableError) && (
        <div className={styles.proposal}>
          {tableError && <div className={styles.errorText}>{tableError}</div>}
          {tableResult && (
            <>
              <div className={styles.proposalRow}>
                <span>
                  Matching on <b>{tableResult.key_column}</b> ({tableResult.match_on === 'subject_name' ? 'subject' : 'session'} name).
                  Group column:
                </span>
                <select
                  className={styles.select}
                  value={tableResult.group_column ?? ''}
                  onChange={e => tableSource && fetchFromTable(tableSource, e.target.value || null)}
                >
                  <option value="">Choose…</option>
                  {tableResult.columns.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              {tableResult.group_column && (
                <div className={styles.proposalRow}>
                  <span>
                    {nMatched} of {rows.length} sessions matched
                    {tableResult.unmatched.length > 0 && `, ${tableResult.unmatched.length} not in the table`}
                    {tableResult.conflicts.length > 0 && `, ${tableResult.conflicts.length} with conflicting groups (skipped)`}
                  </span>
                </div>
              )}
              {tableResult.conflicts.length > 0 && (
                <div className={styles.muted}>Conflicts: {tableResult.conflicts.slice(0, 5).join('; ')}</div>
              )}
              <div className={styles.proposalRow}>
                <button className={styles.saveBtn} onClick={applyTable} disabled={nMatched === 0}>
                  Apply to {nMatched} session{nMatched !== 1 ? 's' : ''}
                </button>
                <button className={styles.ghostBtn} onClick={() => { setTableResult(null); setTableError(null) }}>
                  Cancel
                </button>
              </div>
            </>
          )}
          {!tableResult && (
            <button className={styles.ghostBtn} onClick={() => setTableError(null)}>Close</button>
          )}
        </div>
      )}

      {/* Bulk assign bar: always present so rows don't jump when selecting */}
      <div className={`${styles.bulkBar} ${selected.size === 0 ? styles.bulkIdle : ''}`}>
        {selected.size === 0 ? (
          <span>Tick sessions to assign them to a group together.</span>
        ) : (
          <>
            <span>{selected.size} selected — assign to:</span>
            {groups.map(g => (
              <button
                key={g.name}
                className={styles.chip}
                style={{ borderColor: colorOf(g.name) }}
                onClick={() => assignSelected(g.name)}
              >
                <span className={styles.dot} style={{ background: colorOf(g.name) }} />
                {g.name}
              </button>
            ))}
            <div className={styles.spacer} />
            <button className={styles.ghostBtn} onClick={() => setSelected(new Set())}>Clear selection</button>
          </>
        )}
      </div>

      {loadError && <div className={styles.errorText}>{loadError}</div>}

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th className={styles.checkCol}>
                <input type="checkbox" checked={allVisibleSelected} onChange={toggleAllVisible} />
              </th>
              <th>Session</th>
              <th>Subject</th>
              <th>Group</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((row, i) => {
              const g = groupOf(row)
              const isEdited = edits[row.uuid] !== undefined && edits[row.uuid] !== row.group
              return (
                <tr
                  key={row.uuid}
                  className={`${selected.has(row.uuid) ? styles.selectedRow : ''} ${isEdited ? styles.edited : ''}`}
                >
                  <td className={styles.checkCol}>
                    <input
                      type="checkbox"
                      checked={selected.has(row.uuid)}
                      onChange={() => {}}
                      onClick={e => toggleRow(i, e.shiftKey)}
                    />
                  </td>
                  <td className={styles.mono}>{row.session_name}</td>
                  <td className={styles.mono}>
                    {row.subject_name ? (
                      <button
                        className={styles.linkBtn}
                        onClick={() => selectSubject(row.subject_name)}
                        title="Select every session for this subject"
                      >
                        {row.subject_name}
                      </button>
                    ) : '—'}
                  </td>
                  <td>
                    <span className={styles.dot} style={{ background: colorOf(g) }} />
                    <select
                      className={styles.select}
                      value={g}
                      onChange={e => assign([row.uuid], e.target.value)}
                    >
                      {groups.map(x => <option key={x.name} value={x.name}>{x.name}</option>)}
                    </select>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {visible.length === 0 && <div className={styles.loading}>No sessions match the filter.</div>}
      </div>

      <p className={styles.hint}>
        Tip: shift-click to select a range, click a subject to select all its sessions,
        double-click a group to rename it.
      </p>
    </div>
  )
}
