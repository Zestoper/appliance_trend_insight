import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import styles from '../../styles/TrendBlock.module.css'
import { API_BASE } from '../../config'
import { useStoredDay } from '../../utils/priceStatus'
import { Package } from 'lucide-react'
import { IconStarFilled } from '@tabler/icons-react'

// known: 같은 화면의 목록 상품 — 순위보다 나중에 받은 가격이라 같은 제품이면 목록 가격으로 맞춘다
// shownDay: 화면 위에 이미 적힌 가격 기준일 — 같은 날짜면 여기서는 다시 적지 않는다
export default function TrendBlock({ category, known, shownDay }) {
  const navigate = useNavigate()
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const day = useStoredDay()

  useEffect(() => {
    if (!category) return
    setLoading(true)
    setItems([])
    const controller = new AbortController()
    // Groq 호출 포함이라 느릴 수 있음 — 12초 내 응답 없으면 조용히 숨김
    const timer = setTimeout(() => controller.abort(), 12000)
    fetch(`${API_BASE}/api/trend?category=${encodeURIComponent(category)}`, { signal: controller.signal })
      .then(r => r.json())
      .then(data => { setItems(data.items?.slice(0, 5) ?? []); setLoading(false) })
      .catch(() => setLoading(false))
      .finally(() => clearTimeout(timer))
  }, [category])

  if (!loading && items.length === 0) return null

  const shown = items.map(item => {
    const same = known?.find(p => p.id === item.id && p.price > 0)
    return same ? { ...item, price: same.price, priceAt: same.priceAt } : item
  })

  return (
    <div className={styles.wrap}>
      <div className={styles.label}>
        <span className={styles.labelText}>{category} 인기 TOP 5{day && day !== shownDay && <small>{day} 가격</small>}</span>
      </div>

      <div className={styles.track}>
        {loading
          ? Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className={styles.skelCard} />
            ))
          : shown.map((item, i) => {
              return (
                <div
                  key={item.id ?? i}
                  className={styles.card}
                  onClick={() =>
                    navigate(`/report/${item.id}`, { state: { product: item, category } })
                  }
                >
                  <span className={styles.rank}>{i + 1}</span>

                  <div className={styles.thumb}>
                    {item.image
                      ? <img src={item.image} alt={item.title} />
                      : <span><Package size="1em" /></span>
                    }
                  </div>

                  <div className={styles.info}>
                    <p className={styles.title}>{item.title}</p>
                    <p className={styles.price}>
                      {item.price > 0 ? `${item.price.toLocaleString()}원` : '가격 미정'}
                    </p>
                    {item.reviewScore > 0 && (
                      <p className={styles.stars}>
                        <IconStarFilled size={12} />
                        <span className={styles.starsNum}> {item.reviewScore.toFixed(1)}</span>
                      </p>
                    )}
                  </div>
                </div>
              )
            })
        }
      </div>
    </div>
  )
}
