import React from 'react'

export default function Technology() {
  return (
    <div className="page-fade-in">
      {/* Technology Hero Section */}
      <section className="product-tile-dark tech-hero-section">
        <div className="tile-content">
          <span className="tile-tagline">DOC-OC v2</span>
          <h1 className="display-xl hero-display">Architecture & Benchmarks</h1>
          <p className="tile-lead" style={{ maxWidth: 740 }}>
            A vision-language model reads the marksheet. Review its output against the source document before relying on any extracted fields.
          </p>
        </div>
      </section>

      {/* Visual Flowchart representation - The 3 Pillars */}
      <section className="product-tile-dark flowchart-section">
        <div className="tile-content">
          <h2 className="display-lg">How extraction works</h2>
          <p className="tile-lead" style={{ maxWidth: 640 }}>
            The workspace shows timing for the stages reported by the extraction service.
          </p>

          <div className="visual-pipeline">
            <div className="pipeline-step">
              <div className="step-number" style={{ color: '#0ea5e9' }}>01</div>
              <div className="step-title">Image preparation</div>
              <div className="step-desc">
                The service prepares an image for the model. Check that all rows are visible and that small print is readable.
              </div>
              <div style={{ fontSize: 11, fontFamily: 'monospace', color: '#0ea5e9', marginTop: 8 }}>
                pipeline/preprocess.py
              </div>
            </div>

            <div className="pipeline-arrow">➔</div>

            <div className="pipeline-step">
              <div className="step-number" style={{ color: '#22c55e' }}>02</div>
              <div className="step-title">Field extraction</div>
              <div className="step-desc">
                The model identifies student details, subject rows and results. Similar column headings can lead to incorrect assignments.
              </div>
              <div style={{ fontSize: 11, fontFamily: 'monospace', color: '#22c55e', marginTop: 8 }}>
                pipeline/extract.py
              </div>
            </div>

            <div className="pipeline-arrow">➔</div>

            <div className="pipeline-step">
              <div className="step-number" style={{ color: '#f59e0b' }}>03</div>
              <div className="step-title">Validation and review</div>
              <div className="step-desc">
                The validator checks the response structure and flags potential inconsistencies. A valid structure can still contain incorrect marks.
              </div>
              <div style={{ fontSize: 11, fontFamily: 'monospace', color: '#f59e0b', marginTop: 8 }}>
                pipeline/validate.py
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="product-tile-dark specs-section">
        <div className="tile-content">
          <h2 className="display-lg">Historical extraction results</h2>
          <p className="tile-lead">
            The saved Phase 1 Gemma run returned records for all 8 documents. A review against the originals found the following field matches.
            These counts describe that run only. Performance and latency can vary with the input, model and deployment.
          </p>
          <div className="stats-grid">
            {[
              ['3/8', 'Boards'], ['5/8', 'Candidate names'], ['5/8', 'Identifiers'], ['26/45', 'Numeric subject totals'],
            ].map(([count, label]) => (
              <div className="stat-item" key={label}>
                <span className="stat-num">{count}</span>
                <span className="stat-label">{label}</span>
              </div>
            ))}
          </div>
          <p style={{maxWidth: 760}}>
            The review allowed equivalent board names, ignored capitalization and repeated spaces in names,
            and used the printed Unique ID for CISCE. Subject totals include additional scored subjects and exclude
            component papers, headings and grade-only rows. Extra predicted rows received no penalty, so check for them separately.
          </p>
        </div>
      </section>
    </div>
  )
}
