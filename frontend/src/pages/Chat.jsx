import { useState, useRef, useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import styles from '../styles/Chat.module.css'
import { useAuth } from '../context/AuthContext'
import { API_BASE } from '../config'
import { useStoredDay } from '../utils/priceStatus'
import { ArrowRight } from 'lucide-react'
import { IconHeadset } from '@tabler/icons-react'

// **굵게** 를 <strong>으로 바꾼다 (LLM이 강조 표시를 자주 써서)
function renderInline(text) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4
      ? <strong key={i}>{part.slice(2, -2)}</strong>
      : part
  )
}

function renderMarkdown(text) {
  const lines = text.split('\n')
  const elements = []
  let key = 0

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]

    if (line.startsWith('### ')) {
      elements.push(<h3 key={key++} className={styles.mdH3}>{renderInline(line.slice(4))}</h3>)
    } else if (line.startsWith('## ')) {
      elements.push(<h2 key={key++} className={styles.mdH2}>{renderInline(line.slice(3))}</h2>)
    } else if (line.startsWith('# ')) {
      elements.push(<h2 key={key++} className={styles.mdH2}>{renderInline(line.slice(2))}</h2>)
    } else if (/^\d+\.\s/.test(line)) {
      const content = line.replace(/^\d+\.\s/, '')
      elements.push(<div key={key++} className={styles.mdOrderedItem}>{renderInline(content)}</div>)
    } else if (line.startsWith('- ')) {
      elements.push(<div key={key++} className={styles.mdItem}>{renderInline(line.slice(2))}</div>)
    } else if (line.trim() === '---') {
      elements.push(<hr key={key++} className={styles.mdHr} />)
    } else if (line.trim() === '') {
      elements.push(<div key={key++} className={styles.mdSpacer} />)
    } else {
      elements.push(<p key={key++} className={styles.mdP}>{renderInline(line)}</p>)
    }
  }

  return elements
}

// 답변에 나온 제품 카드 — 사진 · 어떤 제품인지 한 줄 · 가격 · 누르면 제품 화면으로
function ProductCards({ products, onOpen }) {
  const day = useStoredDay()
  if (!products?.length) return null
  return (
    <div className={styles.cards}>
      {products.map((p, i) => (
        <button key={`${p.id || p.title}-${i}`} className={styles.card} onClick={() => onOpen(p)} disabled={!p.id}
          title={p.id ? '제품 화면에서 자세히 보기' : '제품 화면을 찾지 못했어요'}>
          <span className={styles.cardImgWrap}>
            {p.image ? <img src={p.image} alt="" className={styles.cardImg} loading="lazy" /> : <span className={styles.cardNoImg}>사진 없음</span>}
          </span>
          <span className={styles.cardBody}>
            {p.category && <span className={styles.cardCat}>{p.category}</span>}
            <span className={styles.cardName}>{p.title}</span>
            {p.summary && <span className={styles.cardSummary}>{p.summary}</span>}
            <span className={styles.cardFoot}>
              <span className={styles.cardPrice}>{p.price > 0 ? `${p.price.toLocaleString()}원` : '가격 미정'}</span>
              {p.score > 0 && <span className={styles.cardScore}>★ {Number(p.score).toFixed(1)}{p.reviews ? ` (${p.reviews.toLocaleString()})` : ''}</span>}
            </span>
          </span>
        </button>
      ))}
      {day && <p className={styles.cardsBasis}>가격은 {day} 기준이에요</p>}
    </div>
  )
}

function TypingDots() {
  return (
    <div className={styles.typingDots}>
      <span /><span /><span />
    </div>
  )
}

export default function Chat() {
  const navigate = useNavigate()
  const { isLoggedIn } = useAuth()
  const [messages, setMessages] = useState([])
  // 메인의 AI 상담원 예시 질문을 누르고 오면 입력창에 그 질문을 채워 둔다
  const location = useLocation()
  const [input, setInput] = useState(() => location.state?.q ?? '')
  const [loading, setLoading] = useState(false)
  // 직전 질문에서 서버가 뽑은 조건 (카테고리 · 가격대 · 가구 수)
  const [conditions, setConditions] = useState(null)

  function addMessage(msg) {
    setMessages(prev => [...prev.slice(-39), msg])
  }
  const bottomRef = useRef(null)
  const inputRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  async function send() {
    const query = input.trim()
    if (!query || loading) return

    const history = messages.slice(-4).map(m => ({ role: m.role, content: m.content }))
    addMessage({ role: 'user', content: query })
    setInput('')
    setLoading(true)

    try {
      const res = await fetch(`${API_BASE}/api/insights/analyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query, target: 'b2c', top_k: 8,
          context: conditions,
          // 최근 대화 4개(질문·답변)만 보내서 LLM이 앞 대화를 이해하게 한다
          history,
        }),
      })
      const data = await res.json()
      if (data.conditions) setConditions(data.conditions)

      addMessage({
        role: 'ai',
        content: data.report || '분석 결과를 가져올 수 없습니다.',
        sources: data.sources ?? [],
        products: data.products ?? [],
      })
    } catch {
      addMessage({
        role: 'ai',
        content: '서버에 연결할 수 없습니다. 잠시 후 다시 시도해주세요.',
        sources: [],
      })
    } finally {
      setLoading(false)
      setTimeout(() => inputRef.current?.focus(), 100)
    }
  }

  function handleKeyDown(e) {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      send()
    }
  }

  return (
    <div className={styles.page}>
      <Navbar />

      <div className={styles.layout}>
        {/* 헤더 */}
        <div className={styles.header}>
          <h1 className={styles.title}>AI 상담원</h1>
          <p className={styles.subtitle}>어떤 제품을 살지 · 언제 살지 · 어떻게 쓰는지 편하게 물어보세요</p>

        </div>

        {/* 메시지 영역 */}
        <div className={styles.messages}>
          {messages.length === 0 && (
            <div className={styles.empty}>
              <div className={styles.emptyIcon}>
                <IconHeadset size={32} stroke={1.5} />
              </div>
              <p className={styles.emptyTitle}>이런 걸 물어볼 수 있어요</p>
              <p className={styles.emptyDesc}>품목 · 모델명 · 우리 집 조건을 같이 적으면 더 정확해요</p>
              <div className={styles.suggestions}>
                {['로봇청소기 실제 후기', '에어컨 여름 구매 타이밍', '비스포크 냉장고 장단점', '공기청정기 어떤 거 살까'].map(s => (
                  <button key={s} className={styles.suggBtn} onClick={() => setInput(s)}>
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <div key={i} className={`${styles.msgRow} ${msg.role === 'user' ? styles.msgRowUser : ''}`}>
              {msg.role === 'ai' && (
                <div className={styles.avatar}>AI</div>
              )}
              <div className={`${styles.bubble} ${msg.role === 'user' ? styles.bubbleUser : styles.bubbleAi}`}>
                {msg.role === 'ai'
                  ? <div className={styles.markdownBody}>{renderMarkdown(msg.content)}</div>
                  : <span>{msg.content}</span>
                }
                {msg.role === 'ai' && (
                  <ProductCards
                    products={msg.products}
                    onOpen={p => navigate(`/report/${encodeURIComponent(p.id)}`, { state: { product: p, category: p.category || '제품' } })}
                  />
                )}
                {msg.role === 'ai' && msg.sources?.length > 0 && (
                  <details className={styles.sources}>
                    <summary className={styles.sourcesSummary}>참고 문서 {msg.sources.length}개</summary>
                    <ul className={styles.sourcesList}>
                      {msg.sources.map(s => (
                        <li key={s.rank} className={styles.sourceItem}>
                          <span className={styles.sourceRank}>[{s.rank}]</span> {s.text.slice(0, 120)}…
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className={styles.msgRow}>
              <div className={styles.avatar}>AI</div>
              <div className={`${styles.bubble} ${styles.bubbleAi}`}>
                <TypingDots />
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* 입력창 */}
        <div className={styles.inputBar}>
          {!isLoggedIn ? (
            <div className={styles.loginGate}>
              <span>로그인하면 AI 상담원과 대화할 수 있어요</span>
              <button className={styles.loginBtn} onClick={() => navigate('/login')}>
               로그인하기 <ArrowRight size="1em" />
              </button>
            </div>
          ) : (
            <div className={styles.inputWrap}>
              <textarea
                ref={inputRef}
                className={styles.input}
                placeholder="예: 비스포크 냉장고 장단점, 로봇청소기 인기 브랜드..."
                value={input}
                rows={1}
                onChange={e => setInput(e.target.value.replace(/[一-鿿㐀-䶿豈-﫿]/g, ''))}
                onKeyDown={handleKeyDown}
              />
              <button
                className={styles.sendBtn}
                onClick={send}
                disabled={!input.trim() || !!loading}
                aria-label="전송"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="22" y1="2" x2="11" y2="13" />
                  <polygon points="22 2 15 22 11 13 2 9 22 2" />
                </svg>
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
