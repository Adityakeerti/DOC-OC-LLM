import React, { useState, useEffect } from 'react'
import Home from './Home'
import Workspace, { ExtractionResult, StudentInfo, Subject } from './Workspace'
import Technology from './Technology'
import Developer from './Developer'

import { backend } from '../backend'

export default function App() {
  const [currentPage, setCurrentPage] = useState<'overview' | 'workspace' | 'pipeline' | 'developer'>('overview')
  const [uploadCount, setUploadCount] = useState<number>(0)
  const [file, setFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [isPdf, setIsPdf] = useState<boolean>(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ExtractionResult | null>(null)
  const [editable, setEditable] = useState(false)
  // Keep the original response immutable while the table and export share one draft.
  const [draft, setDraft] = useState<ExtractionResult['data'] | null>(null)
  const [marksEdited, setMarksEdited] = useState(false)
  const [elapsedTime, setElapsedTime] = useState<number>(0)

  useEffect(() => {
    return () => {
      if (previewUrl?.startsWith('blob:')) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  // Timer for loading feedback
  useEffect(() => {
    let interval: number | undefined
    if (loading) {
      const startTime = Date.now()
      interval = window.setInterval(() => {
        setElapsedTime(Date.now() - startTime)
      }, 100)
    } else {
      setElapsedTime(0)
    }
    return () => clearInterval(interval)
  }, [loading])

  const processFile = async (selectedFile: File) => {
    if (backend.kind === 'disabled' || (backend.external &&
      !window.confirm(`Send this document to ${backend.destination}? It may contain personal information.`))) {
      setLoading(false)
      return
    }
    setFile(selectedFile)
    const isPdfFile = selectedFile.type === 'application/pdf' || selectedFile.name.toLowerCase().endsWith('.pdf')
    setIsPdf(isPdfFile)
    
    // Create immediate local object URL for preview
    const previewFile = isPdfFile ? selectedFile.slice(0, selectedFile.size, 'application/pdf') : selectedFile
    const localUrl = URL.createObjectURL(previewFile)
    setPreviewUrl(localUrl)

    setLoading(true)
    setError(null)
    setResult(null)
    setEditable(false)

    try {
      let resJson: ExtractionResult

      if (backend.kind === 'api') {
        const form = new FormData()
        form.append('file', selectedFile)

        const response = await fetch(backend.destination, {
          redirect: 'error',
          method: 'POST',
          body: form,
        })

        if (!response.ok) {
          const errJson = await response.json().catch(() => ({}))
          throw new Error(errJson.detail || `Server responded with ${response.status}: ${response.statusText}`)
        }

        resJson = await response.json()
      } else {
        const { Client } = await import('@gradio/client')
        const client = await Client.connect(backend.space)
        const prediction = await client.predict('/process', { file_input: selectedFile })
        const raw = Array.isArray(prediction.data) ? prediction.data[0] : prediction.data
        if (raw?.error) throw new Error(String(raw.error))
        resJson = raw
      }

      if (!resJson?.data || typeof resJson.data !== 'object' || Array.isArray(resJson.data)) {
        throw new Error('The extraction service returned no marksheet data.')
      }

      // If backend returned high-res rasterized preview (especially for PDFs or auto-rotated photos), use it!
      if (resJson.image_preview) {
        setPreviewUrl(resJson.image_preview)
      }

      setDraft(null)
      setMarksEdited(false)
      setResult(resJson)
      setUploadCount(prev => prev + 1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to connect to the extraction service.')
    } finally {
      setLoading(false)
    }
  }

  // Preloaded sample loader
  const runSample = async (filename: string, label: string) => {
    setLoading(true)
    setError(null)
    setResult(null)
    const sampleUrl = `/dataset/${filename}`
    setPreviewUrl(sampleUrl)
    setIsPdf(filename.toLowerCase().endsWith('.pdf'))
    try {
      const resp = await fetch(sampleUrl)
      if (!resp.ok) {
        throw new Error(`Sample file ${filename} not found in /dataset directory.`)
      }
      const blob = await resp.blob()
      const sampleFile = new File([blob], filename, { type: blob.type || 'image/jpeg' })
      await processFile(sampleFile)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error fetching sample.')
      setLoading(false)
    }
  }

  const onDragOver = (e: React.DragEvent) => {
    e.preventDefault()
  }

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault()
    if (loading) return
    const droppedFiles = e.dataTransfer.files
    if (droppedFiles && droppedFiles.length > 0) {
      processFile(droppedFiles[0])
    }
  }

  const onFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (loading) return
    const selected = e.target.files
    if (selected && selected.length > 0) {
      processFile(selected[0])
      e.target.value = ''
    }
  }

  const dataObj = draft ?? result?.data ?? {}

  const handleCellChange = (idx: number, key: keyof Subject, val: string) => {
    // Retain partially typed decimals. The export validates before converting them.
    const updated = dataObj.subjects?.map((row, index) =>
      index === idx ? { ...row, [key]: val === '' ? null : val,
        ...(row.total_evidence ? { total_evidence: null } : {}),
      } : row
    )
    setMarksEdited(true)
    setDraft({
      ...dataObj,
      subjects: updated,
      calculated: null,
      result: dataObj.result && {
        ...dataObj.result, total_obtained: null, maximum_marks: null, percentage: null, cgpa: null,
      },
    })
  }

  const handleInfoChange = (key: keyof StudentInfo | 'status', val: string) => {
    setDraft(key === 'status'
      ? { ...dataObj, result: { ...dataObj.result, status: val || null } }
      : { ...dataObj, student_info: { ...dataObj.student_info, [key]: val || null } })
  }

  return (
    <div className="landing-container">
      {/* Global Pinned Navbar */}
      <nav className="global-nav">
        <div className="nav-title" onClick={() => setCurrentPage('overview')} style={{ cursor: 'pointer' }}>
          <svg className="nav-logo-svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" style={{ marginRight: 8, color: 'var(--color-accent-blue)', display: 'inline-block', verticalAlign: 'middle' }}>
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="16" y1="13" x2="8" y2="13" />
            <line x1="16" y1="17" x2="8" y2="17" />
          </svg>
          <span style={{ fontWeight: 600, letterSpacing: -0.5 }}>DOC-OC</span>
          <span className="nav-badge" style={{ color: '#22c55e', borderColor: 'rgba(34,197,94,0.3)', background: 'rgba(34,197,94,0.1)' }}>
            v2.0
          </span>
        </div>

        <div className="nav-links">
          <button onClick={() => setCurrentPage('overview')} className={`nav-tab-btn ${currentPage === 'overview' ? 'active' : ''}`}>
            Overview
          </button>
          <button onClick={() => setCurrentPage('workspace')} className={`nav-tab-btn ${currentPage === 'workspace' ? 'active' : ''}`}>
            Workspace
          </button>
          <button onClick={() => setCurrentPage('pipeline')} className={`nav-tab-btn ${currentPage === 'pipeline' ? 'active' : ''}`}>
            Architecture & Benchmarks
          </button>
          <button onClick={() => setCurrentPage('developer')} className={`nav-tab-btn ${currentPage === 'developer' ? 'active' : ''}`}>
            API & Docs
          </button>
        </div>

        <div>
          {currentPage !== 'workspace' ? (
            <button className="btn-primary" onClick={() => setCurrentPage('workspace')}>
              Launch Workspace
            </button>
          ) : (
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span style={{ fontSize: 11, color: '#38bdf8', background: 'rgba(56,189,248,0.1)', padding: '4px 8px', borderRadius: 4, fontWeight: 600, border: '1px solid rgba(56,189,248,0.2)' }}>
                {backend.kind === 'space' ? 'Hugging Face' : backend.kind === 'api' ? 'API' : 'Uploads disabled'}
              </span>
              <a
                href="https://youtu.be/OsfTcbbgvao"
                target="_blank"
                rel="noopener noreferrer"
                style={{
                  fontSize: 11,
                  color: '#ffffff',
                  background: '#dc2626',
                  padding: '4px 10px',
                  borderRadius: 4,
                  fontWeight: 600,
                  textDecoration: 'none',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  boxShadow: '0 2px 6px rgba(220, 38, 38, 0.3)'
                }}
                title="Watch local benchmark video on YouTube"
              >
                <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M8 5v14l11-7z"/>
                </svg>
                Benchmark Video
              </a>
            </div>
          )}
        </div>
      </nav>

      {/* Main Content Router */}
      <main className="main-content">
        {currentPage === 'overview' && (
          <Home 
            onNavigateToWorkspace={() => setCurrentPage('workspace')}
            onNavigateToPipeline={() => setCurrentPage('pipeline')}
          />
        )}

        {currentPage === 'workspace' && (
          <Workspace
            uploadCount={uploadCount}
            file={file}
            previewUrl={previewUrl}
            isPdf={isPdf}
            loading={loading}
            error={error}
            result={result && draft ? { ...result, data: draft } : result}
            marksEdited={marksEdited}
            editable={editable}
            setEditable={setEditable}
            processFile={processFile}
            runSample={runSample}
            onDragOver={onDragOver}
            onDrop={onDrop}
            onFileChange={onFileChange}
            handleCellChange={handleCellChange}
            handleInfoChange={handleInfoChange}
            elapsedTime={elapsedTime}
          />
        )}

        {currentPage === 'pipeline' && (
          <Technology />
        )}

        {currentPage === 'developer' && (
          <Developer />
        )}
      </main>

      {/* Global Footer */}
      <footer className="global-footer">
        <div className="footer-content">
          <p>© {new Date().getFullYear()} DOC-OC v2 — Universal Indian Marksheet & Academic Credential Extraction Engine.</p>
          <p style={{ fontSize: 12, color: 'var(--color-ink-muted)' }}>
            Review extracted data against the original document before use.
          </p>
          <div className="footer-links">
            <a href="https://youtu.be/OsfTcbbgvao" target="_blank" rel="noopener noreferrer" className="text-link" style={{ color: '#ef4444', fontWeight: 500 }}>
              YouTube Benchmark Video
            </a>
            <span className="bullet-divider">•</span>
            <a href="https://adityakeerti.vercel.app" target="_blank" rel="noopener noreferrer" className="text-link">Developer Portfolio</a>
            <span className="bullet-divider">•</span>
            <a href="https://github.com/Adityakeerti/DOC-OC-LLM" target="_blank" rel="noopener noreferrer" className="text-link">GitHub Source</a>
            <span className="bullet-divider">•</span>
            <a href="mailto:adityacodes404@gmail.com" className="text-link">Contact Aditya Keerti</a>
          </div>
        </div>
      </footer>
    </div>
  )
}
