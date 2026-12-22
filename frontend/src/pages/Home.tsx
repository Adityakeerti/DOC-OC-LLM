import React, { useState } from 'react'

interface HomeProps {
  onNavigateToWorkspace: () => void;
  onNavigateToPipeline: () => void;
}

export default function Home({ onNavigateToWorkspace, onNavigateToPipeline }: HomeProps) {
  const [openFaq, setOpenFaq] = useState<number | null>(null);

  const faqs = [
    {
      q: "Where does my document go?",
      a: "The workspace identifies the extraction service before you upload. If it is on another site, you will see a confirmation prompt. Only upload documents you have permission to share."
    },
    {
      q: "What should I check first?",
      a: "Compare the name, roll number and board with the original. Review every subject row, including additional subjects. Check that each total comes from the right column and that grade-only rows have no invented scores."
    },
    {
      q: "What does a completed extraction mean?",
      a: "The service returned a record. A model can still misread a number or associate a mark with the wrong subject. Arithmetic checks can miss errors when the numbers add up."
    },
    {
      q: "How do I correct an error?",
      a: "Use Edit Fields to correct the record. Subject edits clear overall scores and calculated totals. Review the updated JSON and any warnings before copying it."
    }
  ]

  return (
    <div className="page-fade-in">
      {/* Hero Section - Poster Layout */}
      <section className="product-tile-dark hero-section">
        <div className="tile-content">
          <span className="tile-tagline">DOC-OC v2</span>
          <h1 className="display-xl hero-display">Indian Marksheet Extractor</h1>
          <p className="tile-lead" style={{ maxWidth: 760 }}>
            Extract names, identifiers and marks from a scan or PDF. Check each field against the original before using the JSON.
          </p>
          <div className="hero-actions">
            <button className="btn-primary" onClick={onNavigateToWorkspace}>
              Launch Workspace
            </button>
            <button className="btn-secondary" onClick={onNavigateToPipeline}>
              View benchmark details
            </button>
            <a
              href="https://youtu.be/OsfTcbbgvao"
              target="_blank"
              rel="noopener noreferrer"
              className="btn-secondary"
              style={{
                textDecoration: 'none',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 7,
                color: '#ffffff',
                background: 'rgba(220, 38, 38, 0.25)',
                border: '1px solid rgba(220, 38, 38, 0.5)',
              }}
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="#ef4444">
                <path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/>
              </svg>
              Watch Benchmark Video
            </a>
          </div>

          {/* Premium CSS Interactive Mock Visualization */}
          <div className="hero-visual-container">
            <div className="hero-visual-card">
              <div className="scanner-line-glow"></div>
              <div className="visual-sheet">
                <div className="visual-header-row">
                  <div className="visual-logo-placeholder" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <svg className="logo-spark" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" style={{ color: 'var(--color-accent-blue)' }}>
                      <path d="M12 2L2 7l10 5 10-5-10-5z" />
                      <path d="M2 17l10 5 10-5" />
                      <path d="M2 12l10 5 10-5" />
                    </svg>
                  </div>
                  <div className="visual-header-text">
                    <div className="text-line-thick" style={{ width: 140 }}></div>
                    <div className="text-line-thin" style={{ width: 90 }}></div>
                  </div>
                  <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
                    <span className="nav-badge" style={{ color: '#22c55e', borderColor: 'rgba(34,197,94,0.3)', background: 'rgba(34,197,94,0.1)' }}>
                      Example record
                    </span>
                  </div>
                </div>
                
                {/* Spatial Grounding Row */}
                <div className="visual-avatar-row" style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <div style={{ border: '1px solid #0099ff', borderRadius: 6, padding: '4px 8px', background: 'rgba(0,153,255,0.08)', fontSize: 11, fontFamily: 'monospace', color: '#0099ff' }}>
                    Candidate name
                  </div>
                  <div className="visual-details-lines" style={{ flex: 1 }}>
                    <div className="detail-line" style={{ width: '85%' }}></div>
                    <div className="detail-line short" style={{ width: '55%' }}></div>
                  </div>
                </div>

                {/* Arithmetic Reconciled Table Mock */}
                <div className="visual-table-placeholder">
                  <div className="visual-table-row header">
                    <div className="col" style={{ width: '35%' }}></div>
                    <div className="col" style={{ width: '20%' }}></div>
                    <div className="col" style={{ width: '20%' }}></div>
                    <div className="col" style={{ width: '25%' }}></div>
                  </div>
                  <div className="visual-table-row">
                    <div className="col box-glow-blue" style={{ width: '35%' }}></div>
                    <div className="col box-glow-blue" style={{ width: '20%' }}></div>
                    <div className="col box-glow-blue" style={{ width: '20%' }}></div>
                    <div className="col box-glow-blue" style={{ width: '25%' }}></div>
                  </div>
                  <div className="visual-table-row">
                    <div className="col" style={{ width: '35%' }}></div>
                    <div className="col" style={{ width: '20%' }}></div>
                    <div className="col" style={{ width: '20%' }}></div>
                    <div className="col" style={{ width: '25%' }}></div>
                  </div>
                </div>

                <div style={{ marginTop: 10, display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11, color: 'var(--color-ink-muted)' }}>
                  <span>Example marksheet</span>
                  <span style={{ color: '#22c55e' }}>Review subject totals</span>
                </div>
              </div>
            </div>
          </div>

          <p className="tile-lead">
            In a historical run, all 8 documents completed. Only 26 of 45 numeric subject totals matched the printed marks.
            Check the original even when the workspace shows no warnings.
          </p>
        </div>
      </section>

      <section className="product-tile-dark" style={{ borderTop: '1px solid var(--color-hairline)' }}>
        <div className="tile-content">
          <h2 className="display-lg">Reviewing a marksheet</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, width: '100%', maxWidth: 840, marginTop: 12 }}>
            {faqs.map((faq, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div 
                  key={idx} 
                  style={{
                    background: 'var(--color-surface-1)',
                    border: '1px solid var(--color-hairline)',
                    borderRadius: 12,
                    overflow: 'hidden',
                    transition: 'border-color 0.2s ease'
                  }}
                >
                  <button
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                    style={{
                      width: '100%',
                      padding: '18px 20px',
                      background: 'none',
                      border: 'none',
                      color: 'var(--color-ink)',
                      textAlign: 'left',
                      fontSize: 16,
                      fontWeight: 600,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      cursor: 'pointer'
                    }}
                  >
                    <span>{faq.q}</span>
                    <span style={{ fontSize: 18, color: 'var(--color-accent-blue)', transform: isOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.2s ease' }}>
                      ▼
                    </span>
                  </button>
                  {isOpen && (
                    <div style={{ padding: '0 20px 20px 20px', fontSize: 14, color: 'var(--color-ink-muted)', lineHeight: 1.6, borderTop: '1px solid var(--color-hairline)', paddingTop: 14 }}>
                      {faq.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Overview Interactive Promotion */}
      <section className="product-tile-dark promo-section">
        <div className="tile-content" style={{ alignItems: 'center', textAlign: 'center' }}>
          <h2 className="display-lg">Ready to experience DOC-OC v2?</h2>
          <p className="tile-lead" style={{ maxWidth: 600 }}>
            Try a sample in the workspace or see how extraction quality was measured.
          </p>
          <div style={{ display: 'flex', gap: 12, marginTop: 16 }}>
            <button className="btn-primary" onClick={onNavigateToWorkspace}>
              Launch Workspace
            </button>
            <button className="btn-secondary" onClick={onNavigateToPipeline}>
              View benchmark details
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
