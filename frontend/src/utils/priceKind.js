// 가격의 종류 — 조달청 제품의 가격은 공공기관이 계약으로 사는 단가라 판매처 최저가와 섞어 비교하지 않는다
export const CONTRACT_LABEL = '공공기관 계약 가격'
export const isContract = p => p?.priceKind === 'contract'

// 조달청 제품은 파는 곳이 따로 없어서 모델명으로 실제 판매 가격을 찾아볼 수 있게 한다
export const shopSearchUrl = p =>
  `https://search.shopping.naver.com/search/all?query=${encodeURIComponent([p?.brand, p?.model].filter(Boolean).join(' ') || p?.title || '')}`
