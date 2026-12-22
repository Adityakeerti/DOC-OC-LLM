import React, { useState } from 'react'
import { backend } from '../backend'

type Mark = number | string | null

export interface StudentInfo {
  name?: string | null
  roll_no?: string | null
  dob?: string | null
  father_name?: string | null
  mother_name?: string | null
  school_name?: string | null
  unique_id?: string | null
  index_no?: string | null
  enrollment_no?: string | null
}

export interface Subject {
  name?: string | null
  theory?: Mark
  practical?: Mark
  internal_assessment?: Mark
  total?: Mark
  total_evidence?: string | null
  max_marks?: Mark
  grade?: string | null
  category?: string | null
  code?: string | null
  grade_point?: Mark
  credits?: Mark
  term?: string | null
  assessment_status?: string | null
}

interface Totals {
  total_obtained?: Mark
  maximum_marks?: Mark
  percentage?: Mark
}

export interface ExtractionResult {
  data: {
    board?: string | null
    examination?: string | null
    student_info?: StudentInfo | null
    subjects?: Subject[]
    result?: (Totals & {
      status?: string | null
      cgpa?: Mark
      counting_rule?: string | null
    }) | null
    calculated?: (Totals & { basis: string }) | null
  }
  warnings?: string[]
  verification?: {
    status: 'review_required' | 'unverified'
    automation_ready: boolean
    corroborated_subject_totals: number
  }
  timing?: {
    preprocess?: number
    extract?: number
    validate?: number
  }
  image_preview?: string
}

interface WorkspaceProps {
  uploadCount: number
  file: File | null
  previewUrl: string | null
  isPdf: boolean
  loading: boolean
  error: string | null
  result: ExtractionResult | null
  marksEdited: boolean
  editable: boolean
  setEditable: (editable: boolean) => void
  processFile: (selectedFile: File) => void
  runSample: (filename: string, sampleLabel: string) => void
  onDragOver: (e: React.DragEvent) => void
  onDrop: (e: React.DragEvent) => void
  onFileChange: (e: React.ChangeEvent<HTMLInputElement>) => void
  handleCellChange: (idx: number, key: keyof Subject, val: string) => void
  handleInfoChange: (key: keyof StudentInfo | 'status', val: string) => void
  elapsedTime: number
}

const PRELOADED_SAMPLES = [
  { name: 'Synthetic Class X', board: 'CBSE', file: 'demo-cbse.png', tag: 'DEMO' },
  { name: 'Synthetic High School', board: 'UBSE', file: 'demo-state.png', tag: 'DEMO' },
]

function formatPercentage(value?: number | string | null) {
  const text = String(value ?? '').trim()
  if (!text) return '–'
  return /^\d+(?:\.\d+)?$/.test(text) ? text + '%' : text
}

function formatTotal(obtained?: number | string | null, maximum?: number | string | null) {
  if (maximum == null) return String(obtained ?? '–')
  return `${obtained ?? '–'} / ${maximum}`
}

function PdfPreview({ url, expanded = false }: { url: string; expanded?: boolean }) {
  return (
    <object data={url} type="application/pdf" aria-label="Original PDF"
      style={{ width: '100%', height: expanded ? '78vh' : '480px' }}>
      <a href={url} download="original.pdf">Download the PDF to review your document</a>
    </object>
  )
}

export default function Workspace({
  uploadCount,
  file,
  previewUrl,
  isPdf,
  loading,
  error,
  result,
  marksEdited,
  editable,
  setEditable,
  processFile,
  runSample,
  onDragOver,
  onDrop,
  onFileChange,
  handleCellChange,
  handleInfoChange,
  elapsedTime,
}: WorkspaceProps) {
  const [activeTab, setActiveTab] = useState<'records' | 'json'>('records')
  const [jsonCopied, setJsonCopied] = useState(false)
  const [zoom, setZoom] = useState<number>(1)
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false)

  const pdfUrl = isPdf && !result?.image_preview ? previewUrl : null
  const [copyFailed, setCopyFailed] = useState(false)
  const detectedBoard = result?.data.board
  const info = result?.data.student_info ?? {}
  const summary = result?.data.result ?? {}
  const calculated = result?.data.calculated
  const rows = result?.data.subjects ?? []
  const columns: { key: keyof Subject; label: string; optional?: boolean }[] = [
    { key: 'name', label: 'Subject' },
    { key: 'code', label: 'Code', optional: true },
    { key: 'category', label: 'Category', optional: true },
    { key: 'term', label: 'Term', optional: true },
    { key: 'theory', label: 'Theory' },
    { key: 'practical', label: 'Practical' },
    { key: 'internal_assessment', label: 'Internal assessment', optional: true },
    { key: 'total', label: 'Total' },
    { key: 'max_marks', label: 'Max' },
    { key: 'grade', label: 'Grade' },
    { key: 'grade_point', label: 'Grade point', optional: true },
    { key: 'credits', label: 'Credits', optional: true },
    { key: 'assessment_status', label: 'Assessment', optional: true },
  ]
  const visibleColumns = columns.filter(col => editable || !col.optional || rows.some(row => row[col.key] != null))
  const metadata: { label: string; key?: keyof StudentInfo | 'status'; val?: Mark; optional?: boolean }[] = [
    { label: 'Candidate Name', key: 'name', val: info.name },
    { label: 'Roll Number', key: 'roll_no', val: info.roll_no },
    { label: 'Date of Birth', key: 'dob', val: info.dob },
    { label: "Father's Name", key: 'father_name', val: info.father_name },
    { label: "Mother's Name", key: 'mother_name', val: info.mother_name },
    { label: 'School / Institution', key: 'school_name', val: info.school_name },
    { label: 'Unique ID', key: 'unique_id', val: info.unique_id, optional: true },
    { label: 'Index Number', key: 'index_no', val: info.index_no, optional: true },
    { label: 'Enrollment Number', key: 'enrollment_no', val: info.enrollment_no, optional: true },
    { label: 'Grand Total Marks', val: formatTotal(summary.total_obtained, summary.maximum_marks) },
    { label: 'Percentage', val: formatPercentage(summary.percentage) },
    { label: 'CGPA', val: summary.cgpa, optional: true },
    { label: 'Counting rule', val: summary.counting_rule, optional: true },
    { label: 'Result Status', key: 'status', val: summary.status },
  ]
  const warnings = [...(result?.warnings ?? [])]
  if (marksEdited) {
    warnings.push('Subjects were edited. Calculated values and overall scores have been cleared. Check the original document before using this record.')
  }
  let invalidMarks = false
  const subjects = result?.data.subjects?.map(subject => {
    const row: Record<string, unknown> = { ...subject }
    for (const key of ['theory', 'practical', 'internal_assessment', 'total', 'max_marks', 'grade_point', 'credits']) {
      const value = row[key]
      if (value == null) continue
      if (!/^\d+(?:\.\d+)?$/.test(String(value)) || !Number.isFinite(Number(value))) {
        invalidMarks = true
        warnings.push(`${row.name}: enter a non-negative number or leave ${key} blank.`)
      } else {
        row[key] = Number(value)
      }
    }
    const { theory, practical, internal_assessment, total, max_marks } = row
    const components = [theory, practical, internal_assessment].filter((x): x is number => typeof x === 'number')
    if (components.length > 1 && typeof total === 'number'
      && Math.abs(components.reduce((sum, value) => sum + value, 0) - total) > 0.000001) {
      warnings.push(`${row.name}: ${components.join(' + ')} does not equal ${total}.`)
    }
    if (typeof total === 'number' && typeof max_marks === 'number' && total > max_marks) {
      warnings.push(`${row.name}: the total exceeds the maximum.`)
    }
    return row
  })
  const exportJson = invalidMarks || !result ? null : JSON.stringify({
    data: { ...result.data, subjects }, warnings, timing: result.timing,
    verification: result.verification && {
      ...result.verification,
      status: warnings.length ? 'review_required' : result.verification.status,
      corroborated_subject_totals: (subjects ?? []).filter(row => row.total_evidence != null).length,
    },
  }, null, 2)

  const copyJson = async () => {
    if (!exportJson) return
    setCopyFailed(false)
    try {
      await navigator.clipboard.writeText(exportJson)
      setJsonCopied(true)
      setTimeout(() => setJsonCopied(false), 2000)
    } catch {
      setCopyFailed(true)
    }
  }

  const timing = result?.timing || {}
  const stages = [
    { label: 'Preprocessing', seconds: timing.preprocess },
    { label: 'Extraction', seconds: timing.extract },
    { label: 'Validation', seconds: timing.validate },
  ]
  const reported = stages.filter(stage => Number.isFinite(stage.seconds))

  return (
    <div className="page-fade-in">
      <section className="product-tile-dark workspace-config-section">
        <div className="tile-content">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 }}>
            <div>
              <h2 className="display-lg">Marksheet review</h2>
              <p className="tile-lead">Upload one document and compare the extracted fields with the original.</p>
              <p style={{ marginTop: 12, overflowWrap: 'anywhere' }}>
                {backend.kind !== 'disabled' && 'Files are sent to '}<strong>{backend.destination}</strong>
                {backend.external && '. You will be asked to confirm each external upload.'}
              </p>
            </div>
          </div>

          {loading && (
            <div className="review-notices" style={{ marginTop: 20 }}>
              <span role="status">Waiting for extraction results…</span>{' '}
              <span role="timer">{(elapsedTime / 1000).toFixed(1)} s elapsed</span>
            </div>
          )}

          {/* ── IDLE / DROPZONE & SAMPLES ── */}
          {backend.kind !== 'disabled' && !loading && !result && (
            <>
              {/* Dropzone Container */}
              <div className="dropzone-container" style={{ marginTop: 20 }}>
                <label 
                  className="dropzone"
                  onDragOver={onDragOver}
                  onDrop={onDrop}
                >
                  <input 
                    type="file" 
                    onChange={onFileChange}
                    accept=".pdf,image/*"
                    style={{ display: 'none' }}
                  />
                  <div className="upload-icon-wrapper">
                    <svg className="upload-icon-anim" width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                      <polyline points="17 8 12 3 7 8" />
                      <line x1="12" y1="3" x2="12" y2="15" />
                    </svg>
                  </div>
                  <h3 className="dz-title">Drag & drop Indian academic marksheets here</h3>
                  <p className="dz-desc">
                    Select a PDF, JPG or PNG.
                  </p>
                </label>
              </div>

              {/* Preloaded Production Samples */}
              <div className="sample-section" style={{ marginTop: 28 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <span className="sample-title">Synthetic marksheets</span>
                  <span style={{ fontSize: 12, color: 'var(--color-ink-muted)' }}>Click any sample to test instantly</span>
                </div>

                <div className="sample-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))' }}>
                  {PRELOADED_SAMPLES.map((s, idx) => (
                    <div 
                      key={idx} 
                      className="sample-card" 
                      onClick={() => runSample(s.file, s.name)}
                      style={{ cursor: 'pointer', transition: 'all 0.2s ease' }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', marginBottom: 6 }}>
                        <span style={{ fontSize: 11, fontWeight: 600, color: '#0099ff', background: 'rgba(0,153,255,0.1)', padding: '2px 6px', borderRadius: 4 }}>
                          {s.board}
                        </span>
                        <span className="sample-badge">{s.tag}</span>
                      </div>
                      <span className="sample-name" style={{ fontSize: 14, fontWeight: 500 }}>{s.name}</span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* Error Banner */}
          {error && (
            <div className="error-banner" style={{ marginTop: 20 }}>
              <div style={{ fontWeight: 600 }}>Extraction Pipeline Notice</div>
              <div style={{ fontSize: 13, marginTop: 4 }}>{error}</div>
            </div>
          )}

          {/* ── RESULTS WORKSPACE ── */}
          {result && !loading && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20, marginTop: 20, width: '100%' }}>
              
              {reported.length > 0 && (
                <div className="strip" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))' }}>
                  {reported.map(stage => (
                    <div className="cell" key={stage.label}>
                      <div className="cell-label">{stage.label}</div>
                      <div className="cell-val">{stage.seconds} s</div>
                    </div>
                  ))}
                </div>
              )}

              <section role="status" className="review-notices">
                <strong>{warnings.length ? 'Review required' : 'Compare the extracted fields with the document'}</strong>
                {result.verification?.automation_ready === false && (
                  <p>This extraction requires review before import.</p>
                )}
                {warnings.length > 0 && (
                  <ul>{warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul>
                )}
              </section>

              {/* Split Workspace Layout */}
              <div className="result-workspace-split">
                
                <div className="doc-viewport-card">
                  <strong>{result.image_preview ? 'Processed preview' : 'Original document'}</strong>
                  {pdfUrl && (
                    <div className="doc-toolbar">
                      <a href={pdfUrl} download="original.pdf">Download original PDF</a>
                      <button className="doc-tool-btn" onClick={() => setIsFullscreen(true)}>Expand PDF</button>
                    </div>
                  )}
                  {!pdfUrl && (
                    <div className="doc-toolbar">
                      <div className="doc-btn-group">
                        <button
                          className="doc-tool-btn"
                          onClick={() => setZoom(z => Math.max(0.6, parseFloat((z - 0.2).toFixed(1))))}
                          title="Zoom out"
                        >
                          −
                        </button>
                        <span style={{ fontSize: 11, fontFamily: 'monospace', minWidth: 42, textAlign: 'center', color: 'var(--color-ink)' }}>
                          {Math.round(zoom * 100)}%
                        </span>
                        <button
                          className="doc-tool-btn"
                          onClick={() => setZoom(z => Math.min(2.5, parseFloat((z + 0.2).toFixed(1))))}
                          title="Zoom in"
                        >
                          +
                        </button>
                        <button
                          className="doc-tool-btn"
                          onClick={() => setZoom(1)}
                          title="Reset zoom to 100%"
                        >
                          Reset
                        </button>
                      </div>

                      <div className="doc-btn-group">
                        <button
                          className="doc-tool-btn"
                          onClick={() => setIsFullscreen(true)}
                          title="Expand scan to full screen modal for micro-inspection"
                        >
                          ↗ Expand
                        </button>
                      </div>
                    </div>
                  )}

                    <div className="doc-stage">
                      {pdfUrl ? <PdfPreview url={pdfUrl} /> : (result?.image_preview || previewUrl) ? (
                        <div
                          className="doc-canvas-wrapper"
                          style={{
                            transform: `scale(${zoom})`,
                          }}
                        >
                          <img
                            src={result?.image_preview || previewUrl || ''}
                            alt="Marksheet scan"
                            className="doc-scan-img"
                          />

                        </div>
                      ) : (
                        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: 340, color: 'var(--color-ink-muted)', gap: 8 }}>
                          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                            <polyline points="14 2 14 8 20 8" />
                          </svg>
                          <span style={{ fontSize: 13 }}>Original scan preview unavailable</span>
                        </div>
                      )}
                    </div>
                </div>

                {/* Right Side: Tabular Result Sheet */}
                <div className="result-card">
                  <div className="result-header">
                    <div>
                      <h2 style={{ fontSize: 21, fontWeight: 600 }}>Extracted Records</h2>
                      <span style={{ fontSize: 13, color: 'var(--color-ink-muted)' }}>
                        Authority: <strong>{detectedBoard || '–'}</strong> • Examination: <strong>{result.data.examination || '–'}</strong>
                      </span>
                    </div>
                    <div style={{ display: 'flex', gap: 10 }}>
                      <button className="btn-pearl-capsule" disabled={editable && invalidMarks} onClick={() => setEditable(!editable)}>
                        {editable ? 'Lock Fields' : 'Edit Fields'}
                      </button>
                      <button className="btn-primary" onClick={() => window.location.reload()} style={{ fontSize: 13, padding: '6px 14px' }}>
                        Upload New
                      </button>
                    </div>
                  </div>

                  {/* View Tabs */}
                  <div style={{ display: 'flex', gap: 8, borderBottom: '1px solid var(--color-hairline)', paddingBottom: 8, marginBottom: 16 }}>
                    <button 
                      className={`tab-btn ${activeTab === 'records' ? 'active' : ''}`}
                      onClick={() => setActiveTab('records')}
                      style={{ fontSize: 13, padding: '4px 12px' }}
                    >
                      Table & Candidate Records
                    </button>
                    <button 
                      className={`tab-btn ${activeTab === 'json' ? 'active' : ''}`}
                      onClick={() => setActiveTab('json')}
                      style={{ fontSize: 13, padding: '4px 12px' }}
                    >
                      RFC 8259 JSON
                    </button>
                  </div>

                  {activeTab === 'records' && (
                    <>
                      {/* Candidate Metadata Grid */}
                      <div className="metadata-grid">
                        {metadata.filter(field => !field.optional || field.val != null || (editable && field.key)).map(({ label, key, val }) => (
                          <div className="meta-field" key={label}>
                            <span className="meta-label">{label}</span>
                            {editable && key ? (
                              <input
                                className="edit-input"
                                aria-label={label}
                                value={val ?? ''}
                                onChange={(e) => handleInfoChange(key, e.target.value)}
                                style={{ fontSize: 13, padding: '4px 8px', marginTop: 2 }}
                              />
                            ) : (
                              <span className="meta-val">{val === '' ? '–' : val ?? '–'}</span>
                            )}
                          </div>
                        ))}
                      </div>
                      {calculated && (
                        <p>
                          Calculated total {formatTotal(calculated.total_obtained, calculated.maximum_marks)}
                          {calculated.percentage != null && ` (${formatPercentage(calculated.percentage)})`}
                          {' · '}{calculated.basis}
                        </p>
                      )}

                      {/* Subject Marks Table */}
                      <div className="table-wrap" style={{ marginTop: 16 }}>
                        <table>
                          <thead>
                            <tr>
                              {visibleColumns.map(({key, label}) => <th key={key}>{label}</th>)}
                            </tr>
                          </thead>
                          <tbody>
                            {rows.map((row, idx) => (
                              <tr key={idx}>
                                {visibleColumns.map(({key, label}) => (
                                  <td key={key}>
                                    {editable ? (
                                      <input
                                        className="edit-input"
                                        aria-label={`${label} row ${idx + 1}`}
                                        style={{ minWidth: key === 'name' ? 120 : 60 }}
                                        value={row[key] ?? ''}
                                        onChange={(e) => handleCellChange(idx, key, e.target.value)}
                                      />
                                    ) : row[key] ?? '–'}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}

                  {activeTab === 'json' && (
                    <div style={{ background: 'var(--color-surface-2)', borderRadius: 10, padding: 16 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}>
                        <span style={{ fontSize: 12, fontFamily: 'monospace', color: 'var(--color-ink-muted)' }}>
                          {copyFailed ? 'Copy failed. Select the JSON below to copy manually.' : 'Current record and review warnings'}
                        </span>
                        <button className="tab-btn copy-btn" disabled={!exportJson} onClick={copyJson} style={{ color: jsonCopied ? '#22c55e' : 'var(--color-ink)' }}>
                          {jsonCopied ? '✓ Copied' : 'Copy JSON'}
                        </button>
                      </div>
                      <pre style={{ margin: 0, fontFamily: 'monospace', fontSize: 12, lineHeight: 1.5, color: '#a9b1d6', overflowX: 'auto', maxHeight: 420 }}>
                        {exportJson ?? 'Correct invalid marks before exporting.'}
                      </pre>
                    </div>
                  )}

                </div>
              </div>
            </div>
          )}
        </div>
      </section>
      {/* Fullscreen Inspection Modal */}
      {isFullscreen && (result?.image_preview || previewUrl) && (
        <div className="doc-modal-backdrop" onClick={() => setIsFullscreen(false)}>
          <div className="doc-modal-content" onClick={e => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--color-ink)' }}>Document preview</span>
                <span style={{ fontSize: 11, background: 'rgba(34,197,94,0.15)', color: '#22c55e', padding: '2px 8px', borderRadius: 4, fontFamily: 'monospace' }}>
                  {detectedBoard || 'Marksheet Scan'}
                </span>
              </div>
              <button 
                className="doc-tool-btn" 
                onClick={() => setIsFullscreen(false)} 
                style={{ fontSize: 13, padding: '4px 12px' }}
              >
                ✕ Close
              </button>
            </div>
            {pdfUrl ? <PdfPreview url={pdfUrl} expanded /> : (
              <img
                src={result?.image_preview || previewUrl || ''}
                alt="Document Full Resolution"
                style={{ maxWidth: '100%', maxHeight: '82vh', objectFit: 'contain', display: 'block', borderRadius: 8, margin: '0 auto', boxShadow: '0 12px 40px rgba(0,0,0,0.8)' }}
              />
            )}
          </div>
        </div>
      )}
    </div>
  )
}
