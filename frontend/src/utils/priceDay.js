// 가격이 언제 것인지 — 오늘 받은 가격이면 null, 예전에 저장한 가격이면 "12월 22일" (작년 것이면 연도까지)
export function priceDay(priceAt) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(priceAt || '')
  if (!m) return null
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' })
  if (m[0] === today) return null
  return `${m[1] === today.slice(0, 4) ? '' : `${m[1]}년 `}${Number(m[2])}월 ${Number(m[3])}일`
}

// 가격 옆에 작게 붙이는 기준일 ("12월 22일 기준") — 오늘 받은 가격이면 붙이지 않는다
// storedDay: 상품에 받은 시각이 없을 때 쓰는 날짜 (useStoredDay)
export function priceBasis(p, storedDay = null) {
  const day = priceDay(p?.priceAt) ?? storedDay
  return day ? `${day} 기준` : null
}

// 저장된 가격 a가 b보다 먼저 받은 것인지 — 시각이 없으면 방금 받은 가격이라 오래된 것으로 보지 않는다
export const isOlderPrice = (a, b) => !!a && !!b && a < b
