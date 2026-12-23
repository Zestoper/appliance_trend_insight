import { useEffect, useState } from 'react'
import { API_BASE } from '../config'
import { useAuth } from '../context/AuthContext'
import Navbar from '../components/common/Navbar'
import PriceNotice, { usePriceStatus } from '../components/common/PriceNotice'
import {
  AiBanner, AlertCard, AnalysisSteps, CategoryRow, DealCards, HomeFooter, HomeHero, PriceMoves, RisingBox,
} from '../components/home/HomeSections'
import s from '../styles/HomeMain.module.css'

// 메인에 보이는 숫자 · 상품 · 순위는 모두 서버의 실제 데이터다. 못 받아 온 칸은 숨긴다 (예시 값으로 채우지 않는다).
const getJson = (url, opts) => fetch(url, opts).then(r => (r.ok ? r.json() : null)).catch(() => null)

export default function Home() {
  const { isLoggedIn, token, user } = useAuth()
  const paused = usePriceStatus()?.live === false
  const [deals, setDeals] = useState(null)
  const [dealsLoading, setDealsLoading] = useState(true)
  const [rising, setRising] = useState(null)
  const [priceMoves, setPriceMoves] = useState(null)
  // 로그인한 사람의 알림 · 요약 (어느 토큰으로 받은 값인지 같이 둬서 로그아웃하면 바로 안 보이게 한다)
  const [mine, setMine] = useState({ token: null, alerts: null, summary: null })

  useEffect(() => {
    getJson(`${API_BASE}/api/home/deals?limit=40&per_cat=12`).then(d => { setDeals(d); setDealsLoading(false) })
    getJson(`${API_BASE}/api/home/rising`).then(setRising)
    getJson(`${API_BASE}/api/home/price-index`).then(setPriceMoves)
  }, [])

  useEffect(() => {
    if (!isLoggedIn || !token) return
    const headers = { Authorization: `Bearer ${token}` }
    Promise.all([
      getJson(`${API_BASE}/api/user/alerts`, { headers }),
      getJson(`${API_BASE}/api/user/summary`, { headers }),
    ]).then(([a, sm]) => setMine({ token, alerts: a?.alerts || [], summary: sm }))
  }, [isLoggedIn, token])
  const current = isLoggedIn && mine.token === token
  const myAlerts = current ? mine.alerts : null
  const summary = current ? mine.summary : null

  const popular = (rising?.pop?.['전체'] || []).map(r => r.name)

  return (
    <>
    {/* 헤더는 메인 스타일(.page)의 영향을 받지 않게 바깥에 둔다 */}
    <Navbar />
    <div className={s.page} data-scroll-container>
      <main>
        <HomeHero popular={popular} trackedProducts={deals?.tracked_products ?? null} />
        <div className={s.wrap}>
          <div className={s.noticeRow}><PriceNotice /></div>
          <CategoryRow />
          <DealCards deals={deals} loading={dealsLoading} />
          <PriceMoves data={priceMoves} />
          <section className={`${s.section} ${s.two}`} style={rising?.groups ? undefined : { gridTemplateColumns: 'minmax(0,1fr)' }}>
            <RisingBox rising={rising} />
            <AlertCard
              isLoggedIn={isLoggedIn}
              name={summary?.display_name || user?.nickname}
              alerts={myAlerts}
              summary={summary}
              paused={paused}
            />
          </section>
          <AnalysisSteps />
          <AiBanner />
        </div>
      </main>
      <HomeFooter />
    </div>
    </>
  )
}
