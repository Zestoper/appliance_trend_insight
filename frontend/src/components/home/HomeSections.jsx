import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  IconArrowDownRight, IconArrowUpRight, IconBell, IconBellRinging, IconCategory, IconChartLine,
  IconChevronDown, IconChevronLeft, IconChevronRight, IconClock, IconPlayerPause, IconPlayerPlay, IconDatabase, IconFileAnalytics, IconHeadset,
  IconInfoCircle, IconMessageCheck, IconReceipt2, IconSearch, 
  IconX,
} from '@tabler/icons-react'
import { priceDay } from '../../utils/priceDay'
import { PRODUCT_CATEGORIES, isApplianceQuery } from '../../utils/applianceTerms'
import ApplianceIcon from '../common/ApplianceIcon'
import s from '../../styles/HomeMain.module.css'

const won = n => `${Number(n).toLocaleString('ko-KR')}원`
const kDate = iso => {
  if (!iso) return ''
  const [, m, d] = iso.slice(0, 10).split('-')
  return `${Number(m)}월 ${Number(d)}일`
}

/* ── 검색 영역 ─────────────────────────────────────────────── */
export function HomeHero({ popular, trackedProducts }) {
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [err, setErr] = useState('')

  function go(text) {
    const v = (text ?? q).trim()
    if (!v) return
    if (!isApplianceQuery(v)) {
      setErr('가전제품 키워드를 입력해주세요 (예: 에어컨, 냉장고)')
      return
    }
    setErr('')
    navigate(`/products/${encodeURIComponent(v)}`)
  }

  return (
    <section className={s.hero}>
      <div className={s.wrap}>
        <h1>사기 전에<br /><span>가격 흐름</span>부터 확인하세요</h1>
        <p className={s.heroSub}>모델명이나 품목을 검색하면 최저가 · 검색량 · 실사용 후기를 한 번에 보여드려요</p>
        <form className={s.search} role="search" onSubmit={e => { e.preventDefault(); go() }}>
          <label className={s.searchIn}>
            <IconSearch size={22} stroke={2} aria-hidden="true" />
            <input
              value={q}
              onChange={e => { setQ(e.target.value); setErr('') }}
              placeholder="예: 비스포크 냉장고 · 에어컨 18평 · 로봇청소기"
              aria-label="가전 검색"
            />
          </label>
          <button type="submit" className={s.searchGo}>검색</button>
        </form>
        {err && <p className={s.searchErr} role="alert">{err}</p>}
        {/* 인기 검색어: 네이버 데이터랩 최근 7일 검색량 상위 품목 (데이터가 없으면 줄을 숨긴다) */}
        {popular.length > 0 && (
          <div className={s.tags}>
            <span className={s.tagsLabel}>인기 검색</span>
            {popular.map(p => <button key={p} className={s.tag} onClick={() => go(p)}>{p}</button>)}
          </div>
        )}
        <div className={s.stats}>
          {trackedProducts != null && (
            <div><b>{trackedProducts.toLocaleString('ko-KR')}개</b>최근 30일 가격 추적 제품</div>
          )}
          <div><b>매일</b>검색량 갱신</div>
        </div>
      </div>
    </section>
  )
}

/* ── 카테고리 ──────────────────────────────────────────────── */
const CATS = [
  { name: '냉장고' },
  { name: '에어컨' },
  { name: '세탁기' },
  { name: '건조기' },
  { name: 'TV' },
  { name: '제습기' },
  { name: '주방가전', group: '주방가전' },
  { name: '전체', group: 'all' },
]

export function CategoryRow() {
  const navigate = useNavigate()
  const [sheet, setSheet] = useState(null)   // '주방가전' | 'all' | null
  const groups = sheet === 'all' ? PRODUCT_CATEGORIES : PRODUCT_CATEGORIES.filter(g => g.name === sheet)

  useEffect(() => {
    if (!sheet) return
    const onKey = e => e.key === 'Escape' && setSheet(null)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sheet])

  return (
    <>
      <nav className={s.cats} aria-label="카테고리">
        {CATS.map(({ name, group }) => (
          group ? (
            <button key={name} className={s.cat} onClick={() => setSheet(group)}>
              <span className={s.catIcon}><ApplianceIcon name={name} size={34} /></span>{name}
            </button>
          ) : (
            <Link key={name} to={`/products/${encodeURIComponent(name)}`} className={s.cat}>
              <span className={s.catIcon}><ApplianceIcon name={name} size={34} /></span>{name}
            </Link>
          )
        ))}
      </nav>
      {sheet && (
        <div className={s.sheetBack} onClick={() => setSheet(null)}>
          <div className={s.sheet} role="dialog" aria-modal="true" aria-label="카테고리 선택" onClick={e => e.stopPropagation()}>
            <div className={s.sheetHead}>
              <h3>{sheet === 'all' ? '전체 카테고리' : sheet}</h3>
              <button className={s.iconBtn} onClick={() => setSheet(null)} aria-label="닫기"><IconX size={22} /></button>
            </div>
            {groups.map(g => (
              <div key={g.name} className={s.sheetGroup}>
                {sheet === 'all' && <h4>{g.name}</h4>}
                <div className={s.sheetItems}>
                  {g.items.map(it => (
                    <button key={it} onClick={() => navigate(`/products/${encodeURIComponent(it)}`)}>
                      <span className={s.sheetIcon}><ApplianceIcon name={it} size={26} /></span>{it}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  )
}

/* ── 공통: 기준 설명 ⓘ ──────────────────────────────────────── */
function Info({ label, children }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const close = e => { if (!ref.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('click', close)
    return () => document.removeEventListener('click', close)
  }, [open])
  return (
    <span className={s.info} ref={ref}>
      <button className={s.infoBtn} onClick={() => setOpen(o => !o)} aria-label={label} aria-expanded={open}>
        <IconInfoCircle size={18} stroke={1.8} />
      </button>
      {open && <span className={s.tip} role="tooltip">{children}</span>}
    </span>
  )
}

/* ── 지금 사기 좋은 가전 ───────────────────────────────────── */
function Spark({ history }) {
  if (!history?.length) return null
  const ps = history.map(h => h.price)
  const lo = Math.min(...ps), hi = Math.max(...ps)
  const pts = ps.map((p, i) => {
    const x = (i / (ps.length - 1)) * 200
    const y = hi === lo ? 14 : 3 + (1 - (p - lo) / (hi - lo)) * 22
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
  return (
    <svg className={s.spark} viewBox="0 0 200 28" preserveAspectRatio="none" aria-label="30일 가격 흐름">
      <polyline points={pts} fill="none" stroke="var(--sky-t)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

const AUTO_MS = 4000   // 자동으로 한 칸씩 넘기는 간격

function DealCard({ d, open }) {
  const deal = d.is_deal !== false            // 사기 좋은 조건(30일 최저가 · 2% 넘게 내림)에 맞는 제품
  const pct = Math.round(d.drop_pct)
  return (
    <div className={s.card} role="link" tabIndex={0} aria-label={d.name}
      onClick={() => open(d)} onKeyDown={e => e.key === 'Enter' && open(d)}>
      <div className={s.cardImg}>
        {d.image ? <img src={d.image} alt="" loading="lazy" draggable="false" /> : <IconCategory size={48} stroke={1.2} />}
        {d.is_deal !== false && d.is_30d_low && <span className={s.badge}>30일 최저가</span>}
        <button className={s.bell} aria-label={`${d.name} 가격 알림 받기`}
          onClick={e => { e.stopPropagation(); open(d, true) }}>
          <IconBell size={18} stroke={1.8} />
        </button>
      </div>
      {(d.brand || d.category) && <div className={s.cardBr}>{[d.brand, d.category].filter(Boolean).join(' · ')}</div>}
      <div className={s.cardNm}>{d.name}</div>
      <div className={s.cardPr}>
        {deal
          ? <span className={s.cardDrop}>-{Math.round(d.drop_pct)}%</span>
          : pct !== 0 && <span className={s.cardFlat}>{pct > 0 ? `-${pct}` : `+${-pct}`}%</span>}
        <b>{won(d.price)}</b>
      </div>
      <div className={s.cardLow}>
        {deal
          ? (d.is_30d_low ? '30일 중 최저가' : `30일 평균보다 ${won(d.below_avg)} 낮음`)
          : d.below_avg > 0 ? `30일 평균보다 ${won(d.below_avg)} 낮음`
          : d.below_avg < 0 ? `30일 평균보다 ${won(-d.below_avg)} 높음` : '30일 평균과 같은 가격'}
        {!d.history.length && ` · 가격 기록 ${d.history_days}일`}
      </div>
      <Spark history={d.history} />
    </div>
  )
}

export function DealCards({ deals, loading }) {
  const navigate = useNavigate()
  const [cat, setCat] = useState('전체')
  const [hover, setHover] = useState(false)
  const [stopped, setStopped] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)
  const [edge, setEdge] = useState({ start: true, end: false })
  const railRef = useRef(null)
  const drag = useRef(null)

  const items = deals?.items ?? []
  // 품목 탭: 지금 목록에 있는 품목만 · 많은 순 (품목을 모르는 제품은 전체에만 나온다)
  // 품목 탭: 서버가 센 품목별 개수(많은 순) 그대로 · 많은 품목이 앞 · 적은 품목은 뒤
  const catList = deals?.categories ?? []
  const allTabs = ['전체', ...catList.map(c => c.name)]
  const [moreTabs, setMoreTabs] = useState(false)
  const curCat = allTabs.includes(cat) ? cat : '전체'
  // 품목이 많아 한 줄을 넘으면 앞 9개만 보이고 나머지는 "더 보기"로 펼친다 (고른 품목은 항상 보이게)
  const TAB_LIMIT = 9
  const tabs = moreTabs || allTabs.length <= TAB_LIMIT + 1
    ? allTabs
    : [...new Set([...allTabs.slice(0, TAB_LIMIT + 1), curCat])]
  const shown = curCat === '전체' ? items.filter(d => d.is_deal !== false).slice(0, 40) : items.filter(d => d.category === curCat)
  const canSlide = shown.length > 4

  const step = () => {
    const el = railRef.current
    const first = el?.firstElementChild
    if (!el || !first) return 0
    return first.getBoundingClientRect().width + parseFloat(getComputedStyle(el).columnGap || 0)
  }
  const updateEdge = () => {
    const el = railRef.current
    if (!el) return
    setEdge({ start: el.scrollLeft <= 4, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 4 })
  }
  const move = dir => {
    const el = railRef.current
    if (!el) return
    if (dir > 0 && el.scrollLeft + el.clientWidth >= el.scrollWidth - 4) el.scrollTo({ left: 0, behavior: 'smooth' })
    else el.scrollBy({ left: dir * step(), behavior: 'smooth' })
  }

  const moveRef = useRef(move)
  useEffect(() => { moveRef.current = move })

  // 자동 넘김: 마우스를 올리거나 · 끌거나 · 멈춤을 눌렀거나 · 탭이 안 보이면 쉰다
  useEffect(() => {
    if (!canSlide || hover || stopped) return
    const t = setInterval(() => { if (!document.hidden && !drag.current) moveRef.current(1) }, AUTO_MS)
    return () => clearInterval(t)
  }, [canSlide, hover, stopped, curCat])

  // 품목을 바꾸면 처음으로
  useEffect(() => { railRef.current?.scrollTo({ left: 0 }); updateEdge() }, [curCat, shown.length])

  // 마우스로 잡고 밀기 (터치는 브라우저 기본 스크롤을 쓴다)
  const onPointerDown = e => {
    if (e.pointerType !== 'mouse' || e.button !== 0 || !canSlide) return
    drag.current = { x: e.clientX, left: railRef.current.scrollLeft, moved: false }
    railRef.current.classList.add(s.dragging)
  }
  const onPointerMove = e => {
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x
    if (Math.abs(dx) > 5) d.moved = true
    railRef.current.scrollLeft = d.left - dx
  }
  const endDrag = () => {
    const d = drag.current
    if (!d) return
    const el = railRef.current
    el.classList.remove(s.dragging)
    const w = step()
    if (w) el.scrollTo({ left: Math.round(el.scrollLeft / w) * w, behavior: 'smooth' })
    // 끌고 나서 손을 뗄 때 카드가 눌린 것으로 처리되지 않게 한 번 막는다
    setTimeout(() => { drag.current = null }, 0)
  }
  const onClickCapture = e => { if (drag.current?.moved) { e.stopPropagation(); e.preventDefault() } }

  const oldDay = priceDay(deals?.updated_at)   // 새 가격을 못 가져오는 동안은 '지금'이라고 하지 않는다
  if (!loading && !items.length) return null   // 실제 데이터가 없으면 섹션을 숨긴다

  const open = (d, openAlert = false) => navigate(`/report/${d.product_key}`, {
    state: {
      product: { id: d.product_key, title: d.name, brand: d.brand || '', price: d.price, image: d.image || '', priceAt: deals?.updated_at },
      category: d.category || '제품',
      openAlert,
    },
  })

  return (
    <section className={s.section} aria-roledescription="carousel" aria-label={oldDay ? '값이 내렸던 가전' : '지금 사기 좋은 가전'}
      onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
      onFocus={() => setHover(true)} onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setHover(false) }}>
      <div className={s.sh}>
        <h2>{oldDay ? '값이 내렸던 가전' : '지금 사기 좋은 가전'}<small>{oldDay ? `${oldDay} 기준` : '30일 가격 기준'}</small>
          <Info label="선정 기준">
            최근 30일 안에 최저가를 새로 찍었거나 30일 평균보다 2% 넘게 내려간 제품을 골라요.
            품목 탭에서는 그 품목에서 매일 가격을 모으는 제품을 많이 내린 순으로 보여 주고 조건에 맞는 제품에만 최저가 표시를 붙여요. 가격 기록이 7일보다 짧은 제품은 그래프 없이 보여드려요.
          </Info>
        </h2>
        {canSlide && (
          <div className={s.railCtrl}>
            <button className={s.railPlay} onClick={() => setStopped(v => !v)} aria-pressed={stopped}>
              {stopped ? <IconPlayerPlay size={15} stroke={2} /> : <IconPlayerPause size={15} stroke={2} />}
              {stopped ? '자동 넘김' : '멈춤'}
            </button>
            <button className={s.railBtn} onClick={() => move(-1)} disabled={edge.start} aria-label="이전 제품">
              <IconChevronLeft size={18} stroke={2} />
            </button>
            <button className={s.railBtn} onClick={() => move(1)} aria-label="다음 제품">
              <IconChevronRight size={18} stroke={2} />
            </button>
          </div>
        )}
      </div>
      {!loading && tabs.length > 1 && (
        <div className={`${s.tabs} ${s.tabsWrap}`} role="tablist" aria-label="품목" style={{ marginBottom: 16 }}>
          {tabs.map(t => (
            <button key={t} role="tab" aria-selected={t === curCat} className={t === curCat ? s.tabOn : undefined} onClick={() => setCat(t)}>
              {t}
            </button>
          ))}
          {allTabs.length > TAB_LIMIT + 1 && (
            <button className={s.tabMore} onClick={() => setMoreTabs(v => !v)} aria-expanded={moreTabs}>
              {moreTabs ? '접기' : '품목 더 보기'}
              <IconChevronDown size={15} stroke={2} style={{ transform: moreTabs ? 'rotate(180deg)' : undefined }} />
            </button>
          )}
        </div>
      )}
      <div ref={railRef} className={s.rail} onScroll={updateEdge}
        onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={endDrag} onPointerLeave={endDrag}
        onClickCapture={onClickCapture}>
        {loading
          ? [0, 1, 2, 3].map(i => <div key={i} className={s.skel} />)
          : shown.map(d => <DealCard key={d.product_key} d={d} open={open} />)}
      </div>
      {!loading && deals.updated_at && (
        <p className={s.src}><IconDatabase size={15} stroke={1.8} />{deals.sources} 판매처 가격 · {kDate(deals.updated_at)} 기준</p>
      )}
    </section>
  )
}

/* ── 품목별 가격 흐름 (통계청) ───────────────────────────────── */
export function PriceMoves({ data }) {
  const navigate = useNavigate()
  const items = data?.items ?? []
  if (items.length < 3) return null
  const text = p => (p === 0 ? '변화 없음' : `${Math.abs(p)}% ${p > 0 ? '올랐어요' : '내렸어요'}`)
  return (
    <section className={s.section}>
      <div className={s.sh}>
        <h2>품목별 가격 흐름<small>1년 전 대비</small>
          <Info label="계산 기준">
            매달 발표되는 소비자물가지수의 가전 품목 값을 1년 전과 비교해요. 품목 전체의 평균 변화라서 모델마다 다를 수 있어요.
          </Info>
        </h2>
      </div>
      <ul className={s.moves}>
        {items.map(it => (
          <li key={it.name}>
            <button onClick={() => navigate(`/products/${encodeURIComponent(it.name)}`)}>
              <span>{it.name}</span>
              <b className={it.yoy_pct < 0 ? s.moveDown : undefined}>{text(it.yoy_pct)}</b>
            </button>
          </li>
        ))}
      </ul>
      <p className={s.src}><IconDatabase size={15} stroke={1.8} />{data.source}</p>
    </section>
  )
}

/* ── 검색량 급상승 ─────────────────────────────────────────── */
function Move({ change }) {
  if (change === 'new') return <span className={`${s.mv} ${s.mvNew}`}>NEW</span>
  if (change > 0) return <span className={`${s.mv} ${s.mvUp}`}>▲{change}</span>
  if (change < 0) return <span className={`${s.mv} ${s.mvDown}`}>▼{-change}</span>
  return <span className={s.mv} aria-label="변동 없음">–</span>
}

// 3주 검색량 막대 (그 전 주 · 전 주 · 이번 주) — 데이터랩 값 그대로 · 이번 주만 진하게
function WeekBars({ weeks }) {
  if (!weeks?.length) return null
  const max = Math.max(...weeks, 1)
  return (
    <span className={s.weekBars} aria-label={`3주 검색량 ${weeks.join(' · ')}`} title="3주 검색량 (그 전 주 · 전 주 · 이번 주)">
      {weeks.map((v, i) => (
        <span key={i} className={i === weeks.length - 1 ? s.weekBarNow : s.weekBar} style={{ height: `${Math.max(8, (v / max) * 100)}%` }} />
      ))}
    </span>
  )
}

export function RisingBox({ rising }) {
  const navigate = useNavigate()
  const [mode, setMode] = useState('rise')
  const [tab, setTab] = useState('전체')
  if (!rising?.groups) return null
  const tabs = rising.groups.filter(g => (rising[mode]?.[g] || []).length > 0)
  const curTab = tabs.includes(tab) ? tab : tabs[0]
  const rows = rising[mode]?.[curTab] || []

  return (
    <div className={s.box}>
      <div className={s.sh} style={{ marginBottom: 12 }}>
        <h2>검색량 {mode === 'rise' ? '급상승' : '인기'}<small>최근 7일</small>
          <Info label="순위 기준">
            네이버 데이터랩 검색량으로 {kDate(rising.period?.start)}~{kDate(rising.period?.end)}을 계산해요.
            급상승은 그 전 7일 대비 늘어난 비율 · 인기는 검색량 순서이고 ▲▼는 지난주 순위와 비교한 변화예요.
          </Info>
        </h2>
        <Link to="/trend" className={s.more}>트렌드 보기 <IconChevronRight size={16} /></Link>
      </div>
      <div className={s.ctrl}>
        <div className={s.pill} role="tablist" aria-label="순위 종류">
          {[['rise', '급상승'], ['pop', '인기']].map(([k, l]) => (
            <button key={k} role="tab" aria-selected={mode === k} className={mode === k ? s.pillOn : undefined} onClick={() => setMode(k)}>{l}</button>
          ))}
        </div>
        <span className={s.when}><IconClock size={14} stroke={1.8} />{kDate(rising.period?.end)}까지 · {rising.source}</span>
      </div>
      <div className={s.tabs} role="tablist" aria-label="품목 묶음">
        {tabs.map(t => (
          <button key={t} role="tab" aria-selected={t === curTab} className={t === curTab ? s.tabOn : undefined} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>
      <ul className={s.rank}>
        {rows.map(r => (
          <li key={r.name}>
            <button className={s.rankRow} onClick={() => navigate(`/products/${encodeURIComponent(r.name)}`)}>
              <span className={s.rankN}>{r.rank}</span>
              <Move change={r.change} />
              <span className={s.rankT}>{r.name}</span>
              {r.group && <span className={s.rankC}>{r.group}</span>}
              <WeekBars weeks={r.weeks} />
              {mode === 'rise' && (r.pct > 0
                ? <span className={s.rankUp}><IconArrowUpRight size={15} stroke={2} />{r.pct}%</span>
                : <span className={s.rankDown}><IconArrowDownRight size={15} stroke={2} />{Math.abs(r.pct)}%</span>)}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ── 가격 알림 안내 ───────────────────────── */
export function AlertCard({ isLoggedIn, name, alerts, summary, paused }) {
  const [showAll, setShowAll] = useState(false)
  const navigate = useNavigate()
  if (!isLoggedIn) {
    return (
      <div className={s.alert}>
        <h3>원하는 가격이 되면<br />바로 알려드려요</h3>
        <p>목표 가격을 정해 두면 그 가격에 도달하거나 30일 최저가가 갱신될 때 알림을 보내드려요.{paused && ' 지금은 새 가격이 들어오지 않아 알림이 잠시 쉬고 있어요.'}</p>
        <button className={s.alertCta} onClick={() => navigate('/login')}>로그인하고 알림 설정하기</button>
      </div>
    )
  }
  const all = alerts || []
  const list = showAll ? all : all.slice(0, 3)   // 처음엔 3개 · 더 보기를 누르면 전부
  const count = summary?.alerts?.count ?? alerts?.length
  const limit = summary?.alerts?.limit
  return (
    <div className={s.alert}>
      <h3>{name ? `${name}님의 ` : ''}가격 알림</h3>
      <p>
        {paused ? '지금은 새 가격이 들어오지 않아 알림이 잠시 쉬고 있어요.' : '목표가에 도달하거나 30일 최저가가 갱신되면 바로 알려드려요.'}
        {count != null && ` 지금 ${count}개 등록됨${limit ? ` · 최대 ${limit}개` : ''}`}
      </p>
      {list.length > 0 ? (
        <div className={s.alertList}>
          {list.map(a => {
            const reached = a.min_price != null && a.target_price && a.min_price <= a.target_price
            return (
              <div key={a.alert_id ?? a.product_name} className={s.alertRow}>
                {reached ? <IconBellRinging size={20} stroke={1.8} /> : <IconBell size={20} stroke={1.8} />}
                <div>
                  <b>{a.product_name}</b>
                  <span className={s.alertMeta}>
                    {a.target_price ? `목표가 ${won(a.target_price)}` : ''}
                    {a.min_price != null ? ` · 지금 ${won(a.min_price)}` : ''}
                    {reached ? ' · 목표가 도달' : a.min_price != null && a.target_price ? ` · ${won(a.min_price - a.target_price)} 남음` : ''}
                  </span>
                </div>
              </div>
            )
          })}
          {all.length > 3 && (
            <button className={s.alertMore} onClick={() => setShowAll(v => !v)} aria-expanded={showAll}>
              {showAll ? '접기' : `${all.length - 3}개 더 보기`}
              <IconChevronDown size={16} stroke={2} style={{ transform: showAll ? 'rotate(180deg)' : undefined }} />
            </button>
          )}
        </div>
      ) : (
        <div className={s.alertRow}><IconBell size={22} stroke={1.8} /><div>아직 등록한 알림이 없어요. 제품 화면에서 종 버튼을 눌러 등록해 보세요.</div></div>
      )}
      <button className={s.alertCta} onClick={() => navigate('/alerts')}>
        가격 알림 관리하기
      </button>
    </div>
  )
}

/* ── 이렇게 분석해요 ───────────────────────────────────────── */
const STEPS = [
  { Icon: IconReceipt2, t: '판매처 가격', d: '여러 판매처에서 모은 최저가와 30일 흐름을 보여드려요', src: '다나와 · 에누리' },
  { Icon: IconChartLine, t: '검색량 추이', d: '사람들이 지금 얼마나 찾는지 주 단위로 보여드려요', src: '네이버 데이터랩' },
  { Icon: IconMessageCheck, t: '실사용 후기', d: '블로그 광고 글을 걸러 낸 실제 사용자 후기만 모아드려요', src: '네이버 블로그' },
  { Icon: IconFileAnalytics, t: 'AI 리포트', d: '모은 데이터를 근거로 장단점과 구매 포인트를 정리해드려요', src: '위 3가지 데이터' },
]
export function AnalysisSteps() {
  return (
    <section className={s.section}>
      <div className={s.sh}><h2>이렇게 분석해요</h2></div>
      <div className={s.steps}>
        {STEPS.map(({ Icon, t, d, src }) => (
          <div key={t} className={s.step}>
            <Icon size={26} stroke={1.7} />
            <h4>{t}</h4>
            <p>{d}</p>
            <div className={s.stepSrc}>출처 · {src}</div>
          </div>
        ))}
      </div>
    </section>
  )
}

/* ── AI 상담원 ─────────────────────────────────────────────── */
const AI_QUESTIONS = ['원룸 제습기 추천', '18평 에어컨 몇 평형?']
export function AiBanner() {
  const navigate = useNavigate()
  return (
    <div className={s.ai}>
      <div className={s.aiAv}><IconHeadset size={28} stroke={1.7} /></div>
      <div><h3>AI 상담원</h3><p>우리 집에 맞는 가전을 물어보세요</p></div>
      <div className={s.aiQ}>
        {AI_QUESTIONS.map(q => <button key={q} onClick={() => navigate('/chat', { state: { q } })}>{q}</button>)}
      </div>
      <button className={s.aiGo} onClick={() => navigate('/chat')}>상담 시작</button>
    </div>
  )
}

/* ── 푸터 ──────────────────────────────────────────────────── */
export function HomeFooter() {
  return (
    <footer className={s.footer}>
      <div className={s.wrap}>
        <div><b>가전무쌍</b><br />가전 가격 · 트렌드 인사이트</div>
        <div className={s.footLinks}>
          <Link to="/terms">이용약관</Link> · <Link to="/privacy">개인정보처리방침</Link> ·
          <span>문의 <a href="mailto:gajeonmussang@gmail.com">gajeonmussang@gmail.com</a></span>
        </div>
      </div>
    </footer>
  )
}
