// 상품 가격을 새로 가져오지 못하는 동안 '언제 가격인지'를 알려 주는 안내 (/api/price-status)
import { useEffect, useState } from 'react'
import { IconInfoCircle } from '@tabler/icons-react'
import { API_BASE } from '../../config'
import styles from '../../styles/PriceNotice.module.css'

let _status = null   // 화면을 옮겨 다닐 때마다 다시 묻지 않게 한 번만 받는다
function fetchStatus() {
  if (!_status) {
    _status = fetch(`${API_BASE}/api/price-status`)
      .then(r => (r.ok ? r.json() : Promise.reject(r.status)))
      .catch(() => { _status = null; return null })
  }
  return _status
}

export function usePriceStatus() {
  const [status, setStatus] = useState(null)
  useEffect(() => {
    let alive = true
    fetchStatus().then(d => { if (alive) setStatus(d) })
    return () => { alive = false }
  }, [])
  return status
}

export default function PriceNotice({ extra }) {
  const status = usePriceStatus()
  if (!status || status.live || !status.last_at) return null
  const [y, m, d] = status.last_at.slice(0, 10).split('-').map(Number)
  return (
    <p className={styles.notice} role="note">
      <IconInfoCircle size={18} stroke={1.8} aria-hidden="true" />
      <span>상품 정보와 가격은 <b>{y}년 {m}월 {d}일</b>에 마지막으로 가져온 값이에요. 지금 가격은 판매처에서 확인해 주세요.{extra && ` ${extra}`}</span>
    </p>
  )
}
