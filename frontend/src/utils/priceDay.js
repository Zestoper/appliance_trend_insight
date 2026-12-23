// 가격이 언제 것인지 — 오늘 받은 가격이면 null, 예전에 저장한 가격이면 "12월 22일"
export function priceDay(priceAt) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(priceAt || '')
  if (!m) return null
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' })
  return m[0] === today ? null : `${Number(m[2])}월 ${Number(m[3])}일`
}
