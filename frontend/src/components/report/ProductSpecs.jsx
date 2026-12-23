// 단일 제품 화면의 분류 · 세부 정보 · 색상/용량 · 핵심 포인트 (2026-12)
// 값은 /api/product/specs(에누리 상품 정보)에서 온 것만 쓴다 — 없는 칸은 그리지 않는다.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { API_BASE } from '../../config'
import styles from '../../styles/ProductSpecs.module.css'
import { useStoredDay } from '../../utils/priceStatus'
import { kindLabel, releaseLabel, swatchColor } from '../../utils/productSpecs'

// 이름 아래: 분류 태그 + 용량 · 등록 연도 · 에너지 효율 칸
export function HeroSpecs({ spec, release }) {
  const s = spec?.specs
  const rel = releaseLabel(spec?.release || release)
  const tags = [kindLabel(s?.kind), ...(s?.types || []).slice(0, 2)].filter(Boolean)
  const tiles = [
    ['용량', s?.capacity],
    ['등록 연도', rel],
    ['에너지 효율', s?.energy?.replace(/^[^:]*:/, '')],
  ].filter(([, v]) => v)
  if (!tags.length && !tiles.length) return null
  return (
    <div className={styles.heroSpecs}>
      {tags.length > 0 && (
        <div className={styles.tags}>
          {tags.map((t, i) => <span key={t} className={i === 0 ? styles.tagMain : styles.tag}>{t}</span>)}
        </div>
      )}
      {tiles.length > 0 && (
        <div className={styles.tiles} style={{ '--n': tiles.length }}>
          {tiles.map(([k, v]) => (
            <div key={k} className={styles.tile}>
              <span className={styles.tileLabel}>{k}</span>
              <span className={styles.tileValue}>{v}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// 가격 아래: 한 달 전기료 (에너지공단 자료에 같은 모델이 있을 때만)
export function MonthlyCost({ product, category }) {
  const [data, setData] = useState(null)
  useEffect(() => {
    if (!product?.title) return
    let alive = true
    const params = new URLSearchParams({ title: product.title })
    if (category && category !== '제품') params.set('category', category)
    fetch(`${API_BASE}/api/product/energy?${params}`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (alive) setData(d) })
      .catch(() => {})
    return () => { alive = false }
  }, [product, category])
  if (!data?.monthly_cost) return null
  return (
    <p className={styles.monthly}>
      한 달 전기료 약 <b>{data.monthly_cost.toLocaleString()}원</b>
      <span>{[data.basis, '에너지공단 자료 기준 · 기본요금과 세금 제외'].filter(Boolean).join(' · ')}</span>
    </p>
  )
}

function Swatch({ name }) {
  const c = swatchColor(name)
  return <span className={styles.swatch} style={c ? { background: c } : undefined} aria-hidden="true" />
}

// 색상: 같은 용량의 다른 색 모델 / 같은 시리즈 다른 모델: 용량 · 구성이 다른 모델 — 누르면 그 제품 화면으로
export function VariantPicker({ spec, product, category }) {
  const navigate = useNavigate()
  const day = useStoredDay()
  const colors = spec?.specs?.colors || []
  const finish = spec?.specs?.finish
  const cap = spec?.specs?.capacity
  const own = colors[0] || null
  const variants = spec?.variants || []
  const go = v => navigate(`/report/${encodeURIComponent(v.id)}`, { state: { product: v, category } })

  // 국내 가전은 색마다 모델명이 따로다 — 서버가 색 말고 모든 사양이 같은 모델에 sameButColor를 붙여 준다
  const modelOf = t => (t || '').split(' ').slice(-1)[0]
  const myModel = modelOf(product.title)
  const colorOpts = []
  for (const v of [...variants].sort((a, b) => a.price - b.price)) {
    const c = v.colors?.[0]
    if (!c || c === own || !v.sameButColor || colorOpts.some(o => o.colors[0] === c)) continue
    colorOpts.push(v)
  }
  const others = variants.filter(v => !colorOpts.includes(v))
  if (!own && !finish && !colorOpts.length && !others.length) return null
  const model = v => modelOf(v.title)

  return (
    <div className={styles.variants}>
      {(own || colorOpts.length > 0 || finish) && (
        <>
          <p className={styles.variantsLabel}>
            {own ? <>색상 <b>· {colors.join(' · ')}</b></> : <>재질 <b>· {finish}</b></>}
            {own && finish && <span> · 재질 {finish}</span>}
          </p>
          {colorOpts.length > 0 && (
            <p className={styles.variantsHint}>색마다 모델명이 달라요 · 색 말고 사양이 모두 같은 모델만 모았어요</p>
          )}
          {colorOpts.length > 0 && (
            <div className={styles.variantList}>
              <span className={`${styles.variant} ${styles.variantOn}`}>
                <Swatch name={own} />
                <span className={styles.variantText}>
                  <span className={styles.variantName}>{own}</span>
                  <span className={styles.variantPrice}>{myModel} · {product.price > 0 ? `${product.price.toLocaleString()}원` : ''}</span>
                </span>
              </span>
              {colorOpts.map(v => (
                <button key={v.id} className={styles.variant} onClick={() => go(v)} title={v.title}>
                  <Swatch name={v.colors[0]} />
                  <span className={styles.variantText}>
                    <span className={styles.variantName}>{v.colors[0]}</span>
                    <span className={styles.variantPrice}>{model(v)} · {v.price.toLocaleString()}원</span>
                  </span>
                </button>
              ))}
            </div>
          )}
        </>
      )}
      {others.length > 0 && (
        <details className={styles.others}>
          <summary className={styles.othersSummary}>같은 시리즈 다른 모델 {others.length}개 (사양이 조금씩 달라요)</summary>
          <div className={styles.othersList}>
            {others.map(v => (
              <button key={v.id} className={styles.otherRow} onClick={() => go(v)}>
                <span className={styles.otherModel}>{model(v)}</span>
                <span className={styles.otherMeta}>{[v.capacity, v.colors?.[0] || v.finish, v.energy].filter(Boolean).join(' · ')}</span>
                <span className={styles.otherPrice}>{v.price.toLocaleString()}원</span>
              </button>
            ))}
          </div>
        </details>
      )}
      {day && colorOpts.length + others.length > 0 && <p className={styles.variantsHint}>가격은 {day} 기준이에요</p>}
    </div>
  )
}

// 핵심 포인트 (한 줄 설명 + 구매 후기 키워드) · 세부 정보 표
export function SpecSections({ spec, release }) {
  const s = spec?.specs
  const good = (spec?.highlights || []).filter(h => h.sentiment !== 'negative')
  const bad = (spec?.highlights || []).filter(h => h.sentiment === 'negative')
  const rows = [
    ['분류', [kindLabel(s?.kind), ...(s?.types || [])].filter(Boolean).join(' · ')],
    ['용량', s?.capacity],
    ['에너지 효율', s?.energy],
    ['등록 연도', releaseLabel(spec?.release || release)],
    ['색상', (s?.colors || []).join(' · ')],
    ['재질', s?.finish],
    ['크기 (가로×높이×깊이)', s?.size?.replace(/x/g, '×')],
  ]
  const shownKeys = new Set(['색상', '재질', '총용량', '용량', '에너지', '에너지효율', '소비효율'])
  for (const g of s?.groups || []) {
    for (const [k, v] of g.rows || []) {
      if (!shownKeys.has(k) && !(k.includes('크기') && v === s?.size)) rows.push([k, v.replace(/x/g, '×')])
    }
    const feats = (g.features || []).filter(f => !(s?.colors || []).includes(f))
    if (feats.length) rows.push([g.name, feats.join(' · ')])
  }
  const table = rows.filter(([, v]) => v)
  if (!spec?.description && !good.length && !table.length) return null

  return (
    <>
      {(spec?.description || good.length > 0) && (
        <section className={styles.section}>
          <h2 className={styles.sectionTitle}>핵심 포인트</h2>
          {spec?.description && <p className={styles.desc}>{spec.description}</p>}
          {good.length > 0 && (
            <div className={styles.points}>
              {good.slice(0, 3).map((h, i) => (
                <div key={h.label} className={styles.point}>
                  <span className={styles.pointNum}>{i + 1}</span>
                  <span className={styles.pointText}>{h.label}</span>
                </div>
              ))}
            </div>
          )}
          {bad.length > 0 && <p className={styles.bad}>아쉬운 점 · {bad.map(h => h.label).join(' · ')}</p>}
          {good.length > 0 && <p className={styles.source}>구매 후기에서 많이 나온 말 · 에누리 후기 요약 기준</p>}
        </section>
      )}
      {table.length > 0 && (
        <section className={styles.section}>
          <h2 className={styles.sectionTitle}>세부 정보</h2>
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <tbody>
                {table.map(([k, v], i) => (
                  <tr key={`${k}-${i}`}>
                    <th scope="row">{k}</th>
                    <td>{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className={styles.source}>에누리 상품 정보 기준 · 등록 연도는 에누리에 상품이 처음 올라온 때예요</p>
        </section>
      )}
    </>
  )
}
