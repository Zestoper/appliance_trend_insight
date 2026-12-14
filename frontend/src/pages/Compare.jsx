import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import styles from '../styles/Compare.module.css'
import { useAuth } from '../context/AuthContext'
import { API_BASE } from '../config'
import { fetchProductSpecs, kindLabel, releaseLabel, capacityNum, energyNum } from '../utils/productSpecs'
import { Bell, Heart, Lock, MessageCircle, Sparkles, TriangleAlert, X } from 'lucide-react'

function SearchSlot({ slotNum, onAdd, alreadyIds, collapsible = false, isOpen = true, onOpen }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [searching, setSearching] = useState(false)
  const timerRef = useRef(null)

  const favs = (() => {
    try { return JSON.parse(localStorage.getItem('applens_favs') || '[]') }
    catch { return [] }
  })()
  const availableFavs = favs.filter(f => !alreadyIds.includes(f.id))

  useEffect(() => {
    if (!query.trim()) { setResults([]); return }
    clearTimeout(timerRef.current)
    timerRef.current = setTimeout(() => {
      setSearching(true)
      fetch(`${API_BASE}/api/naver/products?query=${encodeURIComponent(query)}&page=1&display=15`)
        .then(r => r.json())
        .then(data => { setResults(data.items ?? []); setSearching(false) })
        .catch(() => setSearching(false))
    }, 400)
    return () => clearTimeout(timerRef.current)
  }, [query])

  function pick(p) { onAdd(p); setQuery(''); setResults([]) }

  if (collapsible && !isOpen) {
    return (
      <div className={styles.slotCollapsed} onClick={onOpen}>
        <span className={styles.slotCollapsedPlus}>+</span>
        <span className={styles.slotCollapsedLabel}>제품 추가</span>
      </div>
    )
  }

  return (
    <div className={styles.slot}>
      <div className={styles.slotTop}>
        <span className={styles.slotBadge}>{slotNum}</span>
        <span className={styles.slotLabel}>제품 추가</span>
      </div>
      <div className={styles.searchWrap}>
        <svg className={styles.searchIcon} width="14" height="14" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
          <circle cx="11" cy="11" r="7" /><line x1="16.5" y1="16.5" x2="22" y2="22" />
        </svg>
        <input
          className={styles.searchInput}
          placeholder="제품명 검색..."
          value={query}
          onChange={e => setQuery(e.target.value)}
        />
        {searching && <span className={styles.spinner} />}
      </div>
      <div className={styles.slotBody}>
        {results.length > 0 && (
          <ul className={styles.list}>
            {results.map(p => (
              <li key={p.id} className={styles.listItem} onClick={() => pick(p)}>
                {p.image && <img src={p.image} alt={p.title} className={styles.listImg} />}
                <div className={styles.listInfo}>
                  <p className={styles.listName}>{p.title}</p>
                  <p className={styles.listPrice}>{p.price > 0 ? `${p.price.toLocaleString()}원` : '가격 미정'}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
        {query.trim() && !searching && results.length === 0 && (
          <p className={styles.noResult}>검색 결과 없음</p>
        )}
        {!query.trim() && availableFavs.length > 0 && (
          <div className={styles.favSection}>
            <p className={styles.favTitle}><Heart size="1em" fill="currentColor" /> 즐겨찾기</p>
            <ul className={styles.list}>
              {availableFavs.map(f => (
                <li key={f.id} className={styles.listItem} onClick={() => pick(f)}>
                  {f.image && <img src={f.image} alt={f.title} className={styles.listImg} />}
                  <div className={styles.listInfo}>
                    <p className={styles.listName}>{f.title}</p>
                    <p className={styles.listPrice}>{f.price > 0 ? `${f.price.toLocaleString()}원` : '가격 미정'}</p>
                  </div>
                  <span className={styles.addBadge}>추가</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {!query.trim() && availableFavs.length === 0 && (
          <div className={styles.emptyHint}>
            <span className={styles.emptyPlus}>+</span>
            <p>검색하거나<br /><Heart size="1em" fill="currentColor" /> 즐겨찾기에서 추가</p>
          </div>
        )}
      </div>
    </div>
  )
}


// ── 비교 머리: 제품 카드 (스크롤해도 위에 붙어 있음) ─────────────
function HeadCard({ product, spec, isCheapest, onRemove, onReport }) {
  const kind = kindLabel(spec?.specs?.kind)
  const meta = [product.brand || spec?.brand, kind, spec?.specs?.capacity].filter(Boolean).join(' · ')
  return (
    <div className={`${styles.headCard} ${isCheapest ? styles.headCardBest : ''}`}>
      {isCheapest && <span className={styles.headBadge}>가장 저렴</span>}
      <button className={styles.headRemove} onClick={onRemove} aria-label="비교에서 빼기"><X size="1em" /></button>
      <div className={styles.headImgWrap}>
        {product.image
          ? <img src={product.image} alt="" className={styles.headImg} />
          : <span className={styles.headImgEmpty}>사진 없음</span>}
      </div>
      {meta && <p className={styles.headMeta}>{meta}</p>}
      <p className={styles.headName}>{product.title}</p>
      <p className={styles.headPrice}>{product.price > 0 ? `${product.price.toLocaleString()}원` : '가격 미정'}</p>
      <button className={styles.headBtn} onClick={onReport}>제품 보기</button>
    </div>
  )
}

// 행 하나: vals는 제품 순서대로 (없으면 null) · best는 강조할 칸 번호들
function CmpTable({ title, rows, names, diffOnly }) {
  const shown = rows.filter(r => {
    const vals = r.vals.map(v => (v === null || v === undefined || v === '' ? null : String(v)))
    if (vals.every(v => v === null)) return false            // 어느 제품에도 값이 없으면 숨김
    if (diffOnly && vals.every(v => v === vals[0])) return false   // 다른 점만 보기
    return true
  })
  if (shown.length === 0) return null
  return (
    <section className={styles.tblSection}>
      <h2 className={styles.tblTitle}>{title}</h2>
      <div className={styles.tblScroll}>
        <table className={styles.tbl}>
          <thead>
            <tr>
              <th scope="col" className={styles.tblLabelHead}>항목</th>
              {names.map((n, i) => <th key={i} scope="col" style={{ width: `${78 / names.length}%` }}>{n}</th>)}
            </tr>
          </thead>
          <tbody>
            {shown.map(r => (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                {r.vals.map((v, i) => {
                  const best = r.best?.includes(i)
                  return (
                    <td key={i} className={best ? styles.tblBest : ''}>
                      {v === null || v === undefined || v === '' ? <span className={styles.tblNone}>정보 없음</span> : (r.fmt ? r.fmt(v) : v)}
                      {best && r.bestLabel && <span className={styles.tblBestTag}>{r.bestLabel}</span>}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

// 숫자 값들 중 가장 좋은 칸 (동점이면 모두 · 값이 하나뿐이면 강조 안 함)
function bestOf(nums, mode = 'max') {
  const valid = nums.map((v, i) => ({ v, i })).filter(x => typeof x.v === 'number' && !Number.isNaN(x.v))
  if (valid.length < 2) return []
  const target = mode === 'max' ? Math.max(...valid.map(x => x.v)) : Math.min(...valid.map(x => x.v))
  const hits = valid.filter(x => x.v === target)
  return hits.length === valid.length ? [] : hits.map(x => x.i)
}

// ── 메인 ─────────────────────────────────────────────────
const MAX_SLOTS = 3

// 제품 카테고리별 관련 브랜드 (제품 선택 시 이 목록으로 교체)
const PRODUCT_BRANDS = {
  '에어컨':       ['삼성', 'LG', '캐리어', '위니아'],
  '냉장고':       ['삼성', 'LG', '위니아'],
  '세탁기':       ['삼성', 'LG'],
  '건조기':       ['삼성', 'LG', '린나이'],
  'TV':           ['삼성', 'LG', '소니'],
  '선풍기':       ['삼성', 'LG', '다이슨'],
  '공기청정기':   ['삼성', 'LG', '위닉스', '코웨이', '다이슨'],
  '제습기':       ['삼성', 'LG', '위닉스'],
  '가습기':       ['삼성', 'LG', '위닉스', '다이슨', '필립스'],
  '로봇청소기':   ['삼성', 'LG', '로보락', '에코백스'],
  '식기세척기':   ['삼성', 'LG', '보쉬'],
  '에어프라이어':  ['필립스', '테팔', '쿠쿠', '삼성', 'LG'],
  '전자레인지':   ['삼성', 'LG'],
  '전기밥솥':     ['쿠쿠', '쿠첸', '삼성', 'LG'],
  '헤어드라이어': ['다이슨', '삼성', 'LG', '필립스', '파나소닉'],
}

const DEFAULT_BRANDS = ['삼성', 'LG', '위닉스', '캐리어', '다이슨', '코웨이', '쿠쿠', '쿠첸', '위니아', '린나이', '로보락', '필립스']

const FILTER_GROUPS = [
  {
    key: 'product',
    label: '제품',
    options: ['에어컨', '냉장고', '세탁기', '건조기', '공기청정기', '로봇청소기', '식기세척기', 'TV', '전자레인지', '에어프라이어', '선풍기', '가습기', '제습기', '전기밥솥', '헤어드라이어'],
  },
  {
    key: 'brand',
    label: '브랜드',
    options: DEFAULT_BRANDS,
  },
  {
    key: 'price',
    label: '가격',
    options: ['~5만원', '5~20만원', '20~50만원', '50~80만원', '80만원~'],
    ranges: [[0, 50000], [50000, 200000], [200000, 500000], [500000, 800000], [800000, Infinity]],
  },
  {
    key: 'sort',
    label: '정렬',
    options: ['관련순', '가격 낮은순', '가격 높은순', '최신순'],
    sortMap: { '관련순': 'sim', '가격 낮은순': 'asc', '가격 높은순': 'dsc', '최신순': 'date' },
  },
]

const PRODUCT_SUBTYPES = {
  '에어컨':    ['벽걸이형', '스탠드형', '창문형', '2in1'],
  '냉장고':    ['일반형', '양문형', '4도어', '소형/미니'],
  '세탁기':    ['드럼', '통돌이', '미니세탁기'],
  '건조기':    ['히트펌프', '콘덴서', '가스'],
  '공기청정기':['스탠드형', '소형', '벽걸이형', '차량용'],
  '로봇청소기':['일반형', '물걸레겸용', '올인원', '스테이션형'],
  '식기세척기':['빌트인', '일반형', '미니/소형'],
  'TV':        ['OLED', 'QLED', '일반 LED', '미니LED', '포터블'],
  '전자레인지': ['단독형', '오븐겸용', '스팀겸용'],
  '에어프라이어':['소형(1~3L)', '중형(4~6L)', '대형(7L+)', '오븐형'],
  '선풍기':    ['일반형', '탑 팬', '스탠드형', '서큘레이터'],
  '가습기':    ['초음파식', '가열식', '기화식', '복합형'],
  '제습기':    ['소형', '중형', '대형'],
  '전기밥솥':  ['미니/1~3인용', '일반(4~6인용)', '대형(10인+)', '압력식', '직화식'],
  '헤어드라이어': ['일반형', '무선형', '전문가용', '대풍량'],
}

export default function Compare() {
  const navigate = useNavigate()

  const { isLoggedIn, token } = useAuth()

  const [list,            setList]            = useState([])
  const [reports,         setReports]         = useState([null, null, null])
  const [loading,         setLoading]         = useState([false, false, false])
  const [thirdSlotOpen,   setThirdSlotOpen]   = useState(false)
  const [aiCompare,       setAiCompare]       = useState(null)
  const [aiCmpLoading,    setAiCmpLoading]    = useState(false)
  const [filters,         setFilters]         = useState({ product: null, brand: null, price: null, sort: null, subtype: null })
  const [catProducts,     setCatProducts]     = useState([])
  const [catLoading,      setCatLoading]      = useState(false)
  const [catMismatch,     setCatMismatch]     = useState(null)  // { current, incoming }

  // 필터 조합으로 상품 목록 fetch
  useEffect(() => {
    const { product, brand, price, sort, subtype } = filters
    if (!product && !brand && !price) { setCatProducts([]); return }

    // 검색어: 브랜드 + 세부타입 + 제품 조합
    const query = [brand, subtype, product].filter(Boolean).join(' ') || '가전제품'
    // 가격순 정렬은 Naver API에 맡기면 렌탈(1원) 제품이 100개 채워지므로 sim으로 fetch 후 클라이언트 정렬
    const apiSort = sort === '최신순' ? 'date' : 'sim'

    setCatLoading(true)
    setCatProducts([])

    const categoryParam = product ? `&category=${encodeURIComponent(product)}` : ''
    fetch(`${API_BASE}/api/naver/products?query=${encodeURIComponent(query)}&page=1&display=100&sort=${apiSort}${categoryParam}`)
      .then(r => r.json())
      .then(data => {
        let items = (data.items ?? []).filter(p => !p.title.includes('렌탈') && p.price !== 1)
        // 네이버 쇼핑 검색은 "LG TV"처럼 브랜드를 검색어에 넣어도 텍스트 관련도로만
        // 찾기 때문에 실제로는 다른 브랜드(삼성 등) 제품도 섞여 들어온다 — brand 필드로
        // 한 번 더 걸러야 진짜 그 브랜드만 남는다. "LG전자"/"삼성전자"처럼 정식 법인명이
        // 붙어 있어 완전 일치 대신 부분 포함으로 비교한다.
        if (brand) {
          items = items.filter(p => p.brand && p.brand.includes(brand))
        }
        if (price) {
          const priceGroup = FILTER_GROUPS.find(g => g.key === 'price')
          const priceIdx = priceGroup.options.indexOf(price)
          if (priceIdx !== -1) {
            const [min, max] = priceGroup.ranges[priceIdx]
            items = items.filter(p => p.price > 0 && p.price >= min && p.price < max)
          }
        }
        if (sort === '가격 낮은순') items = [...items].sort((a, b) => a.price - b.price)
        else if (sort === '가격 높은순') items = [...items].sort((a, b) => b.price - a.price)
        setCatProducts(items.slice(0, 30))
        setCatLoading(false)
      })
      .catch(() => setCatLoading(false))
  }, [filters])

  useEffect(() => {
    list.forEach((product, idx) => {
      if (!product) return
      setLoading(prev => { const n = [...prev]; n[idx] = true; return n })
      fetch(`${API_BASE}/api/report?query=${encodeURIComponent(product.title)}`)
        .then(r => r.json())
        .then(data => {
          setReports(prev => { const n = [...prev]; n[idx] = data; return n })
          setLoading(prev => { const n = [...prev]; n[idx] = false; return n })
        })
        .catch(() => setLoading(prev => { const n = [...prev]; n[idx] = false; return n }))
    })
  }, [list])

  // 로그인 상태이고 제품 2개 이상일 때 AI 비교 호출
  useEffect(() => {
    const filled = list.filter(Boolean)
    if (!isLoggedIn || filled.length < 2) { setAiCompare(null); return }
    setAiCmpLoading(true)
    setAiCompare(null)
    fetch(
      `${API_BASE}/api/ai-compare?q1=${encodeURIComponent(filled[0].title)}&q2=${encodeURIComponent(filled[1].title)}`,
      { headers: { Authorization: `Bearer ${token}` } }
    )
      .then(r => r.ok ? r.json() : Promise.reject())
      .then(data => { setAiCompare(data); setAiCmpLoading(false) })
      .catch(() => { setAiCompare(null); setAiCmpLoading(false) })
  }, [list, isLoggedIn, token])

  // 현재 비교 중인 카테고리 (카테고리 있는 첫 제품 기준)
  const compareCategory = list.filter(Boolean).map(p => p.category).find(Boolean) ?? null

  function add(product, idx, category = null) {
    // 카테고리 불일치 체크
    if (category && compareCategory && category !== compareCategory) {
      setCatMismatch({ current: compareCategory, incoming: category })
      return
    }
    const updated = [...list]
    updated[idx] = {
      id: product.id, title: product.title, image: product.image,
      price: product.price, brand: product.brand, link: product.link,
      mallName: product.mallName, release: product.release,
      reviewCount: product.reviewCount, reviewScore: product.reviewScore,
      category,
    }
    setList([...updated])
  }

  function remove(idx) {
    const pad = arr => { const a = [...arr]; while (a.length < MAX_SLOTS) a.push(null); return a }
    setList(prev   => prev.filter((_, i) => i !== idx))
    setReports(prev => pad(prev.filter((_, i) => i !== idx).map(v => v ?? null)))
    setLoading(prev => pad(prev.filter((_, i) => i !== idx).map(v => v ?? false)))
    setThirdSlotOpen(false)
  }

  const alreadyIds = list.filter(Boolean).map(p => p.id)
  const filled     = list.filter(Boolean)

  // 제품 세부 정보 (에누리 사양) — 제품 id별로 받아 둔다
  const [specs, setSpecs] = useState({})
  const [diffOnly, setDiffOnly] = useState(false)
  const [alertMsg, setAlertMsg] = useState('')
  const [alertBusy, setAlertBusy] = useState(false)

  useEffect(() => {
    list.filter(Boolean).forEach(p => {
      if (specs[p.id] !== undefined) return
      setSpecs(prev => ({ ...prev, [p.id]: 'loading' }))
      fetchProductSpecs(p, { variants: false })
        .then(d => setSpecs(prev => ({ ...prev, [p.id]: d })))
    })
  }, [list])

  function getTrendScore(r) {
    const data = r?.datalab?.data ?? []
    const recent = data.slice(-28)   // 일별 데이터 → 최근 4주(28일)
    return recent.length > 0
      ? Math.round(recent.reduce((s, d) => s + d.ratio, 0) / recent.length)
      : null
  }

  const sp       = list.map(p => { const d = p ? specs[p.id] : null; return d && d !== 'loading' ? d : null })
  const prices   = list.map(p => p?.price > 0 ? p.price : null)
  const cheapest = bestOf(prices, 'min')
  const minPrice = Math.min(...prices.filter(Boolean))
  const names    = list.map((p, i) => sp[i]?.model || p?.brand || `제품 ${i + 1}`)
  const specLoading = list.some(p => p && specs[p.id] === 'loading')

  const priceRows = [
    { label: '지금 최저가', vals: prices, best: cheapest, bestLabel: '가장 저렴', fmt: v => `${v.toLocaleString()}원` },
    { label: '가장 싼 것과 차이', vals: prices.map(v => (v && prices.filter(Boolean).length >= 2 ? v - minPrice : null)),
      fmt: v => (v === 0 ? '기준' : `+${v.toLocaleString()}원`) },
  ]
  const caps = sp.map(d => d?.specs?.capacity ?? null)
  const energies = sp.map(d => d?.specs?.energy ?? null)
  const releases = list.map((p, i) => sp[i]?.release ?? p?.release ?? null)
  const detailRows = [
    { label: '분류',        vals: sp.map(d => kindLabel(d?.specs?.kind)) },
    { label: '형태',        vals: sp.map(d => (d?.specs?.types?.length ? d.specs.types.join(' · ') : null)) },
    { label: '용량',        vals: caps, best: bestOf(caps.map(capacityNum), 'max'), bestLabel: '가장 큼' },
    { label: '에너지 효율', vals: energies, best: bestOf(energies.map(energyNum), 'min'), bestLabel: '가장 좋음' },
    { label: '등록 연도',   vals: releases.map(releaseLabel),
      best: bestOf(releases.map(r => (r ? Number(r.replace('-', '')) : null)), 'max'), bestLabel: '가장 최신' },
    { label: '색상',        vals: sp.map(d => (d?.specs?.colors?.length ? d.specs.colors.join(' · ') : null)) },
    { label: '재질',        vals: sp.map(d => d?.specs?.finish ?? null) },
    { label: '크기 (가로×높이×깊이)', vals: sp.map(d => d?.specs?.size?.replace(/x/g, '×') ?? null) },
  ]
  const reviewCnt = list.map((p, i) => sp[i]?.reviewCount || p?.reviewCount || null)
  const reviewScore = list.map((p, i) => sp[i]?.reviewScore || p?.reviewScore || null)
  const sellers = sp.map(d => d?.sellerCount || null)
  const trends = reports.slice(0, list.length).map(getTrendScore)
  const reviewRows = [
    { label: '후기 수',    vals: reviewCnt, best: bestOf(reviewCnt, 'max'), bestLabel: '가장 많음', fmt: v => `${v.toLocaleString()}개` },
    { label: '평점',       vals: reviewScore, best: bestOf(reviewScore, 'max'), fmt: v => `${Number(v).toFixed(1)} / 5` },
    { label: '판매처 수',  vals: sellers, best: bestOf(sellers, 'max'), fmt: v => `${v.toLocaleString()}곳` },
    { label: '검색 관심도 (최근 4주 평균)', vals: trends, best: bestOf(trends, 'max'), fmt: v => `${v} / 100` },
  ]

  // 비교 중인 제품 모두 가격 알림 — 지금 가격보다 내려가면 알려 준다
  async function alertAll() {
    if (!isLoggedIn) { navigate('/login'); return }
    setAlertBusy(true)
    let ok = 0, dup = 0, fail = ''
    for (const p of filled) {
      if (!(p.price > 0)) continue
      try {
        const res = await fetch(`${API_BASE}/api/user/alerts`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
          body: JSON.stringify({
            product_name: p.title, target_price: p.price - 1, current_price: p.price,
            product_url: p.link ?? '', alert_type: 'below', image: p.image || null,
          }),
        })
        if (res.ok) ok += 1
        else if (res.status === 409) dup += 1
        else {
          const j = await res.json().catch(() => ({}))
          fail = typeof j.detail === 'string' ? j.detail : '알림을 등록하지 못했어요'
          break
        }
      } catch { fail = '알림을 등록하지 못했어요'; break }
    }
    setAlertBusy(false)
    const parts = []
    if (ok) parts.push(`${ok}개 등록했어요 · 지금 가격보다 내려가면 알려 드려요`)
    if (dup) parts.push(`${dup}개는 이미 등록되어 있어요`)
    if (fail) parts.push(fail)
    setAlertMsg(parts.join(' · '))
  }

  function askAi() {
    const q = filled.length >= 2
      ? `${filled.map(p => p.title).join(' vs ')} 중에 뭘 사면 좋을까요?`
      : ''
    navigate('/chat', { state: { q } })
  }

  return (
    <div className={styles.page}>
      <Navbar />
      <div className={styles.container}>

        <div className={styles.header}>
          <span className={styles.breadcrumb} onClick={() => navigate('/')}>홈</span>
          <span className={styles.sep}>›</span>
          <span>제품 비교</span>
        </div>

        <div className={styles.titleRow}>
          <h1 className={styles.title}>제품 비교</h1>
          <p className={styles.subtitle}>최대 3개 제품을 나란히 비교해보세요</p>
        </div>

        {/* 필터 섹션 */}
        <div className={styles.catSection}>
          <div className={styles.filterRows}>
            {/* 순서: 제품 → 브랜드 → 타입(동적) → 가격 → 정렬 */}
            {['product', 'brand'].map(key => {
              const group = FILTER_GROUPS.find(g => g.key === key)
              // 브랜드: 제품 선택 시 해당 카테고리 브랜드로 동적 교체
              const options = key === 'brand' && filters.product && PRODUCT_BRANDS[filters.product]
                ? PRODUCT_BRANDS[filters.product]
                : group.options
              return (
                <div key={key} className={styles.filterRow}>
                  <span className={styles.filterLabel}>{group.label}</span>
                  <div className={styles.filterChips}>
                    {options.map(opt => (
                      <button
                        key={opt}
                        className={`${styles.catTab} ${filters[key] === opt ? styles.catTabActive : ''}`}
                        onClick={() => setFilters(prev => {
                          const next = { ...prev, [key]: prev[key] === opt ? null : opt }
                          if (key === 'product') { next.subtype = null; next.brand = null }
                          return next
                        })}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
              )
            })}

            {/* 타입 — 제품 선택 시만 표시 */}
            {filters.product && PRODUCT_SUBTYPES[filters.product] && (
              <div className={styles.filterRow}>
                <span className={styles.filterLabel}>타입</span>
                <div className={styles.filterChips}>
                  {PRODUCT_SUBTYPES[filters.product].map(opt => (
                    <button
                      key={opt}
                      className={`${styles.catTab} ${filters.subtype === opt ? styles.catTabActive : ''}`}
                      onClick={() => setFilters(prev => ({
                        ...prev,
                        subtype: prev.subtype === opt ? null : opt,
                      }))}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {['price', 'sort'].map(key => {
              const group = FILTER_GROUPS.find(g => g.key === key)
              return (
                <div key={key} className={styles.filterRow}>
                  <span className={styles.filterLabel}>{group.label}</span>
                  <div className={styles.filterChips}>
                    {group.options.map(opt => (
                      <button
                        key={opt}
                        className={`${styles.catTab} ${filters[key] === opt ? styles.catTabActive : ''}`}
                        onClick={() => setFilters(prev => ({
                          ...prev,
                          [key]: prev[key] === opt ? null : opt,
                        }))}
                      >
                        {opt}
                      </button>
                    ))}
                  </div>
                </div>
              )
            })}
          </div>

          {(filters.product || filters.brand || filters.price || filters.sort) && (
            <div className={styles.catPickerWrap}>
              <div className={styles.catPickerHeader}>
                <span className={styles.catPickerQuery}>
                  {[filters.brand, filters.subtype, filters.product].filter(Boolean).join(' ')}
                  {filters.price && ` · ${filters.price}`}
                  {filters.sort && ` · ${filters.sort}`}
                </span>
                <button
                  className={styles.catClearBtn}
                  onClick={() => setFilters({ product: null, brand: null, price: null, sort: null, subtype: null })}
                >
                  필터 초기화
                </button>
              </div>
              {catLoading ? (
                <div className={styles.catLoading}>
                  {Array.from({ length: 5 }).map((_, i) => (
                    <div key={i} className={styles.catSkeleton} />
                  ))}
                </div>
              ) : catProducts.length === 0 ? (
                <p className={styles.catEmpty}>검색 결과가 없어요. 다른 조건을 선택해보세요.</p>
              ) : (
                <div className={styles.catProducts}>
                  {catProducts.map(p => {
                    const alreadyAdded = list.some(l => l?.id === p.id)
                    const isFull = list.filter(Boolean).length >= MAX_SLOTS
                    return (
                      <button
                        key={p.id}
                        className={`${styles.catProductCard} ${alreadyAdded ? styles.catProductAdded : ''}`}
                        onClick={() => {
                          if (alreadyAdded || isFull) return
                          const nextIdx = list.length < MAX_SLOTS ? list.length : -1
                          if (nextIdx === -1) return
                          add(p, nextIdx, filters.product ?? null)
                          if (nextIdx === 2) setThirdSlotOpen(false)
                        }}
                        disabled={alreadyAdded || isFull}
                        title={isFull && !alreadyAdded ? '최대 3개까지 비교 가능' : ''}
                      >
                        <div className={styles.catImgWrap}>
                          {p.image
                            ? <img src={p.image} alt={p.title} className={styles.catImg} />
                            : <span className={styles.catImgFallback}>—</span>
                          }
                        </div>
                        <p className={styles.catProductName}>{p.title}</p>
                        <p className={styles.catProductPrice}>
                          {p.price > 0 ? `${p.price.toLocaleString()}원` : '가격 미정'}
                        </p>
                        {alreadyAdded
                          ? <span className={styles.catAddedBadge}>추가됨</span>
                          : <span className={styles.catAddBtn}>+ 비교 추가</span>
                        }
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          )}
        </div>

        {/* 비교 머리 — 제품 카드 (스크롤해도 위에 붙어 있음) */}
        <div
          className={styles.headGrid}
          style={{
            gridTemplateColumns: filled.length >= 2 && list.length < MAX_SLOTS && !thirdSlotOpen
              ? `repeat(${filled.length}, minmax(0, 1fr)) 96px`        // 3번째 칸은 접힌 "제품 추가" 버튼만
              : `repeat(${Math.min(list.length + 1, MAX_SLOTS)}, minmax(0, 1fr))`,
          }}
        >
          {list.map((product, idx) => product && (
            <HeadCard
              key={product.id}
              product={product}
              spec={sp[idx]}
              isCheapest={cheapest.includes(idx)}
              onRemove={() => { remove(idx); setAlertMsg('') }}
              onReport={() => navigate(`/report/${encodeURIComponent(product.id)}`, { state: { product, category: product.category || compareCategory || '제품' } })}
            />
          ))}
          {list.length < MAX_SLOTS && (
            <SearchSlot
              key={`slot-${list.length}`}
              slotNum={list.length + 1}
              onAdd={p => { add(p, list.length, compareCategory); setThirdSlotOpen(false) }}
              alreadyIds={alreadyIds}
              collapsible={filled.length >= 2}
              isOpen={filled.length >= 2 ? thirdSlotOpen : true}
              onOpen={() => setThirdSlotOpen(true)}
            />
          )}
        </div>

        {filled.length >= 2 && (
          <>
            <div className={styles.tblToolbar}>
              <p className={styles.tblHint}>
                {specLoading ? '제품 세부 정보를 불러오는 중이에요…' : '더 나은 값에 표시가 붙어요 · 사양은 에누리 상품 정보 기준'}
              </p>
              <label className={styles.diffToggle}>
                <input type="checkbox" checked={diffOnly} onChange={e => setDiffOnly(e.target.checked)} />
                다른 점만 보기
              </label>
            </div>

            <CmpTable title="가격" rows={priceRows} names={names} diffOnly={diffOnly} />
            <CmpTable title="세부 정보" rows={detailRows} names={names} diffOnly={diffOnly} />
            <CmpTable title="후기 · 관심" rows={reviewRows} names={names} diffOnly={diffOnly} />

            {/* AI 한 줄 정리 + 버튼 */}
            <section className={styles.aiBox}>
              <div className={styles.aiBoxHead}><Sparkles size="1em" /> AI 한 줄 정리</div>
              {!isLoggedIn ? (
                <p className={styles.aiBoxText}>
                  <Lock size="1em" /> 로그인하면 두 제품이 각각 어떤 분께 맞는지 AI가 정리해 드려요
                </p>
              ) : aiCmpLoading ? (
                <p className={styles.aiBoxText}>후기와 뉴스를 읽고 정리하는 중이에요…</p>
              ) : aiCompare?.products?.length && !aiCompare.error ? (
                <>
                  <div className={styles.aiFitGrid}>
                    {aiCompare.products.slice(0, 2).map((p, i) => (p.fit || p.summary) && (
                      <div key={i} className={`${styles.aiFit} ${aiCompare.winner === i ? styles.aiFitPick : ''}`}>
                        <p className={styles.aiFitWho}>이런 분께 · {names[i]}</p>
                        <p className={styles.aiFitText}>{p.fit || p.summary}</p>
                      </div>
                    ))}
                  </div>
                  {aiCompare.verdict && <p className={styles.aiBoxText}>{aiCompare.verdict}</p>}
                  {filled.length > 2 && <p className={styles.aiBoxNote}>AI 정리는 앞의 두 제품 기준이에요</p>}
                </>
              ) : (
                <p className={styles.aiBoxText}>이번에는 AI 정리를 만들지 못했어요. 아래 버튼으로 AI 상담원에게 직접 물어보세요.</p>
              )}
              <div className={styles.aiBoxBtns}>
                <button className={styles.aiAskBtn} onClick={askAi}><MessageCircle size="1em" /> AI에게 물어보기</button>
                <button className={styles.aiAlertBtn} onClick={alertAll} disabled={alertBusy}>
                  <Bell size="1em" /> {alertBusy ? '등록 중…' : `${filled.length === 2 ? '두' : '세'} 제품 가격 알림 받기`}
                </button>
              </div>
              {alertMsg && <p className={styles.aiBoxNote}>{alertMsg}{' '}<button className={styles.linkBtn} onClick={() => navigate('/alerts')}>가격 알림 관리</button></p>}
            </section>
          </>
        )}

      </div>

      {/* 카테고리 불일치 모달 */}
      {catMismatch && (
        <div className={styles.modalOverlay} onClick={() => setCatMismatch(null)}>
          <div className={styles.modal} onClick={e => e.stopPropagation()}>
            <div className={styles.modalIcon}><TriangleAlert size="1em" /></div>
            <h3 className={styles.modalTitle}>카테고리가 맞지 않아요</h3>
            <p className={styles.modalDesc}>
              현재 <strong>{catMismatch.current}</strong> 제품이 비교 중이에요.<br />
              <strong>{catMismatch.incoming}</strong> 제품은 추가할 수 없어요.
            </p>
            <p className={styles.modalHint}>같은 카테고리 제품끼리만 비교할 수 있어요.</p>
            <div className={styles.modalBtns}>
              <button
                className={styles.modalBtnSecondary}
                onClick={() => {
                  setList([])
                  setReports([null, null, null])
                  setLoading([false, false, false])
                  setThirdSlotOpen(false)
                  setCatMismatch(null)
                }}
              >
                비교 목록 초기화
              </button>
              <button className={styles.modalBtnPrimary} onClick={() => setCatMismatch(null)}>
                확인
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
