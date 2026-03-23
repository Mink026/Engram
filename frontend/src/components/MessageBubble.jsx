import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const styles = {
  wrapper: {
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
    maxWidth: '780px',
    width: '100%',
    margin: '0 auto',
  },
  userRow: {
    display: 'flex',
    justifyContent: 'flex-end',
  },
  aiRow: {
    display: 'flex',
    justifyContent: 'flex-start',
  },
  userBubble: {
    background: 'var(--user-bg)',
    color: 'var(--text)',
    borderRadius: '18px 18px 4px 18px',
    padding: '10px 16px',
    maxWidth: '72%',
    fontSize: '14px',
    lineHeight: '1.6',
    wordBreak: 'break-word',
  },
  aiBubble: {
    background: 'transparent',
    color: 'var(--text)',
    borderRadius: '4px 18px 18px 18px',
    padding: '10px 16px',
    maxWidth: '90%',
    fontSize: '14px',
    lineHeight: '1.7',
    wordBreak: 'break-word',
  },
  stepBadge: {
    display: 'inline-flex',
    alignItems: 'center',
    gap: '6px',
    background: 'var(--surface2)',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    padding: '5px 12px',
    fontSize: '13px',
    color: 'var(--text-muted)',
    maxWidth: '100%',
  },
  planList: {
    background: 'var(--surface2)',
    border: '1px solid var(--border)',
    borderRadius: '10px',
    padding: '10px 14px',
    fontSize: '13px',
    color: 'var(--text-muted)',
  },
  planItem: {
    padding: '3px 0',
    borderBottom: '1px solid var(--border)',
  },
}

const mdComponents = {
  p: ({ children }) => <p style={{ margin: '0 0 8px' }}>{children}</p>,
  code: ({ inline, children }) =>
    inline
      ? <code style={{ background: 'var(--surface2)', padding: '1px 5px', borderRadius: '4px', fontSize: '13px', fontFamily: 'monospace' }}>{children}</code>
      : <pre style={{ background: 'var(--surface2)', border: '1px solid var(--border)', borderRadius: '8px', padding: '12px', overflowX: 'auto', fontSize: '13px', fontFamily: 'monospace', margin: '8px 0' }}><code>{children}</code></pre>,
  a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--accent)' }}>{children}</a>,
  table: ({ children }) => <div style={{ overflowX: 'auto' }}><table style={{ borderCollapse: 'collapse', width: '100%', fontSize: '13px' }}>{children}</table></div>,
  th: ({ children }) => <th style={{ border: '1px solid var(--border)', padding: '6px 10px', background: 'var(--surface2)', textAlign: 'left' }}>{children}</th>,
  td: ({ children }) => <td style={{ border: '1px solid var(--border)', padding: '6px 10px' }}>{children}</td>,
}

export default function MessageBubble({ message }) {
  const { role, type, content, items, title, step } = message

  if (type === 'plan') {
    return (
      <div style={styles.wrapper}>
        <div style={styles.aiRow}>
          <div style={styles.planList}>
            <div style={{ fontWeight: 600, marginBottom: '6px', color: 'var(--text)' }}>{title || '执行计划'}</div>
            {(items || []).map((item, i) => (
              <div key={i} style={{ ...styles.planItem, borderBottom: i < items.length - 1 ? undefined : 'none' }}>
                {item}
              </div>
            ))}
          </div>
        </div>
      </div>
    )
  }

  if (type === 'summary') {
    return (
      <div style={styles.wrapper}>
        <div style={styles.aiRow}>
          <div style={styles.stepBadge}>
            <span style={{ color: 'var(--accent)', fontSize: '12px' }}>●</span>
            {content}
          </div>
        </div>
      </div>
    )
  }

  if (role === 'user') {
    return (
      <div style={styles.wrapper}>
        <div style={styles.userRow}>
          <div style={styles.userBubble}>{content}</div>
        </div>
      </div>
    )
  }

  // AI 消息 - 支持流式 + Markdown
  return (
    <div style={styles.wrapper}>
      <div style={styles.aiRow}>
        <div style={styles.aiBubble}>
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={mdComponents}>
            {content || ''}
          </ReactMarkdown>
          {!content && (
            <span style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>正在思考...</span>
          )}
        </div>
      </div>
    </div>
  )
}
