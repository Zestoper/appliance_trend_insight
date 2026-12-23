// 품목 가격 추이 — 통계청(국가데이터처) 소비자물가지수의 가전 품목 값 (/api/product/price-index)
// 특정 모델의 가격이 아니라 품목 평균 변화라서 카드에 그렇게 적는다. 자료가 없는 품목이면 그리지 않는다.
import { useEffect, useState } from 'react'
import { API_BASE } from '../../config'
import styles from '../../styles/PriceIndex.module.css'

export function usePriceIndex(product, category) {
  const [index, setIndex] = useState(null)
  const title = product?.title
  useEffect(() => {
    if (!title) return
    let alive = true
    const params = new URLSearchParams({ title })
    if (category && category !== '제품') params.set('category', category)
    fetch(`${API_BASE}/api/product/price-index?${params}`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (alive) setIndex(d?.index ?? null) })
      .catch(() => {})
    return () => { alive = false }
  }, [title, category])
  return index
}

const monthLabel = ym => `${ym.slice(0, 4)}년 ${Number(ym.slice(4))}월`
const signed = v => `${v > 0 ? '+' : ''}${v}%`

function IndexLine({ series }) {
  if (!series || series.length < 6) return null
  const W = 640, H = 120, P = 8
  const vals = series.map(p => p.v)
  const lo = Math.min(...vals), hi = Math.max(...vals)
  const span = Math.max(hi - lo, 2)          // 거의 안 변한 품목이 크게 출렁이는 것처럼 보이지 않게
  const mid = (hi + lo) / 2
  const x = i => P + (i / (series.length - 1)) * (W - P * 2)
  const y = v => H / 2 - ((v - mid) / span) * (H - P * 4)
  const line = series.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p.v).toFixed(1)}`).join(' ')
  const last = series.length - 1
  return (
    <figure className={styles.figure}>
      <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} preserveAspectRatio="none" role="img"
        aria-label={`${monthLabel(series[0].ym)}부터 ${monthLabel(series[last].ym)}까지 물가지수. 가장 낮을 때 ${lo} 가장 높을 때 ${hi} 지금 ${vals[last]}`}>
        <path d={`${line} L${x(last)} ${H} L${x(0)} ${H} Z`} className={styles.area} />
        <path d={line} className={styles.line} vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className={styles.axis}>
        <span>{monthLabel(series[0].ym)}</span>
        <span>{monthLabel(series[last].ym)}</span>
      </figcaption>
    </figure>
  )
}

export default function PriceIndexCard({ index }) {
  if (!index) return null
  return (
    <section className={styles.card}>
      <h2 className={styles.title}>지금 {index.item} 살 때일까요?</h2>
      <p className={styles.headline}>{index.headline}</p>
      <p className={styles.verdict}>{index.verdict}</p>
      <IndexLine series={index.series} />
      <dl className={styles.nums}>
        <div><dt>1년 전 대비</dt><dd>{signed(index.yoy_pct)}</dd></div>
        {index.recent_3m_pct !== null && <div><dt>3개월 전 대비</dt><dd>{signed(index.recent_3m_pct)}</dd></div>}
      </dl>
      <p className={styles.note}>{index.note}<br />{index.source}</p>
    </section>
  )
}
