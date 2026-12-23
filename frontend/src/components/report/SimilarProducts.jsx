// 단일 제품 화면의 '비슷한 제품' — 같은 품목에서 크기 · 가격이 가까운 실제 판매 상품 (없으면 그리지 않는다)
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { API_BASE } from '../../config'
import styles from '../../styles/ProductSpecs.module.css'
import { CONTRACT_LABEL, isContract } from '../../utils/priceKind'

export default function SimilarProducts({ product, category, price }) {
  const navigate = useNavigate()
  const [data, setData] = useState(null)

  useEffect(() => {
    if (!product?.title || !(price > 0)) return
    let alive = true
    const params = new URLSearchParams({ title: product.title, price })
    if (category && category !== '제품') params.set('category', category)
    if (product.id) params.set('id', product.id)
    if (product.specs?.capacity) params.set('capacity', product.specs.capacity)
    if (product.specs?.kind) params.set('kind', product.specs.kind)
    fetch(`${API_BASE}/api/product/similar?${params}`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (alive) setData(d) })
      .catch(() => {})
    return () => { alive = false }
  }, [product, category, price])

  if (!data?.items?.length) return null
  const cat = data.category
  const open = p => navigate(`/report/${encodeURIComponent(p.id)}`, { state: { product: p, category: cat } })
  const compare = p => navigate('/compare', { state: { products: [{ ...product, price }, p], category: cat } })

  return (
    <section className={styles.section}>
      <h2 className={styles.sectionTitle}>비슷한 제품</h2>
      <ul className={styles.similarList}>
        {data.items.map(p => (
          <li key={p.id} className={styles.similarRow}>
            <button className={styles.similarMain} onClick={() => open(p)}>
              {p.image ? <img src={p.image} alt="" loading="lazy" className={styles.similarImg} /> : <span className={styles.similarImg} />}
              <span className={styles.similarText}>
                <span className={styles.similarName}>{p.title}</span>
                <span className={styles.similarPrice}>
                  {p.price.toLocaleString()}원
                  {p.specs?.capacity && <small>{p.specs.capacity}</small>}
                </span>
              </span>
            </button>
            <button className={styles.similarCompare} onClick={() => compare(p)} aria-label={`${p.title} 제품과 비교하기`}>비교</button>
          </li>
        ))}
      </ul>
      <p className={styles.source}>{isContract(product) && `가격은 ${CONTRACT_LABEL}이에요 · `}같은 품목에서 용량과 가격이 가까운 제품이에요 (용량을 모르면 가격만 봐요) · 비교를 누르면 두 제품을 나란히 볼 수 있어요</p>
    </section>
  )
}
