import { useState, useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import PriceNotice, { usePriceStatus } from '../components/common/PriceNotice'
import { SourceTabs, PublicNotice } from '../components/common/SourceTabs'
import { CONTRACT_LABEL, isContract } from '../utils/priceKind'
import styles from '../styles/Compare.module.css'
import { useAuth } from '../context/AuthContext'
import { API_BASE } from '../config'
import { fetchProductSpecs, kindLabel, releaseLabel, capacityNum, energyNum } from '../utils/productSpecs'
import { priceDay } from '../utils/priceDay'
import { Bell, Lock, MessageCircle, Sparkles, TriangleAlert, X } from 'lucide-react'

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
      <p className={styles.headPrice}>
        {product.price > 0 ? `${product.price.toLocaleString()}원` : '가격 미정'}
        {isContract(product) && <small className={styles.priceKind}>{CONTRACT_LABEL}</small>}
      </p>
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
const COST_MONTHS = 60   // 전기료까지 친 비용은 5년 사용으로 계산한다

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

// 비교 칸에 담을 값만 추린다
const toSlot = (product, category) => ({
  id: product.id, title: product.title, image: product.image,
  price: product.price, brand: product.brand, link: product.link,
  mallName: product.mallName, release: product.release, priceAt: product.priceAt,
  priceKind: product.priceKind, model: product.model,
  reviewCount: product.reviewCount, reviewScore: product.reviewScore,
  category,
})

export default function Compare() {
  const navigate = useNavigate()
  const { state } = useLocation()

  const { isLoggedIn, token } = useAuth()
  const priceStatus = usePriceStatus()
  const alertsPaused = priceStatus?.live === false

  const [list,            setList]            = useState(() => (state?.products ?? []).slice(0, MAX_SLOTS).map(p => toSlot(p, state.category ?? null)))   // 제품 상세의 '비교'로 오면 두 제품이 담긴 채 시작
  const [reports,         setReports]         = useState([null, null, null])
  const [loading,         setLoading]         = useState([false, false, false])
  const [thirdSlotOpen,   setThirdSlotOpen]   = useState(false)
  const [aiCompare,       setAiCompare]       = useState(null)
  const [aiCmpLoading,    setAiCmpLoading]    = useState(false)
  const [filters,         setFilters]         = useState({ product: null, brand: null, price: null, sort: null, subtype: null })
  const [catProducts,     setCatProducts]     = useState([])
  const [catLoading,      setCatLoading]      = useState(false)
  const [source,          setSource]          = useState(() => (isContract(state?.products?.[0]) ? 'public' : 'shop'))   // 판매처 제품 / 조달청 제품
  const [catMismatch,     setCatMismatch]     = useState(null)  // { current, incoming }
  const [pickQ,           setPickQ]           = useState('')    // 고르기 상자 검색어 (모델명 · 제품명)
  const [pickQDebounced,  setPickQDebounced]  = useState('')
  const [shownCount,      setShownCount]      = useState(10)
  useEffect(() => { const t = setTimeout(() => setPickQDebounced(pickQ.trim()), 400); return () => clearTimeout(t) }, [pickQ])

  // 필터 조합으로 상품 목록 fetch
  useEffect(() => {
    const { product, brand, price, sort, subtype } = filters
    setShownCount(10)
    if (!product && !brand && !price && !pickQDebounced) { setCatProducts([]); return }

    // 검색어: 직접 찾은 말이 있으면 그것 (품목을 골랐으면 그 품목 안에서) / 없으면 브랜드 + 세부타입 + 제품
    const isPublic = source === 'public'
    // 조달청 제품은 타입 구분이 없고 품목은 따로 넘기므로 검색어에는 직접 찾은 말과 브랜드만 넣는다
    const query = isPublic ? [pickQDebounced, brand].filter(Boolean).join(' ')
      : pickQDebounced || [brand, subtype, product].filter(Boolean).join(' ') || '가전제품'
    // 가격순 정렬은 Naver API에 맡기면 렌탈(1원) 제품이 100개 채워지므로 sim으로 fetch 후 클라이언트 정렬
    const apiSort = sort === '최신순' ? 'date' : 'sim'

    setCatLoading(true)
    setCatProducts([])

    const categoryParam = product ? `&category=${encodeURIComponent(product)}` : ''
    let alive = true
    fetch(isPublic
      ? `${API_BASE}/api/public-products?q=${encodeURIComponent(query)}&page=1&display=100&sort=${apiSort}${categoryParam}`
      : `${API_BASE}/api/naver/products?query=${encodeURIComponent(query)}&page=1&display=100&sort=${apiSort}${categoryParam}`)
      .then(r => r.json())
      .then(data => {
        if (!alive) return      // 그사이 조건이나 탭을 바꿨으면 버린다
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
        setCatProducts(items.slice(0, 40))
        setCatLoading(false)
      })
      .catch(() => { if (alive) setCatLoading(false) })
    return () => { alive = false }
  }, [filters, pickQDebounced, source])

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
    updated[idx] = toSlot(product, category)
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

  // 한 달 전기료 (에너지공단 자료에 같은 모델이 있을 때만)
  const [energy, setEnergy] = useState({})
  useEffect(() => {
    list.filter(Boolean).forEach(p => {
      if (energy[p.id] !== undefined) return
      const params = new URLSearchParams({ title: p.title })
      if (p.category && p.category !== '제품') params.set('category', p.category)
      fetch(`${API_BASE}/api/product/energy?${params}`)
        .then(r => (r.ok ? r.json() : null))
        .then(d => { if (d) setEnergy(prev => ({ ...prev, [p.id]: d })) })
        .catch(() => {})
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
  // 최저가와 공공기관 계약 가격은 기준이 달라서 섞여 있으면 어느 쪽이 싼지 말하지 않는다
  const contracts = list.map(isContract)
  const mixed    = contracts.some(Boolean) && !contracts.every(Boolean)
  const cheapest = mixed ? [] : bestOf(prices, 'min')
  const minPrice = Math.min(...prices.filter(Boolean))
  const names    = list.map((p, i) => sp[i]?.model || p?.brand || `제품 ${i + 1}`)
  const specLoading = list.some(p => p && specs[p.id] === 'loading')

  const storedDays = [...new Set(list.map(p => priceDay(p?.priceAt)).filter(Boolean))]
  const powers   = list.map(p => energy[p?.id]?.monthly_cost ?? null)
  // 5년 동안 드는 돈 = 가격 + 한 달 전기료 × 60 — 담은 제품 모두 가격과 전기료를 알 때만 (하나라도 모르면 비교가 안 된다)
  const totals   = !mixed && list.length >= 2 && list.every((_, i) => prices[i] && powers[i])
    ? list.map((_, i) => prices[i] + powers[i] * COST_MONTHS) : list.map(() => null)
  const costRows = [
    { label: '한 달 전기료', vals: powers, best: bestOf(powers, 'min'), bestLabel: '가장 적음', fmt: v => `약 ${v.toLocaleString()}원` },
    { label: '5년 동안 드는 돈 (가격 + 전기료)', vals: totals, best: bestOf(totals, 'min'), bestLabel: '가장 적음', fmt: v => `약 ${v.toLocaleString()}원` },
  ]
  const costBasis = list.map(p => energy[p?.id]?.basis).find(Boolean)

  const priceRows = [
    mixed
      ? { label: '가격', vals: prices.map((v, i) => (v ? `${v.toLocaleString()}원 (${contracts[i] ? CONTRACT_LABEL : `${priceDay(list[i].priceAt) ?? '지금'} 최저가`})` : null)) }
      : { label: contracts.some(Boolean) ? CONTRACT_LABEL : storedDays.length ? `최저가 (${storedDays.join(' · ')} 기준)` : '지금 최저가',
          vals: prices, best: cheapest, bestLabel: '가장 저렴', fmt: v => `${v.toLocaleString()}원` },
    { label: '가장 싼 것과 차이', vals: prices.map(v => (v && !mixed && prices.filter(Boolean).length >= 2 ? v - minPrice : null)),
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

  // 공공기관 계약 가격은 매일 바뀌는 판매 가격이 아니라서 알림 대상이 아니다
  const alertable = filled.filter(p => p.price > 0 && !isContract(p))

  // 비교 중인 제품 모두 가격 알림 — 지금 가격보다 내려가면 알려 준다
  async function alertAll() {
    if (!isLoggedIn) { navigate('/login'); return }
    setAlertBusy(true)
    let ok = 0, dup = 0, fail = ''
    for (const p of alertable) {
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
    if (ok) parts.push(`${ok}개 등록했어요 · ${alertsPaused ? '새 가격이 다시 들어오면 그때부터 알려 드려요' : '지금 가격보다 내려가면 알려 드려요'}`)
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

        {priceStatus?.public_products > 0 && <SourceTabs source={source} onChange={setSource} publicCount={priceStatus.public_products} />}
        {source === 'public' ? <PublicNotice /> : <PriceNotice />}

        {/* 제품 고르기 — 품목 탭 한 줄 · 검색 + 필터 한 줄 · 줄 목록 (유아이볼 필터 · 목록 패턴) */}
        <section className={styles.picker}>
          <div className={styles.pickTabs} role="tablist" aria-label="품목">
            {FILTER_GROUPS.find(g => g.key === 'product').options.map(opt => (
              <button
                key={opt}
                role="tab"
                aria-selected={filters.product === opt}
                className={`${styles.pickTab} ${filters.product === opt ? styles.pickTabOn : ''}`}
                onClick={() => setFilters(prev => ({ ...prev, product: opt, subtype: null, brand: null }))}
              >
                {opt}
              </button>
            ))}
          </div>

          <div className={styles.pickTools}>
            <label className={styles.pickSearch}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true"><circle cx="11" cy="11" r="7" /><line x1="16.5" y1="16.5" x2="21" y2="21" /></svg>
              <input
                value={pickQ}
                onChange={e => setPickQ(e.target.value)}
                placeholder={filters.product ? `${filters.product} 안에서 모델명 · 제품명으로 찾기` : '모델명이나 제품명으로 찾기 (예: AR06D1150HZS)'}
                aria-label="제품 찾기"
              />
              {pickQ && <button className={styles.pickClear} onClick={() => setPickQ('')} aria-label="검색어 지우기"><X size="1em" /></button>}
            </label>
            {source === 'shop' && filters.product && PRODUCT_SUBTYPES[filters.product] && (
              <select
                className={`${styles.pickSelect} ${filters.subtype ? styles.pickSelectOn : ''}`}
                value={filters.subtype ?? ''}
                onChange={e => setFilters(prev => ({ ...prev, subtype: e.target.value || null }))}
                aria-label="타입"
              >
                <option value="">타입 전체</option>
                {PRODUCT_SUBTYPES[filters.product].map(o => <option key={o} value={o}>{o}</option>)}
              </select>
            )}
            <select
              className={`${styles.pickSelect} ${filters.brand ? styles.pickSelectOn : ''}`}
              value={filters.brand ?? ''}
              onChange={e => setFilters(prev => ({ ...prev, brand: e.target.value || null }))}
              aria-label="브랜드"
            >
              <option value="">브랜드 전체</option>
              {(filters.product && PRODUCT_BRANDS[filters.product] ? PRODUCT_BRANDS[filters.product] : DEFAULT_BRANDS).map(o => <option key={o} value={o}>{o}</option>)}
            </select>
            <select
              className={`${styles.pickSelect} ${filters.price ? styles.pickSelectOn : ''}`}
              value={filters.price ?? ''}
              onChange={e => setFilters(prev => ({ ...prev, price: e.target.value || null }))}
              aria-label="가격"
            >
              <option value="">가격 전체</option>
              {FILTER_GROUPS.find(g => g.key === 'price').options.map(o => <option key={o} value={o}>{o}</option>)}
            </select>
            <select
              className={styles.pickSort}
              value={filters.sort ?? '관련순'}
              onChange={e => setFilters(prev => ({ ...prev, sort: e.target.value === '관련순' ? null : e.target.value }))}
              aria-label="정렬"
            >
              {FILTER_GROUPS.find(g => g.key === 'sort').options.map(o => <option key={o} value={o}>{o}</option>)}
            </select>
          </div>

          {(filters.product || filters.brand || filters.price || pickQDebounced) ? (
            <>
              <div className={styles.pickHead}>
                <span>
                  {[filters.product, filters.subtype, filters.brand, filters.price].filter(Boolean).join(' · ') || '검색 결과'}
                  {pickQDebounced && ` · "${pickQDebounced}"`}
                  {!catLoading && <b> {catProducts.length}개</b>}
                </span>
                <button className={styles.pickReset} onClick={() => { setFilters({ product: null, brand: null, price: null, sort: null, subtype: null }); setPickQ('') }}>
                  조건 지우기
                </button>
              </div>
              {catLoading ? (
                <div className={styles.pickList}>
                  {Array.from({ length: 6 }).map((_, i) => <div key={i} className={styles.pickSkeleton} />)}
                </div>
              ) : catProducts.length === 0 ? (
                <p className={styles.pickEmpty}>조건에 맞는 제품이 없어요. 다른 조건을 골라보세요.</p>
              ) : (
                <>
                  <ul className={styles.pickList}>
                    {catProducts.slice(0, shownCount).map(p => {
                      const idx = list.findIndex(l => l?.id === p.id)
                      const added = idx !== -1
                      const full = filled.length >= MAX_SLOTS
                      return (
                        <li key={p.id} className={`${styles.pickRow} ${added ? styles.pickRowOn : ''}`}>
                          <span className={styles.pickImg}>
                            {p.image ? <img src={p.image} alt="" loading="lazy" /> : <span>사진 없음</span>}
                          </span>
                          <span className={styles.pickInfo}>
                            <span className={styles.pickMeta}>{[p.brand, p.mallName].filter(Boolean).join(' · ')}</span>
                            <span className={styles.pickName}>{p.title}</span>
                            <span className={styles.pickPrice}>
                              {p.price > 0 ? `${p.price.toLocaleString()}원` : '가격 미정'}
                              {isContract(p) && <small className={styles.priceKind}>{CONTRACT_LABEL}</small>}
                            </span>
                          </span>
                          <button
                            className={added ? styles.pickBtnOn : styles.pickBtn}
                            disabled={!added && full}
                            title={!added && full ? '최대 3개까지 담을 수 있어요' : ''}
                            onClick={() => {
                              if (added) { remove(idx); setAlertMsg(''); return }
                              add(p, list.length, filters.product ?? compareCategory)
                            }}
                          >
                            {added ? '담음 ✓' : '+ 담기'}
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                  {catProducts.length > shownCount && (
                    <div className={styles.pickMoreWrap}>
                      <button className={styles.pickMore} onClick={() => setShownCount(n => n + 10)}>더 보기</button>
                    </div>
                  )}
                </>
              )}
            </>
          ) : (
            <p className={styles.pickEmpty}>위에서 품목을 고르거나 모델명으로 찾아서 비교할 제품을 담아보세요.</p>
          )}
        </section>

        {/* 비교 머리 — 제품 카드 (스크롤해도 위에 붙어 있음) */}
        {filled.length > 0 && (
          <div id="compare-result" className={styles.headGrid} style={{ gridTemplateColumns: `repeat(${Math.max(filled.length, 2)}, minmax(0, 1fr))` }}>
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
            {filled.length === 1 && <div className={styles.headHint}>하나 더 담으면 나란히 비교표가 나와요</div>}
          </div>
        )}

        {filled.length >= 2 && (
          <>
            <div className={styles.tblToolbar}>
              <p className={styles.tblHint}>
                {specLoading ? '제품 세부 정보를 불러오는 중이에요…' : `더 나은 값에 표시가 붙어요 · 사양은 ${contracts.every(Boolean) ? '조달청 등록' : contracts.some(Boolean) ? '에누리 상품 · 조달청 등록' : '에누리 상품'} 정보 기준`}
              </p>
              <label className={styles.diffToggle}>
                <input type="checkbox" checked={diffOnly} onChange={e => setDiffOnly(e.target.checked)} />
                다른 점만 보기
              </label>
            </div>

            <CmpTable title="가격" rows={priceRows} names={names} diffOnly={diffOnly} />
            {mixed && <p className={styles.tblHint}>최저가와 공공기관 계약 가격은 기준이 달라서 어느 쪽이 싼지 표시하지 않아요</p>}
            <CmpTable title="전기료까지 치면" rows={costRows} names={names} diffOnly={diffOnly} />
            {powers.some(Boolean) && (
              <p className={styles.tblHint}>{['에너지공단 자료 기준', costBasis, '기본요금과 세금 제외 · 전기요금이 그대로라고 보고 계산했어요'].filter(Boolean).join(' · ')}</p>
            )}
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
                <p className={styles.aiBoxText}>후기와 뉴스를 읽고 정리하는 중이에요… (10초쯤 걸려요)</p>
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
                {alertable.length > 0 && (
                  <button className={styles.aiAlertBtn} onClick={alertAll} disabled={alertBusy}>
                    <Bell size="1em" /> {alertBusy ? '등록 중…' : `${alertable.length === 1 ? '판매처' : alertable.length === 2 ? '두' : '세'} 제품 가격 알림 받기`}
                  </button>
                )}
              </div>
              {alertMsg && <p className={styles.aiBoxNote}>{alertMsg}{' '}<button className={styles.linkBtn} onClick={() => navigate('/alerts')}>가격 알림 관리</button></p>}
            </section>
          </>
        )}

      </div>

      {/* 비교함 — 담은 제품 (아래에 붙어 있음) */}
      {filled.length > 0 && (
        <div className={styles.tray}>
          <span className={styles.trayCount}>비교함 {filled.length}/{MAX_SLOTS}</span>
          <div className={styles.trayItems}>
            {list.map((p, i) => p && (
              <span key={p.id} className={styles.trayItem}>
                {p.image && <img src={p.image} alt="" />}
                <span>{p.title.split(' ').slice(-1)[0]}</span>
                <button onClick={() => { remove(i); setAlertMsg('') }} aria-label={`${p.title} 빼기`}><X size="1em" /></button>
              </span>
            ))}
          </div>
          <button
            className={styles.trayGo}
            disabled={filled.length < 2}
            onClick={() => document.getElementById('compare-result')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
          >
            {filled.length < 2 ? '하나 더 담아주세요' : '나란히 비교하기'}
          </button>
        </div>
      )}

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
