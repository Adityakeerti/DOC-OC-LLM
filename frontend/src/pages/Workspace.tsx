import React, { useState } from 'react'
export interface ExtractionResult {
  data: {
    student_name?: string
    roll_number?: string
    mother_name?: string
    father_name?: string
    institution_name?: string
    board_name?: string
    examination_year?: number | string
    subjects?: Array<{
      name?: string
      marks_theory?: number | string
      marks_practical?: number | string
      total_obtained?: number | string
      max_marks?: number | string
      grade?: string
    }>
    total_obtained?: number | string
    max_marks?: number | string
    percentage?: number | string
    result?: string
    [key: string]: any
  }
  warnings?: string[]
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
  detectedBoard?: string
  editable: boolean
  setEditable: (editable: boolean) => void
  localSubjects: any[]
  localInfo: any
  processFile: (selectedFile: File) => void
  runSample: (filename: string, sampleLabel: string) => void
  onDragOver: (e: React.DragEvent) => void
  onDrop: (e: React.DragEvent) => void
  onFileChange: (e: React.ChangeEvent<HTMLInputElement>) => void
  handleCellChange: (idx: number, key: string, val: string) => void
  handleInfoChange: (key: string, val: string) => void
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
  detectedBoard,
  editable,
  setEditable,
  localSubjects,
  localInfo,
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
  const warnings = [...(result?.warnings ?? [])]
  if (marksEdited) {
    warnings.push('Subjects were edited. Overall marks and percentage have been cleared. Check the original document before using this record.')
  }
  let invalidMarks = false
  const subjects = result?.data.subjects?.map(subject => {
    const row: Record<string, unknown> = { ...subject }
    for (const key of ['theory', 'practical', 'total', 'max_marks']) {
      const value = row[key]
      if (value == null) continue
      if (!/^\d+(?:\.\d+)?$/.test(String(value)) || !Number.isFinite(Number(value))) {
        invalidMarks = true
        warnings.push(`${row.name}: enter a non-negative number or leave ${key} blank.`)
      } else {
        row[key] = Number(value)
      }
    }
    const { theory, practical, total, max_marks } = row
    if (typeof theory === 'number' && typeof practical === 'number' && typeof total === 'number'
      && Math.abs(theory + practical - total) > 0.000001) {
      warnings.push(`${row.name}: ${theory} + ${practical} does not equal ${total}.`)
    }
    if (typeof total === 'number' && typeof max_marks === 'number' && total > max_marks) {
      warnings.push(`${row.name}: the total exceeds the maximum.`)
    }
    return row
  })
  const exportJson = invalidMarks || !result ? null : JSON.stringify({
    data: { ...result.data, subjects }, warnings, timing: result.timing,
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
            </div>
          </div>

          {loading && (
            <div className="review-notices" style={{ marginTop: 20 }}>
              <span role="status">Waiting for extraction results…</span>{' '}
              <span role="timer">{(elapsedTime / 1000).toFixed(1)} s elapsed</span>
            </div>
          )}

          {/* ── IDLE / DROPZONE & SAMPLES ── */}
          {!loading && !result && (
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
                        Authority: <strong>{detectedBoard || '–'}</strong> • Examination: <strong>{localInfo.examination_year || '–'}</strong>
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
                        {[
                          { label: 'Candidate Name', key: 'student_name', val: localInfo.student_name },
                          { label: 'Roll Number', key: 'roll_number', val: localInfo.roll_number },
                          { label: 'Date of Birth', key: 'dob', val: localInfo.dob },
                          { label: "Father's Name", key: 'father_name', val: localInfo.father_name },
                          { label: "Mother's Name", key: 'mother_name', val: localInfo.mother_name },
                          { label: 'School / Institution', key: 'institution_name', val: localInfo.institution_name },
                          { label: 'Grand Total Marks', key: 'total_obtained', val: formatTotal(localInfo.total_obtained, localInfo.max_marks) },
                          { label: 'Percentage', key: 'percentage', val: formatPercentage(localInfo.percentage) },
                          { label: 'Result Status', key: 'result', val: localInfo.result },
                        ].map((field, idx) => (
                          <div className="meta-field" key={idx}>
                            <span className="meta-label">{field.label}</span>
                            {editable && field.key !== 'total_obtained' && field.key !== 'percentage' ? (
                              <input 
                                className="edit-input" 
                                value={field.val || ''} 
                                onChange={(e) => handleInfoChange(field.key, e.target.value)} 
                                style={{ fontSize: 13, padding: '4px 8px', marginTop: 2 }}
                              />
                            ) : (
                              <span className="meta-val" style={{ color: field.key === 'result' ? (field.val === 'PASS' ? '#22c55e' : '#ef4444') : 'inherit' }}>
                                {field.val || '–'}
                              </span>
                            )}
                          </div>
                        ))}
                      </div>

                      {/* Subject Marks Table */}
                      <div className="table-wrap" style={{ marginTop: 16 }}>
                        <table>
                          <thead>
                            <tr>
                              <th>Subject</th>
                              <th style={{ textAlign: 'right' }}>Theory</th>
                              <th style={{ textAlign: 'right' }}>Practical</th>
                              <th style={{ textAlign: 'right' }}>Total</th>
                              <th style={{ textAlign: 'right' }}>Max</th>
                              <th style={{ textAlign: 'center' }}>Grade</th>
                            </tr>
                          </thead>
                          <tbody>
                            {localSubjects.map((row, idx) => (
                              <tr key={idx}>
                                <td>
                                  {editable ? (
                                    <input 
                                      className="edit-input" 
                                      value={row.name || ''} 
                                      onChange={(e) => handleCellChange(idx, 'name', e.target.value)} 
                                    />
                                  ) : (
                                    row.name || '–'
                                  )}
                                </td>
                                <td style={{ textAlign: 'right', fontFamily: 'monospace' }}>
                                  {editable ? (
                                    <input 
                                      className="edit-input" 
                                      style={{ width: 60, textAlign: 'right' }} 
                                      value={row.marks_theory ?? ''} 
                                      onChange={(e) => handleCellChange(idx, 'marks_theory', e.target.value)} 
                                    />
                                  ) : (
                                    row.marks_theory ?? '–'
                                  )}
                                </td>
                                <td style={{ textAlign: 'right', fontFamily: 'monospace' }}>
                                  {editable ? (
                                    <input 
                                      className="edit-input" 
                                      style={{ width: 60, textAlign: 'right' }} 
                                      value={row.marks_practical ?? ''} 
                                      onChange={(e) => handleCellChange(idx, 'marks_practical', e.target.value)} 
                                    />
                                  ) : (
                                    row.marks_practical ?? '–'
                                  )}
                                </td>
                                <td style={{ textAlign: 'right', fontFamily: 'monospace', fontWeight: 600, color: '#22c55e' }}>
                                  {editable ? (
                                    <input 
                                      className="edit-input" 
                                      style={{ width: 60, textAlign: 'right' }} 
                                      value={row.total_obtained ?? ''} 
                                      onChange={(e) => handleCellChange(idx, 'total_obtained', e.target.value)} 
                                    />
                                  ) : (
                                    row.total_obtained ?? '–'
                                  )}
                                </td>
                                <td style={{ textAlign: 'right', fontFamily: 'monospace', color: 'var(--color-ink-muted)' }}>
                                  {editable ? (
                                    <input 
                                      className="edit-input" 
                                      style={{ width: 60, textAlign: 'right' }} 
                                      value={row.max_marks ?? ''} 
                                      onChange={(e) => handleCellChange(idx, 'max_marks', e.target.value)} 
                                    />
                                  ) : (
                                    row.max_marks ?? '–'
                                  )}
                                </td>
                                <td style={{ textAlign: 'center' }}>
                                  {editable ? (
                                    <input 
                                      className="edit-input" 
                                      style={{ width: 45, textAlign: 'center' }} 
                                      value={row.grade ?? ''} 
                                      onChange={(e) => handleCellChange(idx, 'grade', e.target.value)} 
                                    />
                                  ) : (
                                    <span style={{ background: 'rgba(255,255,255,0.06)', padding: '2px 6px', borderRadius: 4, fontFamily: 'monospace', fontSize: 12 }}>
                                      {row.grade || '–'}
                                    </span>
                                  )}
                                </td>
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
