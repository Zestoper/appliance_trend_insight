import { useState, useEffect, useRef } from 'react'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import PriceNotice from '../components/common/PriceNotice'
import { SourceTabs, PublicNotice } from '../components/common/SourceTabs'
import FilterBar from '../components/common/FilterBar'
import TrendBlock from '../components/common/TrendBlock'
import styles from '../styles/ProductList.module.css'
import { API_BASE } from '../config'
import { normalizeBrand } from '../utils/brands'
import { kindLabel, capacityNum, baseColors, swatchColor } from '../utils/productSpecs'
import { CONTRACT_LABEL, isContract } from '../utils/priceKind'
import { ArrowLeft, ArrowRight, House, Package } from 'lucide-react'

const PAGE_SIZE = 15
// 제조사 · 가격 필터를 켜면 서버 한 페이지(15개) 안에서만 거르면 페이지마다 개수가 들쭉날쭉해진다
// → 필터 중에는 한 번에 넉넉히 받아(최대 100개) 거른 뒤 화면에서 15개씩 나눈다
const FILTER_FETCH = 100

// 용량으로 거르기 — 에누리 사양의 용량(870L · 21kg) 기준 · 용량을 모르는 제품은 거를 때 빠진다
const CAPACITY_FILTERS = {
  '냉장고':     [['300L 미만', 0, 300], ['300~500L', 300, 500], ['500~800L', 500, 800], ['800L 이상', 800, Infinity]],
  '김치냉장고': [['200L 미만', 0, 200], ['200~400L', 200, 400], ['400L 이상', 400, Infinity]],
  '세탁기':     [['12kg 미만', 0, 12], ['12~20kg', 12, 20], ['20~24kg', 20, 24], ['24kg 이상', 24, Infinity]],
  '건조기':     [['10kg 미만', 0, 10], ['10~18kg', 10, 18], ['18kg 이상', 18, Infinity]],
}

// 목록 상위 100개에 잘 안 섞여 들어와도 항상 보여 줄 종류 (냉장고를 검색하면 김치냉장고가 거의 안 나온다)
const FIXED_KINDS = {
  '냉장고': ['김치냉장고'],
  '세탁기': ['일반세탁기', '드럼세탁기'],
}

// 목록 주소 — 판매처 제품 / 조달청 등록 제품 (응답 모양이 같다)
function listUrl(source, category, { searchTerm, brandWord, kind, page, display, sort }) {
  const join = (...words) => encodeURIComponent(words.filter(Boolean).join(' '))
  const common = `page=${page}&display=${display}&sort=${sort}&category=${encodeURIComponent(category)}`
  if (source === 'public') return `${API_BASE}/api/public-products?q=${join(searchTerm, brandWord, kind)}&${common}`
  // 세부 분류를 고르면 검색어에도 넣어서 그 분류 제품을 넉넉히 받아 온다 (예: "세탁기 드럼세탁기")
  const query = kind && kind.includes(category) ? join(kind, searchTerm, brandWord) : join(category, searchTerm, brandWord, kind)
  return `${API_BASE}/api/naver/products?query=${query}&${common}`
}

// 세부 분류: 에누리 사양의 분류 (일반세탁기 · 드럼세탁기 · 양문형냉장고 …), 없으면 카테고리 마지막 칸
const productKind = p => p.specs?.kind || (p.categories?.length > 1 ? p.categories[p.categories.length - 1] : null)



const VALID_APPLIANCE_TERMS = [
  '에어컨', '냉장고', '세탁기', '건조기', '공기청정기', '로봇청소기', '식기세척기',
  'TV', '텔레비전', '에어프라이어', '전기밥솥', '밥솥', '전자레인지', '커피머신',
  '믹서기', '전기포트', '사운드바', '스피커', '프로젝터', '가습기', '제습기',
  '선풍기', '히터', '전기히터', '헤어드라이어', '청소기', '냉난방기', '세탁건조기',
  '인덕션', '전기레인지', '오븐', '스타일러', '의류관리기', '정수기', '제빙기',
]

export default function ProductList() {
  const { category } = useParams()
  const navigate = useNavigate()

  // 어느 탭인지 주소에 남겨서 제품을 보고 돌아와도 그대로 보인다
  const [params, setParams] = useSearchParams()
  const source = params.get('src') === 'public' ? 'public' : 'shop'
  const setSource = next => setParams(next === 'public' ? { src: 'public' } : {}, { replace: true })
  const [publicInfo, setPublicInfo] = useState({ category: '', total: 0 })   // 이 품목의 조달청 등록 제품 수
  const publicTotal = publicInfo.category === category ? publicInfo.total : 0
  const switchedRef = useRef('')

  const [products, setProducts] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [moreAvailable, setMoreAvailable] = useState(false)   // 에누리에서 아직 안 받은 페이지가 있어 개수가 어림값일 때
  const [searchTerm, setSearchTerm] = useState('')
  const [filterState, setFilterState] = useState({ selectedBrands: [], priceRange: null })
  const [sort, setSort] = useState({ label: '관련도순', api: 'sim', client: null })
  const pageRef = useRef(null)
  // 제조사 목록용: 관련도 상위 100개 (제조사 칸을 처음 열 때 한 번 받는다 · 서버가 30분 저장해 둔다)
  const [brandPool, setBrandPool] = useState({ key: '', items: null, loading: false })
  const poolKey = [source, category, searchTerm].join('|')
  function loadBrandPool() {
    if (brandPool.key === poolKey && (brandPool.items || brandPool.loading)) return
    setBrandPool({ key: poolKey, items: null, loading: true })
    fetch(listUrl(source, category, { searchTerm, page: 1, display: FILTER_FETCH, sort: 'sim' }))
      .then(r => (r.ok ? r.json() : { items: [] }))
      .then(d => setBrandPool(p => (p.key === poolKey ? { key: poolKey, items: d.items ?? [], loading: false } : p)))
      .catch(() => setBrandPool(p => (p.key === poolKey ? { key: poolKey, items: [], loading: false } : p)))
  }

  const { selectedBrands, priceRange } = filterState
  const priceOn = !!priceRange && !(priceRange.min === 0 && priceRange.max === Infinity)
  const [kind, setKind] = useState(null)          // 세부 분류 (예: 드럼세탁기)
  const [capIdx, setCapIdx] = useState(null)      // 용량 구간 번호
  const [color, setColor] = useState(null)        // 기본 색 (화이트 · 베이지 …)
  // 김치냉장고를 고르면 용량 구간도 김치냉장고 기준으로
  const capRanges = CAPACITY_FILTERS[kind === '김치냉장고' ? '김치냉장고' : category] ?? null
  const capRange = capRanges && capIdx !== null ? capRanges[capIdx] : null
  useEffect(() => { setKind(null); setCapIdx(null); setColor(null) }, [category, source])

  useEffect(() => {
    let alive = true
    fetch(`${API_BASE}/api/public-products?category=${encodeURIComponent(category)}&display=1`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => {
        if (!alive || !d) return
        setPublicInfo({ category, total: d.total ?? 0 })
        if (!d.total && source === 'public') setSource('shop')      // 조달청 제품이 없는 품목이면 탭 없이 판매처 목록만
      })
      .catch(() => {})
    return () => { alive = false }
  }, [category])
  const filtering = selectedBrands.length > 0 || priceOn || !!kind || !!capRange || !!color
  // 제조사를 하나만 고르면 검색어에도 넣어서 그 제조사 상품을 넉넉히 받아 온다 (예: "냉장고 삼성")
  const brandWord = selectedBrands.length === 1 ? selectedBrands[0] : ''
  const fetchPage = filtering ? 1 : page

  useEffect(() => {
    setPage(1)
  }, [category, source, searchTerm, sort.label, filtering, brandWord, kind, capIdx, color])

  // 세부 분류 칩: 관련도 상위 100개에 실제로 있는 분류만 (많은 순)
  useEffect(() => { loadBrandPool() }, [poolKey])
  const kindCounts = {}
  for (const p of (brandPool.key === poolKey ? brandPool.items : null) ?? []) {
    const k = productKind(p)
    if (k) kindCounts[k] = (kindCounts[k] || 0) + 1
  }
  // 색상 칩: 상위 100개(종류를 골랐으면 그 종류)에 실제로 있는 기본 색만 (많은 순)
  const colorCounts = {}
  for (const p of (brandPool.key === poolKey ? brandPool.items : null) ?? []) {
    if (kind && productKind(p) !== kind) continue
    for (const c of new Set((p.specs?.colors ?? []).flatMap(baseColors))) colorCounts[c] = (colorCounts[c] || 0) + 1
  }
  const colorChips = Object.entries(colorCounts).filter(([, n]) => n >= 2).sort((a, b) => b[1] - a[1]).map(([c]) => c)
  // 조달청 제품은 실제로 있는 종류만 (세탁기는 드럼 · 통돌이 구분이 등록 정보에 없다)
  const fixedKinds = (FIXED_KINDS[category] ?? []).filter(k => source === 'shop' || kindCounts[k])
  const kinds = [
    ...fixedKinds,
    ...Object.entries(kindCounts).filter(([k, n]) => n >= 2 && !fixedKinds.includes(k)).sort((a, b) => b[1] - a[1]).map(([k]) => k),
  ]

  const minKinds = source === 'public' ? 1 : 2

  // sort.client는 클라이언트 정렬이라 API 재요청 필요없음
  useEffect(() => {
    setLoading(true)
    setError(null)
    const controller = new AbortController()
    fetch(
      listUrl(source, category, { searchTerm, brandWord, kind, page: fetchPage, display: filtering ? FILTER_FETCH : PAGE_SIZE, sort: sort.api }),
      { signal: controller.signal }
    )
      .then(async r => {
        const data = await r.json().catch(() => ({}))
        // 503 등은 빈 목록이 아니라 서버가 준 안내 문구를 보여 준다 (예: 다나와 점검 · 접속 차단)
        if (!r.ok) throw new Error(data.detail || '상품을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
        return data
      })
      .then(data => {
        setProducts(data.items ?? [])
        setTotal(data.total ?? 0)
        setMoreAvailable(!!data.more_available)
        setLoading(false)
      })
      .catch(e => {
        if (e.name === 'AbortError') return
        setProducts([])
        setTotal(0)
        setError(e.message || '서버에 연결할 수 없어요.')
        setLoading(false)
      })
    return () => controller.abort()
  }, [category, source, fetchPage, searchTerm, sort.label, filtering, brandWord, kind])

  // 판매처 쪽에 보여 줄 게 없는 품목이면 조달청 제품 탭을 먼저 연다 (품목마다 한 번만 · 직접 돌아오면 그대로 둔다)
  useEffect(() => {
    if (source !== 'shop' || loading || filtering || searchTerm || !publicTotal) return
    if ((error || total === 0) && switchedRef.current !== category) {
      switchedRef.current = category
      setSource('public')
    }
  }, [source, loading, error, total, publicTotal, category])

  const matched = products
    .filter(p => selectedBrands.length === 0 || selectedBrands.includes(normalizeBrand(p.brand)))
    .filter(p => !priceOn || (p.price >= priceRange.min && p.price <= priceRange.max))
    .filter(p => !kind || productKind(p) === kind)
    .filter(p => !color || (p.specs?.colors ?? []).some(c => c.includes(color)))
    .filter(p => {
      if (!capRange) return true
      const n = capacityNum(p.specs?.capacity)
      return n !== null && n >= capRange[1] && n < capRange[2]
    })
    .sort((a, b) => {
      if (sort.client === 'review') return b.reviewCount - a.reviewCount
      if (sort.client === 'score')  return b.reviewScore - a.reviewScore
      return 0
    })
  // 필터 중: 거른 목록을 화면에서 15개씩 / 아닐 때: 서버가 준 한 페이지 그대로
  const filteredProducts = filtering ? matched.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE) : matched
  const shownTotal = filtering ? matched.length : total

  // 전체 페이지 수 계산 (네이버 API start 파라미터 최대 1000 → 최대 66페이지)
  const totalPages = Math.min(Math.ceil(shownTotal / PAGE_SIZE), 66)

  // 페이지 번호를 5개씩 묶어서 표시 (1~5, 6~10, 11~15 ...)
  const pageGroup = Math.floor((page - 1) / 5)
  const pageStart = pageGroup * 5 + 1
  const pageEnd = Math.min(pageStart + 4, totalPages)

  function handlePage(p) {
    setPage(p)
    // body에 overflow:hidden이 걸려있어서 window.scrollTo가 안 됨
    // → .page div(pageRef)를 직접 스크롤 위로 올림
    pageRef.current?.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const isValidCategory = VALID_APPLIANCE_TERMS.some(t => category.includes(t) || t.includes(category))

  if (!isValidCategory) {
    return (
      <div className={styles.page}>
        <Navbar />
        <div className={styles.container}>
          <div className={styles.invalidCategory}>
            <span style={{ fontSize: 40 }}><House size="1em" /></span>
            <p className={styles.invalidTitle}>가전제품 카테고리만 조회할 수 있습니다</p>
            <p className={styles.invalidDesc}>에어컨, 냉장고, 세탁기 등 가전제품 키워드로 검색해주세요</p>
            <button className={styles.invalidBtn} onClick={() => navigate('/')}>홈으로 돌아가기</button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className={styles.page} ref={pageRef} data-scroll-container>
      <Navbar />
      <div className={styles.container}>

          <div className={styles.breadcrumb}>
          <span onClick={() => navigate('/')} className={styles.breadcrumbLink}>홈</span>
          <span className={styles.breadcrumbSep}>›</span>
          <span>{category}</span>
        </div>

        <div className={styles.header}>
          <h1 className={styles.title}>{category}</h1>
          <p className={styles.sub}>
            {loading ? '검색 중...' : filtering ? `조건에 맞는 제품 ${shownTotal.toLocaleString()}개${products.length >= FILTER_FETCH ? ' (관련도 상위 ' + FILTER_FETCH + '개 중)' : ''}` : total > 0 ? `${moreAvailable ? '약 ' : ''}${total.toLocaleString()}개 제품` : '0개 제품'}
          </p>
        </div>

        {publicTotal > 0 && <SourceTabs source={source} onChange={setSource} publicCount={publicTotal} />}

        {(kinds.length >= minKinds || capRanges || colorChips.length >= 2) && (
          <div className={styles.specFilters}>
            {kinds.length >= minKinds && (
              <div className={styles.specRow}>
                <span className={styles.specLabel}>종류</span>
                <div className={styles.specChips}>
                  <button className={`${styles.specChip} ${!kind ? styles.specChipOn : ''}`} onClick={() => { setKind(null); setCapIdx(null) }}>전체</button>
                  {kinds.map(k => (
                    <button key={k} className={`${styles.specChip} ${kind === k ? styles.specChipOn : ''}`}
                      onClick={() => { setKind(kind === k ? null : k); setCapIdx(null) }}>{kindLabel(k)}</button>
                  ))}
                </div>
              </div>
            )}
            {colorChips.length >= 2 && (
              <div className={styles.specRow}>
                <span className={styles.specLabel}>색상</span>
                <div className={styles.specChips}>
                  <button className={`${styles.specChip} ${!color ? styles.specChipOn : ''}`} onClick={() => setColor(null)}>전체</button>
                  {colorChips.map(c => (
                    <button key={c} className={`${styles.specChip} ${color === c ? styles.specChipOn : ''}`}
                      onClick={() => setColor(color === c ? null : c)}>
                      <span className={styles.specSwatch} style={{ background: swatchColor(c) }} aria-hidden="true" />{c}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {capRanges && (
              <div className={styles.specRow}>
                <span className={styles.specLabel}>용량</span>
                <div className={styles.specChips}>
                  <button className={`${styles.specChip} ${capIdx === null ? styles.specChipOn : ''}`} onClick={() => setCapIdx(null)}>전체</button>
                  {capRanges.map(([label], i) => (
                    <button key={label} className={`${styles.specChip} ${capIdx === i ? styles.specChipOn : ''}`}
                      onClick={() => setCapIdx(capIdx === i ? null : i)}>{label}</button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        <TrendBlock category={category} />

        <FilterBar
          key={source}
          hideReviewSort={source === 'public'}
          products={products}
          brandProducts={brandPool.key === poolKey ? brandPool.items : null}
          brandLoading={brandPool.key === poolKey && brandPool.loading}
          onBrandOpen={loadBrandPool}
          category={category}
          onSearchChange={setSearchTerm}
          onFilterChange={setFilterState}
          onSortChange={setSort}
        />

        {source === 'public' ? <PublicNotice /> : <PriceNotice />}

        {loading ? (
          <div className={styles.grid}>
            {Array.from({ length: PAGE_SIZE }).map((_, i) => (
              <div key={i} className={styles.cardSkeleton} />
            ))}
          </div>
        ) : error ? (
          <div className={styles.empty}>{error}</div>
        ) : filteredProducts.length === 0 ? (
          <div className={styles.empty}>검색 결과가 없습니다.</div>
        ) : (
          <div className={styles.grid}>
            {filteredProducts.map(product => (
              <div
                key={product.id || product.title}
                className={styles.card}
                onClick={() => navigate(`/report/${product.id}`, { state: { product, category } })}
              >
                <div className={styles.imgWrap}>
                  {product.image
                    ? <img src={product.image} alt={product.title} loading="lazy" className={styles.productImg}
                        onError={e => { e.currentTarget.style.visibility = 'hidden' }} />
                    : <div className={styles.imgFallback}><Package size="1em" /></div>
                  }
                </div>

                <div className={styles.cardBody}>
                  {product.brand && (
                    <p className={styles.brand} style={{ textTransform: 'none' }}>
                      {[product.brand, kindLabel(productKind(product)), product.specs?.capacity].filter(Boolean).join(' · ')}
                    </p>
                  )}
                  <p className={styles.name}>{product.title}</p>
                  {product.mallName && <p className={styles.mallName}>{product.mallName}</p>}
                </div>

                <div className={styles.cardFooter}>
                  <span className={styles.price}>
                    {product.price > 0 ? `${product.price.toLocaleString()}원` : '가격 미정'}
                    {isContract(product) && <small className={styles.priceKind}>{CONTRACT_LABEL}</small>}
                  </span>
                  <span className={styles.analyzeBtn}>분석 보기 <ArrowRight size="1em" /></span>
                </div>
              </div>
            ))}
          </div>
        )}

        {totalPages > 1 && !loading && (
          <div className={styles.pagination}>
            <button
              className={styles.pageBtn}
              onClick={() => handlePage(page - 1)}
              disabled={page === 1}
            >
             <ArrowLeft size="1em" />
            </button>

            {pageStart > 1 && (
              <button className={styles.pageBtn} onClick={() => handlePage(pageStart - 1)}>···</button>
            )}

            {Array.from({ length: pageEnd - pageStart + 1 }, (_, i) => pageStart + i).map(p => (
              <button
                key={p}
                className={`${styles.pageBtn} ${p === page ? styles.pageBtnActive : ''}`}
                onClick={() => handlePage(p)}
              >
                {p}
              </button>
            ))}

            {pageEnd < totalPages && (
              <button className={styles.pageBtn} onClick={() => handlePage(pageEnd + 1)}>···</button>
            )}

            <button
              className={styles.pageBtn}
              onClick={() => handlePage(page + 1)}
              disabled={page === totalPages}
            >
              <ArrowRight size="1em" />
            </button>
          </div>
        )}

      </div>
    </div>
  )
}
