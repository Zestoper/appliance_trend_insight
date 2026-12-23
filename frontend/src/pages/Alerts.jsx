import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { IconBell, IconBellRinging, IconPhoto, IconTrash } from '@tabler/icons-react'
import Navbar from '../components/common/Navbar'
import Notice from '../components/common/Notice'
import { usePriceStatus, useStoredDay } from '../utils/priceStatus'
import { useAuth } from '../context/AuthContext'
import { API_BASE } from '../config'
import s from '../styles/Alerts.module.css'

const won = n => `${Number(n).toLocaleString('ko-KR')}원`
const kDate = iso => {
  if (!iso) return null
  const d = new Date(iso)
  return `${d.getMonth() + 1}월 ${d.getDate()}일`
}

// 가격 알림 — 내가 등록한 알림 목록 (실제 서버 값만 보여 준다)
export default function Alerts() {
  const navigate = useNavigate()
  const { isLoggedIn, token } = useAuth()
  const [data, setData] = useState({ token: null, alerts: null, summary: null, error: false })
  const [deleting, setDeleting] = useState({})
  const paused = usePriceStatus()?.live === false
  const lastDay = useStoredDay()

  useEffect(() => {
    if (!isLoggedIn || !token) return
    const headers = { Authorization: `Bearer ${token}` }
    Promise.all([
      fetch(`${API_BASE}/api/user/alerts`, { headers }).then(r => (r.ok ? r.json() : Promise.reject(r.status))),
      fetch(`${API_BASE}/api/user/summary`, { headers }).then(r => (r.ok ? r.json() : null)).catch(() => null),
    ])
      .then(([a, sm]) => setData({ token, alerts: a.alerts || [], summary: sm, error: false }))
      .catch(() => setData({ token, alerts: null, summary: null, error: true }))
  }, [isLoggedIn, token])

  const ready = data.token === token
  const alerts = ready ? data.alerts : null
  const count = data.summary?.alerts?.count ?? alerts?.length
  const limit = data.summary?.alerts?.limit

  async function remove(id) {
    setDeleting(p => ({ ...p, [id]: true }))
    try {
      const r = await fetch(`${API_BASE}/api/user/alerts/${id}`, { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
      if (r.ok) setData(d => ({ ...d, alerts: d.alerts.filter(a => a.alert_id !== id) }))
    } finally {
      setDeleting(p => ({ ...p, [id]: false }))
    }
  }

  function open(a) {
    if (!a.product_key) return
    navigate(`/report/${a.product_key}`, {
      state: { product: { id: a.product_key, title: a.product_name, image: a.image || '', price: a.min_price }, category: a.category || '제품' },
    })
  }

  return (
    <div className={s.page} data-scroll-container>
      <Navbar />
      <main className={s.wrap}>
        <header className={s.head}>
          <div>
            <h1>가격 알림</h1>
            <p>목표가에 도달하거나 30일 최저가가 새로 나오면 알려드려요</p>
          </div>
          {isLoggedIn && count != null && (
            <span className={s.count}>{count}{limit ? ` / ${limit}` : ''}개 등록</span>
          )}
        </header>

        {paused && (
          <Notice>새 가격을 받지 못하고 있어서 알림은 잠시 쉬어요.{lastDay && <> 마지막으로 가격을 받은 날은 <b>{lastDay}</b>이에요.</>}</Notice>
        )}

        {!isLoggedIn ? (
          <div className={s.box}>
            <IconBell size={32} stroke={1.5} />
            <h2>로그인하고 가격 알림을 받아 보세요</h2>
            <p>제품 화면에서 목표 가격을 정해 두면 그 가격이 됐을 때 알려드려요</p>
            <Link to="/login" className={s.primary}>로그인</Link>
          </div>
        ) : data.error && ready ? (
          <div className={s.box}><p>알림 목록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.</p></div>
        ) : alerts == null ? (
          <div className={s.list}>{[0, 1, 2].map(i => <div key={i} className={s.skel} />)}</div>
        ) : alerts.length === 0 ? (
          <div className={s.box}>
            <IconBell size={32} stroke={1.5} />
            <h2>아직 등록한 알림이 없어요</h2>
            <p>제품을 검색한 뒤 제품 화면에서 종 버튼을 누르면 알림을 등록할 수 있어요</p>
            <Link to="/" className={s.primary}>제품 찾으러 가기</Link>
          </div>
        ) : (
          <ul className={s.list}>
            {alerts.map(a => {
              const reached = a.min_price != null && a.target_price && a.min_price <= a.target_price
              return (
                <li key={a.alert_id} className={s.item}>
                  <button className={s.thumb} onClick={() => open(a)} aria-label={`${a.product_name} 제품 보기`}>
                    {a.image ? <img src={a.image} alt="" loading="lazy" /> : <IconPhoto size={24} stroke={1.4} />}
                  </button>
                  <div className={s.info}>
                    <button className={s.name} onClick={() => open(a)}>{a.product_name}</button>
                    <div className={s.prices}>
                      {a.target_price ? <span>목표가 <b>{won(a.target_price)}</b></span> : null}
                      <span>{paused && lastDay ? `${lastDay} 최저가` : '지금 최저가'} <b>{a.min_price != null ? won(a.min_price) : '확인 중'}</b></span>
                    </div>
                    <div className={s.meta}>
                      {reached
                        ? <span className={`${s.chip} ${s.chipOn}`}><IconBellRinging size={14} />목표가 도달</span>
                        : a.min_price != null && a.target_price
                          ? <span className={s.chip}>목표까지 {won(a.min_price - a.target_price)}</span>
                          : null}
                      {a.vs_hist_pct != null && (
                        <span className={s.chip}>
                          {Math.round(a.vs_hist_pct) === 0
                            ? '역대 평균과 비슷함'
                            : `역대 평균보다 ${Math.abs(Math.round(a.vs_hist_pct))}% ${a.vs_hist_pct < 0 ? '낮음' : '높음'}`}
                        </span>
                      )}
                      {kDate(a.last_updated) && <span className={s.when}>{kDate(a.last_updated)} 확인</span>}
                    </div>
                  </div>
                  <button className={s.del} onClick={() => remove(a.alert_id)} disabled={!!deleting[a.alert_id]}
                    aria-label={`${a.product_name} 알림 삭제`}>
                    <IconTrash size={18} stroke={1.8} />
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </main>
    </div>
  )
}
