import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import { useAuth } from '../context/AuthContext'
import s from '../styles/B2BAnalysis.module.css'
import { API_BASE } from '../config'
import { ChartBar, CircleCheck, Hourglass, OctagonX, Scale, ThumbsDown, ThumbsUp, TrendingDown, TrendingUp, Wallet } from 'lucide-react'

const SIGNAL_STYLE = {
  buy:     { icon: CircleCheck, color: 'var(--verdict-best)', bg: 'color-mix(in srgb, var(--verdict-best) 12%, transparent)',  border: 'color-mix(in srgb, var(--verdict-best) 30%, transparent)'  },
  wait:    { icon: Hourglass, color: 'var(--warn)', bg: 'color-mix(in srgb, var(--warn) 12%, transparent)', border: 'color-mix(in srgb, var(--warn) 30%, transparent)' },
  avoid:   { icon: OctagonX, color: 'var(--verdict-wait)', bg: 'color-mix(in srgb, var(--verdict-wait) 12%, transparent)', border: 'color-mix(in srgb, var(--verdict-wait) 30%, transparent)' },
  neutral: { icon: ChartBar, color: 'var(--brand)', bg: 'color-mix(in srgb, var(--brand) 12%, transparent)', border: 'color-mix(in srgb, var(--brand) 30%, transparent)' },
}

const FAIRNESS_STYLE = {
  cheap:     { label: '저렴한 편', icon: Wallet, color: 'var(--verdict-best)', bg: 'color-mix(in srgb, var(--verdict-best) 12%, transparent)',  border: 'color-mix(in srgb, var(--verdict-best) 30%, transparent)'  },
  fair:      { label: '적정 가격', icon: Scale, color: 'var(--brand)', bg: 'color-mix(in srgb, var(--brand) 12%, transparent)', border: 'color-mix(in srgb, var(--brand) 30%, transparent)' },
  expensive: { label: '비싼 편',   icon: TrendingUp, color: 'var(--verdict-wait)', bg: 'color-mix(in srgb, var(--verdict-wait) 12%, transparent)', border: 'color-mix(in srgb, var(--verdict-wait) 30%, transparent)' },
}

function fmtP(p) {
  if (!p && p !== 0) return '-'
  if (p >= 10000) return `${Math.round(p / 10000).toLocaleString()}만원`
  return `${p.toLocaleString()}원`
}

// ── Y축 눈금 + 라벨 (공용) ────────────────────────────────────────────────
// 가격 축 눈금 (예: 114만)
const fmtWonTick = v => v >= 10000 ? `${Math.round(v / 10000)}만` : Math.round(v)

function YAxis({ minV, maxV, pX, pY, H, W, axisLabel, tickFormat }) {
  const fmt = tickFormat || Math.round
  const ticks = [maxV, (minV + maxV) / 2, minV]
  return (
    <>
      <text x={pX} y="9" textAnchor="start" fontSize="9" fill="var(--ink-3)">{axisLabel}</text>
      {ticks.map((t, i) => {
        const y = pY + (i / (ticks.length - 1)) * (H - pY * 2)
        return (
          <g key={i}>
            <line x1={pX} y1={y} x2={W} y2={y} stroke="currentColor" strokeOpacity="0.08" strokeWidth="1" vectorEffect="non-scaling-stroke" />
            <text x={pX - 6} y={y + 3} textAnchor="end" fontSize="9" fill="var(--ink-3)">{fmt(t)}</text>
          </g>
        )
      })}
    </>
  )
}

// ── 관심도 추세 + 예측 차트 (실제 데이터 · 선형회귀 추세선 · Holt-Winters 예측) ──
function ForecastChart({ history, linearTrend, prophetForecast, axisLabel = '관심도 지수', modelLabel = 'Holt-Winters', tickFormat, actualLabel = '실제 데이터', zeroBase = true }) {
  if (!history || history.length < 2) return <div className={s.noData}>예측에 필요한 데이터가 부족합니다</div>
  const forecast = prophetForecast || []
  const n = history.length + forecast.length
  const W = 500, H = 220, pX = 34, pY = 28
  const vals = [
    ...history.map(d => d.ratio),
    ...(linearTrend || []).map(d => d.ratio),
    ...forecast.flatMap(d => [d.ratio, d.lower, d.upper]),
  ]
  // 가격은 0부터 그리면 움직임이 납작해져서 최저값 조금 아래부터 그린다
  const minV = zeroBase ? 0 : Math.max(0, Math.min(...vals) * 0.9), maxV = Math.max(...vals, minV + 1)
  const toX = i => pX + (i / Math.max(n - 1, 1)) * (W - pX - 8)
  const toY = v => pY + (H - pY * 2) * (1 - (v - minV) / (maxV - minV))

  const histPts = history.map((d, i) => [toX(i), toY(d.ratio)])
  const histLine = histPts.map(p => p.join(',')).join(' ')

  const trendPts = (linearTrend || []).map((d, i) => [toX(i), toY(d.ratio)])
  const trendLine = trendPts.map(p => p.join(',')).join(' ')

  const fcStartIdx = history.length - 1
  const fcPts = forecast.map((d, i) => [toX(fcStartIdx + 1 + i), toY(d.ratio)])
  const fcLine = [histPts.at(-1), ...fcPts].map(p => p.join(',')).join(' ')

  const bandTop = forecast.map((d, i) => [toX(fcStartIdx + 1 + i), toY(d.upper)])
  const bandBot = forecast.map((d, i) => [toX(fcStartIdx + 1 + i), toY(d.lower)])
  const band = [histPts.at(-1), ...bandTop, ...[...bandBot].reverse()].map(p => p.join(',')).join(' ')

  const nowX = toX(fcStartIdx)
  const labelIdx = [0, Math.floor(history.length / 2), history.length - 1]
  const xLabelY = H - pY + 14

  return (
    <div>
      <div className={s.chartLegend}>
        <span className={s.dot} style={{ background: 'var(--verdict-wait)' }} /> {actualLabel}
        {linearTrend?.length > 0 && <><span className={s.dot} style={{ background: 'var(--ink-3)', marginLeft: 10 }} /> 선형회귀 추세선</>}
        {forecast.length > 0 && <><span className={s.dot} style={{ background: 'var(--verdict-best)', marginLeft: 10 }} /> {modelLabel} 예측</>}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: 260 }}>
        <YAxis minV={minV} maxV={maxV} pX={pX} pY={pY} H={H} W={W} axisLabel={axisLabel} tickFormat={tickFormat} />
        {forecast.length > 0 && <polygon points={band} fill="color-mix(in srgb, var(--verdict-best) 10%, transparent)" />}
        <line x1={nowX} y1={pY} x2={nowX} y2={H - pY} stroke="var(--brand)" strokeWidth="1"
          strokeDasharray="3,3" vectorEffect="non-scaling-stroke" />
        {trendLine && (
          <polyline points={trendLine} fill="none" stroke="var(--ink-3)" strokeWidth="1.5" strokeDasharray="4,3"
            strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        )}
        <polyline points={histLine} fill="none" stroke="var(--verdict-wait)" strokeWidth="2"
          strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        {forecast.length > 0 && (
          <polyline points={fcLine} fill="none" stroke="var(--verdict-best)" strokeWidth="2" strokeDasharray="5,4"
            strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        )}
        <circle cx={histPts.at(-1)[0]} cy={histPts.at(-1)[1]} r="4" fill="var(--verdict-wait)" vectorEffect="non-scaling-stroke" />
        {labelIdx.map((i, li) => (
          <text key={i} x={toX(i)} y={xLabelY} fontSize="9" fill="currentColor" opacity="0.6"
            textAnchor={li === 0 ? 'start' : li === labelIdx.length - 1 ? 'end' : 'middle'}>
            {history[i]?.period?.slice(5) ?? ''}
          </text>
        ))}
        {forecast.length > 0 && (
          <text x={toX(fcStartIdx + forecast.length)} y={xLabelY} fontSize="9" fill="var(--verdict-best)" textAnchor="end">
            {forecast.at(-1)?.period?.slice(5) ?? ''} 예측
          </text>
        )}
      </svg>
    </div>
  )
}

// ── 작은 스파크라인 (AI 수요 예측 카드 옆에 붙는 미니 그래프) ────────────────
function Sparkline({ data }) {
  if (!data || data.length < 2) return null
  const W = 120, H = 44, p = 3
  const vals = data.map(d => d.ratio)
  const minV = Math.min(...vals), maxV = Math.max(...vals, minV + 1)
  const toX = i => p + (i / (data.length - 1)) * (W - p * 2)
  const toY = v => p + (H - p * 2) * (1 - (v - minV) / (maxV - minV))
  const pts = data.map((d, i) => [toX(i), toY(d.ratio)])
  const line = pts.map(pt => pt.join(',')).join(' ')
  const area = [`${pts[0][0]},${H}`, ...pts.map(pt => pt.join(',')), `${pts.at(-1)[0]},${H}`].join(' ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: 120, height: 44, flexShrink: 0 }}>
      <polygon points={area} fill="color-mix(in srgb, var(--verdict-best) 12%, transparent)" />
      <polyline points={line} fill="none" stroke="var(--verdict-best)" strokeWidth="1.5"
        strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

// ── 날씨 · 미세먼지와 검색량 (두 값의 단위가 달라 각각 0~1로 맞춰 겹쳐 그림) ──
function WeatherChart({ series, label, unit, keyword }) {
  if (!series || series.length < 2) return null
  const W = 500, H = 150, pX = 8, pY = 12
  const norm = key => {
    const v = series.map(d => d[key])
    const lo = Math.min(...v), hi = Math.max(...v, lo + 1e-6)
    return v.map(x => (x - lo) / (hi - lo))
  }
  const toX = i => pX + (i / (series.length - 1)) * (W - pX * 2)
  const toY = t => pY + (H - pY * 2) * (1 - t)
  const line = arr => arr.map((t, i) => `${toX(i)},${toY(t)}`).join(' ')
  const vals = series.map(d => d.value)
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: 150 }}>
        <polyline points={line(norm('ratio'))} fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        <polyline points={line(norm('value'))} fill="none" stroke="var(--warn)" strokeWidth="2" strokeDasharray="5 4" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className={s.dualLegend}>
        <span><i style={{ background: 'var(--brand)' }} />&apos;{keyword}&apos; 검색량</span>
        <span><i style={{ background: 'var(--warn)' }} />{label} ({Math.min(...vals)}~{Math.max(...vals)}{unit})</span>
        <span>{series[0].period} ~ {series.at(-1).period}</span>
      </div>
    </div>
  )
}

function energyText(p) {
  if (!p?.energy_grade) return null
  return `에너지 ${p.energy_grade}등급` + (p.monthly_cost ? ` · 월 전기료 약 ${p.monthly_cost.toLocaleString()}원` + (p.monthly_cost_basis ? ` (${p.monthly_cost_basis})` : '') : '')
}

// ── 가격 변동 그래프 (실제 이력 축적분만 표시) ────────────────────────────
function PriceHistoryChart({ history }) {
  if (!history || history.length < 2) {
    return <div className={s.noData}>가격 이력이 아직 충분히 쌓이지 않았습니다 — 조회가 누적되면 표시됩니다</div>
  }
  const W = 500, H = 160, pX = 44, pY = 24
  const vals = history.flatMap(h => [h.min_price, h.avg_price])
  const minV = Math.min(...vals), maxV = Math.max(...vals, minV + 1)
  const toX = i => pX + (i / (history.length - 1)) * (W - pX - 8)
  const toY = v => pY + (H - pY * 2) * (1 - (v - minV) / (maxV - minV))
  const avgPts = history.map((h, i) => [toX(i), toY(h.avg_price)])
  const minPts = history.map((h, i) => [toX(i), toY(h.min_price)])
  const avgLine = avgPts.map(p => p.join(',')).join(' ')
  const minLine = minPts.map(p => p.join(',')).join(' ')
  const labels = [0, Math.floor(history.length / 2), history.length - 1]
  const fmtWon = v => v >= 10000 ? `${Math.round(v / 10000)}만` : v
  return (
    <div>
      <div className={s.chartLegend}>
        <span className={s.dot} style={{ background: 'var(--brand)' }} /> 평균가
        <span className={s.dot} style={{ background: 'var(--verdict-best)', marginLeft: 10 }} /> 최저가
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" style={{ width: '100%', height: 190 }}>
        <YAxis minV={minV} maxV={maxV} pX={pX} pY={pY} H={H} W={W} axisLabel="가격(원)" tickFormat={fmtWon} />
        <polyline points={minLine} fill="none" stroke="var(--verdict-best)" strokeWidth="1.5" strokeDasharray="4,3"
          vectorEffect="non-scaling-stroke" />
        <polyline points={avgLine} fill="none" stroke="var(--brand)" strokeWidth="2"
          strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        <circle cx={avgPts.at(-1)[0]} cy={avgPts.at(-1)[1]} r="4" fill="var(--brand)" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className={s.xAxis}>
        {labels.map(i => <span key={i}>{history[i]?.date?.slice(5) ?? ''}</span>)}
      </div>
    </div>
  )
}

// 분석 기다리는 동안: 실제로 걸린 시간과 지금 모으는 것들을 보여 준다 (가짜 진행률은 쓰지 않는다)
function AnalyzeWait() {
  const [sec, setSec] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setSec(v => v + 1), 1000)
    return () => clearInterval(t)
  }, [])
  return (
    <div className={s.waitBox}>
      <p className={s.waitTitle}>선택하신 상품을 분석하고 있어요 <span>{sec}초</span></p>
      <p className={s.waitDesc}>판매처 가격 · 검색량 추이 · 실사용 후기 · 비슷한 제품을 한 번에 모으고 있어요. 보통 30~40초 걸려요.</p>
    </div>
  )
}

function IdleCol({ title, rows, showPct, onPick }) {
  return (
    <div className={s.idleCol}>
      <h3>{title}</h3>
      <ol>
        {rows.map(r => (
          <li key={r.name}>
            <button onClick={() => onPick(r.name)}>
              <b>{r.rank}</b>
              <span>{r.name}</span>
              {r.group && <small>{r.group}</small>}
              {showPct && r.pct != null && <em>+{r.pct}%</em>}
            </button>
          </li>
        ))}
      </ol>
    </div>
  )
}

// 검색 전 빈 화면: 네이버 데이터랩 최근 7일 검색량 급상승 · 인기 품목 (메인과 같은 실제 데이터 · 없으면 숨김)
function RisingIdle({ onPick }) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let off = false
    fetch(`${API_BASE}/api/home/rising`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (!off) setData(d) })
      .catch(() => {})
    return () => { off = true }
  }, [])
  const rise = data?.rise?.['전체'] || []
  const pop = data?.pop?.['전체'] || []
  if (!rise.length && !pop.length) return null
  const day = iso => (iso ? `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일` : '')
  return (
    <section className={s.idle}>
      <div className={s.idleHead}>
        <h2>지금 검색량이 움직이는 품목</h2>
        <span>{day(data.period?.start)}~{day(data.period?.end)} · {data.source} · 누르면 바로 검색해요</span>
      </div>
      <div className={s.idleGrid}>
        {rise.length > 0 && <IdleCol title="급상승 (전주 대비)" rows={rise} showPct onPick={onPick} />}
        {pop.length > 0 && <IdleCol title="많이 찾는 품목" rows={pop} onPick={onPick} />}
      </div>
    </section>
  )
}

export default function B2BAnalysis() {
  const navigate = useNavigate()
  const { user, token } = useAuth()
  const inputRef  = useRef(null)
  const [query,      setQuery]      = useState('')
  const [products,   setProducts]   = useState(null)
  const [selected,   setSelected]   = useState(null)
  const [data,       setData]       = useState(null)
  const [searching,  setSearching]  = useState(false)
  const [loading,    setLoading]    = useState(false)
  const [error,      setError]      = useState(null)
  const [staleAt,    setStaleAt]    = useState(null)   // 다나와가 안 돼서 저장된 정보를 보여 줄 때 그 저장 시각
  const [sentimentTab, setSentimentTab] = useState('pos')
  const [reviewsExpanded, setReviewsExpanded] = useState(false)
  const [brandFilter, setBrandFilter]   = useState('')
  const [priceMax,    setPriceMax]      = useState('')
  const [energyFilter, setEnergyFilter] = useState('')
  const [sortKey, setSortKey] = useState('')   // '' 추천순(검색 결과 순서) · popular · newest · price_asc · price_desc · energy
  const [refreshing, setRefreshing] = useState(false)

  const isB2BActive = (user?.user_type === 'b2b' && user?.status === 'active') || user?.role === 'admin'

  async function searchProducts(q) {
    const trimmed = (q || query).trim()
    if (!trimmed) return
    setSearching(true)
    setError(null)
    setStaleAt(null)
    setData(null)
    setSelected(null)
    setProducts(null)
    setBrandFilter('')
    setPriceMax('')
    setEnergyFilter('')
    try {
      const res  = await fetch(`${API_BASE}/api/b2b/product-search?q=${encodeURIComponent(trimmed)}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      const json = await res.json().catch(() => ({}))
      if (!res.ok) {
        // 503(다나와 점검 · 접속 차단 등)은 "검색된 상품이 없습니다" 대신 서버가 준 안내 문구를 보여 준다
        setError(json.detail || '상품 검색이 잠시 안 돼요. 잠시 후 다시 시도해 주세요.')
        return
      }
      setProducts(json.items || [])
      setStaleAt(json.stale ? json.stale_at : null)
    } catch {
      setError('서버에 연결할 수 없습니다')
    } finally {
      setSearching(false)
    }
  }

  async function analyzeProduct(product, force = false) {
    setSelected(product)
    setLoading(true)
    setError(null)
    if (!force) setData(null)
    try {
      const res  = await fetch(
        `${API_BASE}/api/b2b/search-analysis?q=${encodeURIComponent(product.title)}&hint=${encodeURIComponent(query)}`
          + (product.price ? `&price=${product.price}` : '') + (product.link ? `&link=${encodeURIComponent(product.link)}` : '')
          + (force ? '&force=true' : ''),
        { headers: { Authorization: `Bearer ${token}` } },
      )
      const json = await res.json()
      setData(json)
    } catch {
      setError('서버에 연결할 수 없습니다')
    } finally {
      setLoading(false)
    }
  }

  async function refreshAnalysis() {
    if (!selected || refreshing) return
    setRefreshing(true)
    try {
      await analyzeProduct(selected, true)
    } finally {
      setRefreshing(false)
    }
  }

  function exportPdf() {
    if (!selected) return
    window.print()
  }

  function backToProducts() {
    setSelected(null)
    setData(null)
  }

  function onKeyDown(e) {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'Enter') searchProducts()
  }

  if (!isB2BActive) {
    return (
      <div className={s.page}>
        <Navbar />
        <div className={s.accessDenied}>
          <p className={s.accessTitle}>{!user ? '로그인이 필요합니다' : 'B2B 계정 전용입니다'}</p>
          <button className={s.accessBtn} onClick={() => navigate(!user ? '/login' : '/b2b')}>
            {!user ? '로그인' : 'B2B 홈으로'}
          </button>
        </div>
      </div>
    )
  }

  const info      = data?.product_info
  const report    = data?.ai_report
  const sig       = report?.conclusion ? (SIGNAL_STYLE[report.conclusion] ?? SIGNAL_STYLE.neutral) : null
  const priceChg  = data?.price_change
  const fairness  = data?.price_fairness
  const fairSig   = fairness?.type ? FAIRNESS_STYLE[fairness.type] : null
  const demand    = data?.demand_forecast
  const comp      = data?.competitor_comparison
  const sentiment = data?.review_sentiment

  const brandOptions = products ? [...new Set(products.map(p => p.brand).filter(Boolean))].sort() : []
  const energyOptions = products ? [...new Set(products.map(p => p.energy_grade).filter(Boolean))].sort() : []
  const filteredProducts = (products || []).filter(p =>
    (!brandFilter || p.brand === brandFilter) &&
    (!priceMax || p.price <= Number(priceMax) * 10000) &&
    (!energyFilter || p.energy_grade === Number(energyFilter))
  )
  // 정렬은 받은 결과(최대 30개) 안에서 한다 — 서버에서 가격순으로 받으면 3만원짜리 필터 · 부품이 맨 위로 온다
  // 값이 없는 상품(리뷰 수 · 출시월 · 등급 모름)은 항상 맨 뒤
  const hasPopular = (products || []).some(p => p.review_count)
  const hasNewest  = (products || []).some(p => p.release)
  const hasEnergy  = (products || []).some(p => p.energy_grade)
  const SORTS = {
    popular:    { label: '인기순 (리뷰 많은 순)', key: p => p.review_count, desc: true },
    newest:     { label: '최신순 (출시월)',       key: p => p.release, desc: true },
    price_asc:  { label: '낮은 가격순',           key: p => p.price, desc: false },
    price_desc: { label: '높은 가격순',           key: p => p.price, desc: true },
    energy:     { label: '에너지 효율순',         key: p => p.energy_grade, desc: false },
  }
  const sortedProducts = sortKey && SORTS[sortKey]
    ? [...filteredProducts].sort((a, b) => {
        const { key, desc } = SORTS[sortKey]
        const va = key(a), vb = key(b)
        if (va == null || va === '') return 1
        if (vb == null || vb === '') return -1
        if (va === vb) return 0
        return (va < vb ? -1 : 1) * (desc ? -1 : 1)
      })
    : filteredProducts
  const sentimentReviews = (sentiment?.reviews || []).filter(r => r.sentiment === sentimentTab)

  return (
    <div className={s.page}>
      <Navbar />
      <div className={s.layout}>
        <div className={s.main}>

          {/* ── 헤더 + 검색 ── */}
          <div className={s.header}>
            <h1 className={s.title}>제품 검색 기반 시장 분석</h1>
            <p className={s.subtitle}>제품명을 검색해 목록에서 정확한 상품을 고르면 그 상품 하나에 대한 분석을 보여드립니다</p>
          </div>

          {!selected && (
            <>
              <div className={s.searchWrap}>
                <input
                  ref={inputRef}
                  className={s.searchInput}
                  placeholder="예: 삼성 비스포크 냉장고, LG 오브제 세탁기"
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                  onKeyDown={onKeyDown}
                />
                <button className={s.searchBtn} onClick={() => searchProducts()}>검색</button>
              </div>

              {!products && !searching && (
                <div className={s.exampleWrap}>
                  {['삼성 비스포크 냉장고', 'LG 오브제 세탁기', '다이슨 에어랩', '위닉스 공기청정기'].map(ex => (
                    <button key={ex} className={s.exampleTag} onClick={() => { setQuery(ex); searchProducts(ex) }}>
                      {ex}
                    </button>
                  ))}
                </div>
              )}
              {!products && !searching && !error && (
                <RisingIdle onPick={w => { setQuery(w); searchProducts(w) }} />
              )}
            </>
          )}

          {searching && (
            <div className={s.loadingWrap}>
              <div className={s.spinner} />
              <p>"{query}" 관련 상품을 찾는 중...</p>
            </div>
          )}
          {error && <div className={s.error}>{error}</div>}
          {!searching && staleAt && products && (
            <div className={s.staleNotice}>
              다나와 · 에누리에서 실시간 가격을 받아오지 못해 {new Date(staleAt).toLocaleString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' })} 기준 저장된 정보를 보여 드려요. 지금 가격과 다를 수 있어요.
            </div>
          )}

          {/* ── 상품 선택 목록 ── */}
          {products && !selected && !searching && (
            products.length > 0 ? (
              <>
                <div className={s.filterBar}>
                  <select className={s.filterSelect} value={sortKey} onChange={e => setSortKey(e.target.value)} aria-label="정렬">
                    <option value="">추천순</option>
                    {hasPopular && <option value="popular">{SORTS.popular.label}</option>}
                    {hasNewest && <option value="newest">{SORTS.newest.label}</option>}
                    <option value="price_asc">{SORTS.price_asc.label}</option>
                    <option value="price_desc">{SORTS.price_desc.label}</option>
                    {hasEnergy && <option value="energy">{SORTS.energy.label}</option>}
                  </select>
                  <select className={s.filterSelect} value={brandFilter} onChange={e => setBrandFilter(e.target.value)}>
                    <option value="">브랜드 전체</option>
                    {brandOptions.map(b => <option key={b} value={b}>{b}</option>)}
                  </select>
                  <input
                    className={s.filterInput}
                    type="number"
                    placeholder="최대 가격(만원)"
                    value={priceMax}
                    onChange={e => setPriceMax(e.target.value)}
                  />
                  {energyOptions.length > 1 && (
                    <select className={s.filterSelect} value={energyFilter} onChange={e => setEnergyFilter(e.target.value)}>
                      <option value="">에너지효율 전체</option>
                      {energyOptions.map(g => <option key={g} value={g}>{g}등급</option>)}
                    </select>
                  )}
                  {(brandFilter || priceMax || energyFilter) && (
                    <button className={s.filterClear} onClick={() => { setBrandFilter(''); setPriceMax(''); setEnergyFilter('') }}>
                      필터 초기화
                    </button>
                  )}
                  <span className={s.filterCount}>{filteredProducts.length}개 상품</span>
                </div>
                {filteredProducts.length > 0 ? (
                  <div className={s.pickGrid}>
                    {sortedProducts.map((p, i) => (
                      <button key={i} className={s.pickCard} onClick={() => analyzeProduct(p)}>
                        <div className={s.pickImageWrap}>
                          {p.image
                            ? <img className={s.pickImage} src={p.image} alt={p.title} />
                            : <div className={s.pickImagePlaceholder} />}
                        </div>
                        <div className={s.pickInfo}>
                          {p.brand && <span className={s.pickBrand}>{p.brand}</span>}
                          <span className={s.pickTitle}>{p.title}</span>
                          <span className={s.pickPrice}>{fmtP(p.price)}</span>
                          {energyText(p) && <span className={s.pickEnergy}>{energyText(p)}</span>}
                          {(p.release || p.review_count > 0) && (
                            <span className={s.pickEnergy}>
                              {[p.release && `${p.release.replace('-', '.')} 출시`, p.review_count > 0 && `리뷰 ${p.review_count.toLocaleString()}`]
                                .filter(Boolean).join(' · ')}
                            </span>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                ) : (
                  <div className={s.noData}>필터 조건에 맞는 상품이 없습니다</div>
                )}
              </>
            ) : (
              <div className={s.noData}>검색된 상품이 없습니다 — 다른 검색어로 시도해보세요</div>
            )
          )}

          {/* ── 선택한 상품 표시 + 분석 결과 ── */}
          {selected && (
            <div className={s.selectedBar}>
              {selected.image
                ? <img className={s.selectedImage} src={selected.image} alt={selected.title} />
                : <div className={s.selectedImagePlaceholder} />}
              <div className={s.selectedInfo}>
                {selected.brand && <span className={s.pickBrand}>{selected.brand}</span>}
                <span className={s.selectedTitle}>{selected.title}</span>
                {energyText(selected) && (
                  <span className={s.pickEnergy} title="에너지공단 월간 소비전력량 × 한전 주택용 2단계 요금(kWh당 214.6원) · 기본요금과 세금 제외">
                    {energyText(selected)}
                  </span>
                )}
              </div>
              {data && !data.unsupported && (
                <>
                  <button className={s.actionBtn} onClick={refreshAnalysis} disabled={refreshing || loading}>
                    {refreshing ? '업데이트 중...' : '업데이트'}
                  </button>
                  <button className={s.actionBtn} onClick={exportPdf} disabled={loading}>출력</button>
                </>
              )}
              <button className={s.backBtn} onClick={backToProducts}>다른 상품 선택</button>
            </div>
          )}

          {loading && (
            <div className={s.loadingWrap}>
              <div className={s.spinner} />
              <AnalyzeWait />
            </div>
          )}

          {data && !loading && data.unsupported && (
            <div className={s.card}>
              <div className={s.noData}>{data.message}</div>
            </div>
          )}

          {data && !loading && !data.unsupported && (
            <div className={s.printArea}>
              {(data.model_number || data.category) && (
                <div className={s.resultHeader}>
                  {data.model_number && <span className={s.modelBadge}>{data.model_number}</span>}
                  {data.category && <span className={s.catBadge}>{data.category}</span>}
                </div>
              )}

              <div className={s.grid}>

                {/* 1. 제품 기본 정보 */}
                <div className={s.card}>
                  <div className={s.cardHead}>
                    <div>
                      <h2 className={s.cardTitle}>제품 기본 정보</h2>
                      <p className={s.cardSub}>실시간 수집된 제품 정보</p>
                    </div>
                  </div>
                  <div className={s.productInfoWrap}>
                    {info?.image
                      ? <img className={s.productInfoImage} src={info.image} alt={info.name} />
                      : <div className={s.productInfoImagePlaceholder} />}
                    <div className={s.productInfoGrid}>
                      <div className={s.infoRow}>
                        <span className={s.infoLabel}>제품명</span>
                        <span className={s.infoValue}>{info?.name}</span>
                      </div>
                      {/* 실제로 수집된 값만 보여준다 (없는 항목은 줄째로 숨김 · '확인 안됨' 같은 빈 값 없음) */}
                      {data.model_number && (
                        <div className={s.infoRow}>
                          <span className={s.infoLabel}>모델명</span>
                          <span className={s.infoValue}>{data.model_number}</span>
                        </div>
                      )}
                      {info?.brand && (
                        <div className={s.infoRow}>
                          <span className={s.infoLabel}>제조사</span>
                          <span className={s.infoValue}>{info.brand}</span>
                        </div>
                      )}
                      {info?.release_date && (
                        <div className={s.infoRow}>
                          <span className={s.infoLabel}>출시일 (다나와 등록월)</span>
                          <span className={s.infoValue}>{info.release_date}</span>
                        </div>
                      )}
                      {(info?.launch_price || info?.max_price_24m) && (
                        <div className={s.infoRow}>
                          {/* 진짜 출시가가 없으면 다나와 24개월 최고가를 '최고가'라고 밝혀서 보여준다 */}
                          <span className={s.infoLabel}>{info.launch_price ? '출시가격' : '최고가 (최근 24개월)'}</span>
                          <span className={s.infoValue}>{fmtP(info.launch_price || info.max_price_24m)}</span>
                        </div>
                      )}
                      {info?.current_price && (
                        <div className={s.infoRow}>
                          <span className={s.infoLabel}>현재 최저가</span>
                          <span className={s.infoValue} style={{ color: 'var(--verdict-best)', fontWeight: 800 }}>{fmtP(info.current_price)}</span>
                        </div>
                      )}
                    </div>
                  </div>
                </div>

                {/* 3. 비슷한 제품 (실제 판매 중인 상품 · 같은 용량대 → 없으면 비슷한 가격대) */}
                {data.similar_products?.length > 0 && (
                  <div className={s.card}>
                    <div className={s.cardHead}>
                      <div>
                        <h2 className={s.cardTitle}>비슷한 제품</h2>
                        <p className={s.cardSub}>
                          {data.similar_products.some(p => p.capacity) ? '다른 브랜드 같은 용량대 제품' : '다른 브랜드 비슷한 가격대 제품'}
                        </p>
                      </div>
                    </div>
                    <div className={s.reviewList}>
                      {data.similar_products.map((p, i) => (
                        <a key={i} href={p.link} target="_blank" rel="noopener noreferrer" className={s.reviewItem}
                          style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                          {p.image && <img src={p.image} alt="" className={s.compThumb} />}
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <p className={s.reviewText} style={{ margin: 0 }}>{p.title}</p>
                            <span className={s.reviewSource}>
                              {[p.brand, p.model_number, p.capacity && `${p.capacity}L`].filter(Boolean).join(' · ')}
                            </span>
                          </div>
                          <strong style={{ whiteSpace: 'nowrap' }}>{fmtP(p.price)}</strong>
                        </a>
                      ))}
                    </div>
                  </div>
                )}

                {/* 3-2. 다른 제품과 비교 (장단점은 실제 후기를 AI가 요약 · 추천 · 판단 문구 없음) */}
                {comp?.competitor && (
                  <div className={s.card}>
                    <div className={s.cardHead}>
                      <div>
                        <h2 className={s.cardTitle}>경쟁 제품 비교</h2>
                        <p className={s.cardSub}>
                          {comp?.competitor?.matched_capacity
                            ? '비슷한 스펙(용량)의 다른 브랜드 제품과 1:1 비교 · 장단점은 실사용 후기 요약'
                            : '비슷한 가격대의 다른 브랜드 제품과 비교 · 장단점은 실사용 후기 요약'}
                        </p>
                      </div>
                    </div>
                    {comp?.competitor ? (
                      <>
                        <div className={s.compGrid}>
                          <div className={s.compCol}>
                            <div className={s.compColHead}>
                              {info?.image && <img src={info.image} alt="" className={s.compThumb} />}
                              <p className={s.compColTitle}>검색하신 제품</p>
                            </div>
                            <p className={s.compMeta}>
                              {data.model_number && <span>{data.model_number}</span>}
                              {info?.current_price != null && <span> · {fmtP(info.current_price)}</span>}
                            </p>
                            <ul className={s.prosConsList}>
                              {comp.selected_pros?.map((p, i) => <li key={`p${i}`} className={s.prosItem}>+ {p}</li>)}
                              {comp.selected_cons?.map((c, i) => <li key={`c${i}`} className={s.consItem}>− {c}</li>)}
                            </ul>
                          </div>
                          <div className={s.compCol}>
                            <div className={s.compColHead}>
                              {comp.competitor.image && <img src={comp.competitor.image} alt="" className={s.compThumb} />}
                              <p className={s.compColTitle}>
                                <a href={comp.competitor.link} target="_blank" rel="noopener noreferrer">
                                  {comp.competitor.brand} (경쟁 제품)
                                </a>
                                {comp.competitor.matched_capacity && (
                                  <span className={s.specNote}> · {comp.competitor.matched_capacity}L</span>
                                )}
                              </p>
                            </div>
                            <p className={s.compMeta}>
                              {comp.competitor.model_number && <span>{comp.competitor.model_number}</span>}
                              {comp.competitor.price != null && <span> · {fmtP(comp.competitor.price)}</span>}
                            </p>
                            <ul className={s.prosConsList}>
                              {comp.competitor_pros?.map((p, i) => <li key={`p${i}`} className={s.prosItem}>+ {p}</li>)}
                              {comp.competitor_cons?.map((c, i) => <li key={`c${i}`} className={s.consItem}>− {c}</li>)}
                            </ul>
                          </div>
                        </div>
                      </>
                    ) : null}
                  </div>
                )}

                {/* 4. 검색 관심도 추이 (네이버 데이터랩 실제 값 · 예측 없음) */}
                <div className={s.card}>
                  <div className={s.cardHead}>
                    <div>
                      <h2 className={s.cardTitle}>검색량 추이</h2>
                      <p className={s.cardSub}>
                        &apos;{data.trend_keyword || data.category || '카테고리'}&apos; 검색 관심도 · 최근 90일 · 네이버 데이터랩
                      </p>
                    </div>
                  </div>
                  <ForecastChart
                    history={data.interest_forecast?.history}
                    linearTrend={[]}
                    prophetForecast={[]}
                    actualLabel="주별 검색 관심도 (기간 최댓값 = 100)"
                  />
                  {data.interest_forecast?.reason && (
                    <div className={s.reasonBox}>
                      <span style={{ marginRight: 6 }}><TrendingUp size="1em" /></span>
                      {data.interest_forecast.reason}
                    </div>
                  )}
                </div>

                {/* 5. 실사용 후기 (블로그 · 카페 원문 링크만 · AI 감성 분석 없음) */}
                {sentiment?.reviews?.length > 0 && (
                  <div className={s.card}>
                    <div className={s.cardHead}>
                      <div>
                        <h2 className={s.cardTitle}>실사용 후기</h2>
                        <p className={s.cardSub}>블로그 · 카페에서 찾은 후기 {sentiment.reviews.length}개</p>
                      </div>
                    </div>
                    <div className={s.reviewList}>
                      {(reviewsExpanded ? sentiment.reviews : sentiment.reviews.slice(0, 4)).map((r, i) => (
                        <a key={i} href={r.link} target="_blank" rel="noopener noreferrer" className={s.reviewItem}>
                          <div className={s.reviewMeta}>
                            <span className={s.reviewSource}>{r.source}</span>
                          </div>
                          <p className={s.reviewText}>{(r.title ? `${r.title} — ` : '') + r.text.slice(0, 80)}…</p>
                        </a>
                      ))}
                    </div>
                    {sentiment.reviews.length > 4 && (
                      <button className={s.showMoreBtn} onClick={() => setReviewsExpanded(e => !e)}>
                        {reviewsExpanded ? '접기' : `${sentiment.reviews.length}개 전체 보기`}
                      </button>
                    )}
                  </div>
                )}

              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
