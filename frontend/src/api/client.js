/**
 * API 工具函数
 * BASE_URL 在开发时由 Vite 代理，生产时直接请求后端
 */

const BASE_URL = ''

/**
 * SSE 流式对话
 * @param {string} query - 用户消息
 * @param {string} sessionId - 会话 ID
 * @param {Object} handlers - 事件处理回调
 */
export async function streamChat(query, sessionId, handlers = {}) {
  const {
    onUserMessage,
    onTodoList,
    onSummary,
    onToolCall,
    onToolResult,
    onAnswerDelta,
    onAnswer,
    onError,
    onEnd,
  } = handlers

  const response = await fetch(`${BASE_URL}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, session_id: sessionId }),
  })

  if (!response.ok) {
    const err = await response.text()
    onError?.({ content: `请求失败: ${response.status} ${err}` })
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() // 保留可能不完整的最后一行

    let currentEvent = null
    let currentData = null

    for (const line of lines) {
      if (line.startsWith('event: ')) {
        currentEvent = line.slice(7).trim()
      } else if (line.startsWith('data: ')) {
        currentData = line.slice(6).trim()
      } else if (line === '' && currentEvent && currentData) {
        try {
          const payload = JSON.parse(currentData)
          switch (currentEvent) {
            case 'user_message': onUserMessage?.(payload); break
            case 'todo_list':    onTodoList?.(payload); break
            case 'summary':      onSummary?.(payload); break
            case 'tool_call':    onToolCall?.(payload); break
            case 'tool_result':  onToolResult?.(payload); break
            case 'answer_delta': onAnswerDelta?.(payload); break
            case 'answer':       onAnswer?.(payload); break
            case 'error':        onError?.(payload); break
            case 'end':          onEnd?.(payload); break
          }
        } catch (e) {
          // JSON 解析失败（keepalive 注释等），忽略
        }
        currentEvent = null
        currentData = null
      }
    }
  }
}

/**
 * 清除会话历史
 */
export async function clearSession(sessionId) {
  await fetch(`${BASE_URL}/api/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' })
}

/** 会话列表（含 title、时间） */
export async function fetchConversations() {
  const r = await fetch(`${BASE_URL}/api/sessions`)
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

/** 某会话的全部消息（刷新页面后还原聊天记录） */
export async function fetchSessionMessages(sessionId) {
  const r = await fetch(`${BASE_URL}/api/sessions/${encodeURIComponent(sessionId)}/messages`)
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}
