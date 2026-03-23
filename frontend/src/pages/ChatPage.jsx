import { useState, useRef, useEffect, useCallback } from 'react'
import MessageBubble from '../components/MessageBubble.jsx'
import { streamChat, clearSession, fetchConversations, fetchSessionMessages } from '../api/client.js'

function readStoredSessionId() {
  let id = localStorage.getItem('engram_session_id')
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem('engram_session_id', id)
  }
  return id
}

const styles = {
  page: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    overflow: 'hidden',
  },
  messages: {
    flex: 1,
    overflowY: 'auto',
    padding: '20px 16px',
    display: 'flex',
    flexDirection: 'column',
    gap: '10px',
  },
  inputArea: {
    borderTop: '1px solid var(--border)',
    padding: '14px 16px',
    background: 'var(--surface)',
    display: 'flex',
    gap: '10px',
    alignItems: 'flex-end',
  },
  textarea: {
    flex: 1,
    background: 'var(--surface2)',
    border: '1px solid var(--border)',
    borderRadius: '12px',
    padding: '10px 14px',
    color: 'var(--text)',
    fontSize: '14px',
    resize: 'none',
    outline: 'none',
    fontFamily: 'inherit',
    lineHeight: '1.5',
    minHeight: '44px',
    maxHeight: '160px',
    transition: 'border-color 0.15s',
  },
  sendBtn: {
    height: '44px',
    minWidth: '44px',
    background: 'var(--accent)',
    border: 'none',
    borderRadius: '12px',
    color: '#fff',
    fontSize: '18px',
    cursor: 'pointer',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    transition: 'background 0.15s, opacity 0.15s',
    padding: '0 16px',
    flexShrink: 0,
  },
  clearBtn: {
    height: '32px',
    padding: '0 12px',
    background: 'transparent',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    color: 'var(--text-muted)',
    fontSize: '12px',
    cursor: 'pointer',
    flexShrink: 0,
    transition: 'all 0.15s',
  },
  sessionSelect: {
    flex: 1,
    minWidth: 0,
    maxWidth: '280px',
    height: '32px',
    padding: '0 8px',
    borderRadius: '8px',
    border: '1px solid var(--border)',
    background: 'var(--surface2)',
    color: 'var(--text)',
    fontSize: '12px',
  },
  toolbar: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: '10px',
    padding: '6px 16px 0',
    background: 'var(--surface)',
  },
  toolbarRight: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    flexShrink: 0,
  },
  empty: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'center',
    justifyContent: 'center',
    gap: '12px',
    color: 'var(--text-muted)',
  },
  loadHint: {
    fontSize: '12px',
    color: 'var(--text-muted)',
    padding: '0 16px 4px',
  },
}

export default function ChatPage() {
  const [sessionId, setSessionId] = useState(readStoredSessionId)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [conversations, setConversations] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const messagesEndRef = useRef(null)
  const textareaRef = useRef(null)
  const streamingMsgId = useRef(null)
  /** 合并同一帧内多条 answer_delta，减少 setState 次数，仍保持约 60fps 流式观感 */
  const streamDeltaPendingRef = useRef('')
  const streamDeltaRafRef = useRef(null)

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => {
    scrollToBottom()
  }, [messages, scrollToBottom])

  const refreshConversations = useCallback(async () => {
    try {
      const data = await fetchConversations()
      setConversations(data.conversations || [])
    } catch {
      setConversations([])
    }
  }, [])

  const loadHistory = useCallback(async (sid) => {
    setHistoryLoading(true)
    try {
      const data = await fetchSessionMessages(sid)
      const rows = data.messages || []
      setMessages(
        rows.map((m) => ({
          id: `db-${m.id}`,
          role: m.role === 'ai' ? 'ai' : 'user',
          content: m.content || '',
        })),
      )
    } catch {
      setMessages([])
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  useEffect(() => {
    localStorage.setItem('engram_session_id', sessionId)
  }, [sessionId])

  useEffect(() => {
    loadHistory(sessionId)
    refreshConversations()
  }, [sessionId, loadHistory, refreshConversations])

  const addMessage = (msg) => {
    setMessages((prev) => [...prev, { id: crypto.randomUUID(), ...msg }])
  }

  /** 执行计划 / 步骤状态 插在「当前流式 AI 回复」上方，避免出现在回复气泡下面 */
  const insertBeforeStreamingAi = (msg) => {
    const sid = streamingMsgId.current
    const newMsg = { id: crypto.randomUUID(), ...msg }
    setMessages((prev) => {
      if (!sid) return [...prev, newMsg]
      const idx = prev.findIndex((m) => m.id === sid)
      if (idx === -1) return [...prev, newMsg]
      return [...prev.slice(0, idx), newMsg, ...prev.slice(idx)]
    })
  }

  const flushStreamDeltaBuffer = useCallback(() => {
    if (streamDeltaRafRef.current != null) {
      cancelAnimationFrame(streamDeltaRafRef.current)
      streamDeltaRafRef.current = null
    }
    const chunk = streamDeltaPendingRef.current
    streamDeltaPendingRef.current = ''
    if (!chunk || !streamingMsgId.current) return
    const sid = streamingMsgId.current
    setMessages((prev) =>
      prev.map((m) =>
        m.id === sid ? { ...m, content: (m.content || '') + chunk } : m,
      ),
    )
  }, [])

  const scheduleStreamDelta = useCallback((text) => {
    if (!text || !streamingMsgId.current) return
    streamDeltaPendingRef.current += text
    if (streamDeltaRafRef.current != null) return
    streamDeltaRafRef.current = requestAnimationFrame(() => {
      streamDeltaRafRef.current = null
      const chunk = streamDeltaPendingRef.current
      streamDeltaPendingRef.current = ''
      if (!chunk || !streamingMsgId.current) return
      const sid = streamingMsgId.current
      setMessages((prev) =>
        prev.map((m) =>
          m.id === sid ? { ...m, content: (m.content || '') + chunk } : m,
        ),
      )
    })
  }, [])

  const finalizeStreamingMsg = (finalContent) => {
    if (!streamingMsgId.current) return
    setMessages((prev) =>
      prev.map((m) =>
        m.id === streamingMsgId.current ? { ...m, content: finalContent, streaming: false } : m,
      ),
    )
    streamingMsgId.current = null
  }

  const sendMessage = async () => {
    const query = input.trim()
    if (!query || streaming) return

    setInput('')
    setStreaming(true)
    textareaRef.current?.focus()

    addMessage({ role: 'user', content: query })

    streamDeltaPendingRef.current = ''
    if (streamDeltaRafRef.current != null) {
      cancelAnimationFrame(streamDeltaRafRef.current)
      streamDeltaRafRef.current = null
    }

    const aiMsgId = crypto.randomUUID()
    streamingMsgId.current = aiMsgId
    setMessages((prev) => [...prev, { id: aiMsgId, role: 'ai', content: '', streaming: true }])

    try {
      await streamChat(query, sessionId, {
        onTodoList: (payload) => {
          insertBeforeStreamingAi({ type: 'plan', title: payload.title, items: payload.items })
        },
        onSummary: (payload) => {
          insertBeforeStreamingAi({ type: 'summary', content: payload.content, step: payload.step })
        },
        onAnswerDelta: (payload) => {
          scheduleStreamDelta(payload.content || '')
        },
        onAnswer: (payload) => {
          flushStreamDeltaBuffer()
          finalizeStreamingMsg(payload.content)
        },
        onError: (payload) => {
          flushStreamDeltaBuffer()
          finalizeStreamingMsg(payload.content)
        },
        onEnd: () => {
          flushStreamDeltaBuffer()
          if (streamingMsgId.current) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === streamingMsgId.current ? { ...m, streaming: false } : m,
              ),
            )
            streamingMsgId.current = null
          }
          setStreaming(false)
          refreshConversations()
        },
      })
    } catch (e) {
      flushStreamDeltaBuffer()
      finalizeStreamingMsg(`请求失败: ${e.message}`)
      setStreaming(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const handleClear = async () => {
    if (streaming) return
    await clearSession(sessionId)
    const newId = crypto.randomUUID()
    localStorage.setItem('engram_session_id', newId)
    setSessionId(newId)
    setMessages([])
    refreshConversations()
  }

  const handleSessionChange = (e) => {
    if (streaming) return
    setSessionId(e.target.value)
  }

  const autoResize = (e) => {
    const el = e.target
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 160) + 'px'
    setInput(el.value)
  }

  const selectOptions = (() => {
    const list = [...conversations]
    if (!list.some((c) => c.session_id === sessionId)) {
      list.unshift({ session_id: sessionId, title: '当前会话（未保存）' })
    }
    return list
  })()

  return (
    <div style={styles.page}>
      <div style={styles.toolbar}>
        <select
          style={styles.sessionSelect}
          value={sessionId}
          onChange={handleSessionChange}
          disabled={streaming}
          title="切换历史会话"
        >
          {selectOptions.map((c) => (
            <option key={c.session_id} value={c.session_id}>
              {(c.title || '对话').slice(0, 40)}
              {c.updated_at ? ` · ${c.updated_at.slice(0, 10)}` : ''}
            </option>
          ))}
        </select>
        <div style={styles.toolbarRight}>
          <button
            style={styles.clearBtn}
            onClick={handleClear}
            disabled={streaming}
            title="清除当前会话历史，开启新对话"
          >
            新对话
          </button>
        </div>
      </div>
      {historyLoading && (
        <div style={styles.loadHint}>正在加载历史记录...</div>
      )}

      <div style={styles.messages}>
        {!historyLoading && messages.length === 0 && (
          <div style={styles.empty}>
            <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.2">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
            <span>开始对话</span>
          </div>
        )}
        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}
        <div ref={messagesEndRef} />
      </div>

      <div style={styles.inputArea}>
        <textarea
          ref={textareaRef}
          style={styles.textarea}
          value={input}
          onChange={autoResize}
          onKeyDown={handleKeyDown}
          placeholder="输入消息，Enter 发送，Shift+Enter 换行..."
          rows={1}
          disabled={streaming}
        />
        <button
          style={{ ...styles.sendBtn, opacity: !input.trim() || streaming ? 0.5 : 1 }}
          onClick={sendMessage}
          disabled={!input.trim() || streaming}
          title="发送"
        >
          {streaming ? (
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="10" strokeDasharray="40" strokeDashoffset="10">
                <animateTransform
                  attributeName="transform"
                  type="rotate"
                  from="0 12 12"
                  to="360 12 12"
                  dur="1s"
                  repeatCount="indefinite"
                />
              </circle>
            </svg>
          ) : (
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
          )}
        </button>
      </div>
    </div>
  )
}
