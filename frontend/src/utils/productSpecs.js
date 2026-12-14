// 제품 세부 정보 (/api/product/specs) — 단일 제품 화면 · 제품 비교 화면이 같이 쓴다
// 에누리에 적힌 값만 오고 없는 값은 비어 있다. 화면은 빈 값을 숨긴다 (지어낸 값 없음).
import { useEffect, useState } from 'react'
import { API_BASE } from '../config'

const _cache = new Map()

export function fetchProductSpecs(product, { variants = true } = {}) {
  if (!product?.title) return Promise.resolve(null)
  const key = `${product.id ?? ''}|${product.title}|${variants ? 1 : 0}`
  if (_cache.has(key)) return _cache.get(key)
  const url = `${API_BASE}/api/product/specs?title=${encodeURIComponent(product.title)}`
    + `${product.id ? `&id=${encodeURIComponent(product.id)}` : ''}${variants ? '' : '&variants=false'}`
  const p = fetch(url)
    .then(r => (r.ok ? r.json() : null))
    .then(d => (d?.found ? d : null))
    .catch(() => null)
  _cache.set(key, p)
  p.then(d => { if (!d) _cache.delete(key) })   // 못 찾았으면 다음에 다시 물어본다
  return p
}

export function useProductSpecs(product, opts) {
  const [state, setState] = useState({ data: null, loading: !!product?.title })
  useEffect(() => {
    let alive = true
    if (!product?.title) { setState({ data: null, loading: false }); return }
    setState(s => ({ data: s.data, loading: true }))
    fetchProductSpecs(product, opts).then(d => { if (alive) setState({ data: d, loading: false }) })
    return () => { alive = false }
  }, [product?.id, product?.title])
  return state
}

// 에누리 분류 이름을 사람들이 부르는 이름으로 (일반세탁기 → 통돌이)
const KIND_ALIAS = { '일반세탁기': '통돌이 세탁기', '드럼세탁기': '드럼 세탁기' }
export const kindLabel = kind => (kind ? KIND_ALIAS[kind] ?? kind : null)

// "2024-09" → "2024년 9월"
export function releaseLabel(ym) {
  const m = /^(\d{4})-(\d{2})/.exec(ym || '')
  return m ? `${m[1]}년 ${Number(m[2])}월` : null
}

// "491L" · "21kg" · "65인치" → 숫자 (비교할 때만 쓴다)
export function capacityNum(cap) {
  const m = /([0-9]+(?:\.[0-9]+)?)/.exec(cap || '')
  return m ? Number(m[1]) : null
}

// "1등급" · "세탁:2등급" → 2 (낮을수록 좋음)
export function energyNum(e) {
  const m = /([0-9])\s*등급/.exec(e || '')
  return m ? Number(m[1]) : null
}

// 색 이름 → 동그라미에 칠할 대략의 색 (이름에 든 낱말로만 고른다 · 모르면 회색 테두리만)
const SWATCH = [
  ['화이트', '#F5F5F2'], ['아이보리', '#F3EEDF'], ['크림', '#F1E9D2'], ['베이지', '#E4D8C2'], ['샌드', '#D9C7A7'],
  ['실버', '#C7CBD1'], ['그레이', '#9CA3AF'], ['티타늄', '#8A8F96'], ['차콜', '#4A4E55'], ['블랙', '#25272B'],
  ['네이비', '#1F2F4F'], ['블루', '#3B6FB6'], ['스카이', '#9CCFEF'], ['민트', '#A8DCCB'], ['그린', '#5F8F6A'],
  ['올리브', '#7C8450'], ['카키', '#7D7A55'], ['핑크', '#EFC2C8'], ['코랄', '#F09A82'], ['레드', '#C0392B'],
  ['버건디', '#7A2638'], ['오렌지', '#F08A3E'], ['옐로', '#F2D16B'], ['골드', '#C9A65A'], ['브라운', '#7A5A43'],
  ['라벤더', '#C7B8E6'], ['퍼플', '#7E5BA6'],
]
export function swatchColor(name) {
  const hit = SWATCH.find(([w]) => (name || '').includes(w))
  return hit ? hit[1] : null
}

// 색 이름에서 기본 색 낱말만 (에센스화이트 → 화이트 · "(상단) 크림그레이 (하단) 에센스화이트" → 크림 · 그레이 · 화이트)
export function baseColors(name) {
  return SWATCH.map(([w]) => w).filter(w => (name || '').includes(w))
}
