// 상품 가격을 지금 가져오고 있는지 · 마지막으로 가져온 날 (/api/price-status)
import { useEffect, useState } from 'react'
import { API_BASE } from '../config'
import { priceDay } from './priceDay'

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

// 새 가격을 못 가져오는 동안 화면의 가격이 언제 것인지 ("12월 22일") — 지금 가져오고 있으면 null
export function useStoredDay() {
  const status = usePriceStatus()
  return status?.live === false ? priceDay(status.last_at) : null
}
