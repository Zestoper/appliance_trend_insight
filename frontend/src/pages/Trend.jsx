import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import styles from '../styles/Trend.module.css'
import { API_BASE } from '../config'
import { priceDay } from '../utils/priceDay'
import { useStoredDay } from '../utils/priceStatus'
import { IconPhoto, IconStarFilled } from '@tabler/icons-react'

const CATEGORIES = [
  "전체", "냉장고", "세탁기", "건조기", "에어컨",
  "공기청정기", "로봇청소기", "식기세척기", "에어프라이어", "TV",
]

function TrendBadge({ diff }) {
  if (diff > 8) return <span className={`${styles.chip} ${styles.up}`}>급상승</span>
  if (diff > 2) return <span className={`${styles.chip} ${styles.up}`}>상승</span>
  if (diff < -5) return <span className={`${styles.chip} ${styles.down}`}>하락</span>
  return <span className={styles.chip}>유지</span>
}

// 오른쪽 칸: 지금 목록에 나온 제품들의 트렌드 지수를 품목별로 평균 낸 순위
function CategorySide({ items, onCatClick }) {
  const catMap = {}
  items.forEach(item => {
    if (!item.category) return
    const c = (catMap[item.category] ??= { total: 0, count: 0 })
    c.total += item.trend_score || 0
    c.count++
  })
  const ranked = Object.entries(catMap)
    .map(([cat, { total, count }]) => ({ cat, avg: Math.round(total / count) }))
    .sort((a, b) => b.avg - a.avg)
    .slice(0, 8)
  const tags = [...new Set(items.map(i => i.tag).filter(Boolean))].slice(0, 8)
  if (!ranked.length) return null

  return (
    <aside className={styles.side}>
      <h2 className={styles.sideTitle}>품목별 트렌드 지수</h2>
      <p className={styles.sideDesc}>위 순위에 든 제품들의 평균</p>
      <ol className={styles.sideList}>
        {ranked.map(({ cat, avg }, i) => (
          <li key={cat}>
            <button className={styles.sideItem} onClick={() => onCatClick(cat)}>
              <span className={`${styles.sideRank} ${i < 3 ? styles.sideRankTop : ''}`}>{i + 1}</span>
              <span>{cat}</span>
              <span className={styles.sideScore}>{avg}</span>
            </button>
          </li>
        ))}
      </ol>
      {tags.length > 0 && (
        <>
          <p className={styles.tagLabel}>많이 나온 키워드</p>
          <div className={styles.tagList}>
            {tags.map(tag => <span key={tag} className={styles.tag}>#{tag}</span>)}
          </div>
        </>
      )}
    </aside>
  )
}

function RankRow({ item, rank, onClick }) {
  const score = item.rank_score != null ? item.rank_score : item.trend_score > 0 ? Math.round(item.trend_score) : null
  return (
    <div className={styles.row} role="link" tabIndex={0} onClick={onClick} onKeyDown={e => e.key === 'Enter' && onClick()}>
      <div className={`${styles.rankNum} ${rank <= 3 ? styles.rankTop : ''}`}>{rank}</div>
      <div className={styles.thumb}>
        {item.image ? <img src={item.image} alt="" loading="lazy" /> : <IconPhoto size={26} stroke={1.4} />}
      </div>
      <div className={styles.info}>
        <div className={styles.infoTop}>
          {item.category && <span className={styles.chip}>{item.category}</span>}
          <TrendBadge diff={item.trend_diff ?? 0} />
        </div>
        <p className={styles.itemTitle}>{item.title}</p>
        <div className={styles.itemMeta}>
          {item.price > 0 && <span className={styles.price}>{item.price.toLocaleString('ko-KR')}원</span>}
          {item.reviewScore > 0 && (
            <span className={styles.rating}><IconStarFilled size={14} />{item.reviewScore.toFixed(1)}</span>
          )}
          {item.reviewCount > 0 && <span>후기 {item.reviewCount.toLocaleString('ko-KR')}개</span>}
        </div>
        {item.reason && <p className={styles.reason}>{item.reason}</p>}
      </div>
      {score != null && (
        <div className={styles.scoreWrap}>
          {item.tag && <span className={styles.aiTag}>{item.tag}</span>}
          <span className={styles.scoreNum}>{score}</span>
          <span className={styles.scoreLabel}>트렌드 지수</span>
        </div>
      )}
    </div>
  )
}

export default function Trend() {
  const navigate = useNavigate()
  const storedDay = useStoredDay()
  const [cache, setCache] = useState({})
  const [active, setActive] = useState('전체')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  async function load(cat) {
    if (cache[cat]) { setActive(cat); return }
    setActive(cat)
    setLoading(true)
    setError(null)
    try {
      const url = cat === '전체'
        ? `${API_BASE}/api/trend`
        : `${API_BASE}/api/trend?category=${encodeURIComponent(cat)}`
      const data = await fetch(url).then(r => r.json())
      if (data.error) setError(data.error)
      setCache(prev => ({ ...prev, [cat]: data.items ?? [] }))
    } catch {
      setError('데이터를 불러오지 못했습니다')
    } finally {
      setLoading(false)
    }
  }

  // 처음 들어오면 전체 순위를 불러온다
  useEffect(() => {
    let off = false
    fetch(`${API_BASE}/api/trend`)
      .then(r => r.json())
      .then(data => {
        if (off) return
        if (data.error) setError(data.error)
        setCache(prev => ({ ...prev, '전체': data.items ?? [] }))
      })
      .catch(() => { if (!off) setError('데이터를 불러오지 못했습니다') })
      .finally(() => { if (!off) setLoading(false) })
    return () => { off = true }
  }, [])

  const items = cache[active] ?? []
  const day = priceDay(items[0]?.priceAt) ?? storedDay   // 품목마다 순위를 만든 날이 다르다

  return (
    <div className={styles.page} data-scroll-container>
      <Navbar />
      <div className={styles.container}>

        <div className={styles.header}>
          <h1 className={styles.title}>트렌드 TOP 10</h1>
          <p className={styles.subtitle}>네이버 데이터랩 검색 관심도와 실사용 후기를 함께 본 순위예요{day && ` · 가격은 ${day} 기준이에요`}</p>
        </div>

        <div className={styles.filters}>
          {CATEGORIES.map(cat => (
            <button
              key={cat}
              className={`${styles.filterBtn} ${active === cat ? styles.filterActive : ''}`}
              onClick={() => load(cat)}
            >
              {cat}
            </button>
          ))}
        </div>

        <div className={styles.body}>
          <div className={styles.mainCol}>
            {loading && (
              <div className={styles.loadingWrap}>
                <div className={styles.spinner} />
                <p>트렌드 분석 중...</p>
              </div>
            )}

            {error && <p className={styles.error}>{error}</p>}

            {!loading && items.length > 0 && (
              <div className={styles.list}>
                {items.map((item, i) => (
                  <RankRow
                    key={item.id ?? i}
                    item={item}
                    rank={i + 1}
                    onClick={() => navigate(`/report/${item.id}`, {
                      state: { product: item, category: item.category },
                    })}
                  />
                ))}
              </div>
            )}
          </div>

          <CategorySide items={items} onCatClick={cat => load(cat)} />
        </div>

      </div>
    </div>
  )
}
