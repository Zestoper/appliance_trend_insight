// 가전 품목 아이콘 (2026-12 · 가전무쌍 전용으로 새로 그림)
// 32×32 격자 · 선 1.6 · 둥근 끝 / 몸통은 글자색(currentColor) · 특징 부분만 하늘색(--icon-accent)으로 칠한 두 톤
// 쓰는 곳: 메인 카테고리 줄 · 전체 카테고리 창 (앱 res/drawable/ic_cat_*.xml도 같은 모양)
const A = 'var(--icon-accent, #7CC4F0)'

const ICONS = {
  냉장고: <>
    <rect x="10.5" y="5.5" width="11" height="6.5" rx="1.5" fill={A} stroke="none" />
    <rect x="9" y="4" width="14" height="24" rx="2.5" />
    <path d="M9 13.5h14M12.5 7.5v3M12.5 16.5v5" />
  </>,
  에어컨: <>
    <rect x="4" y="6" width="24" height="10.5" rx="2.5" />
    <path d="M7.5 13h17" />
    <circle cx="24" cy="9.3" r="1" fill="currentColor" stroke="none" />
    <path d="M10 20c1 1.4 1 2.6 0 4s-1 2.6 0 4M16 20c1 1.4 1 2.6 0 4s-1 2.6 0 4M22 20c1 1.4 1 2.6 0 4s-1 2.6 0 4" stroke={A} />
  </>,
  세탁기: <>
    <path d="M10.6 19a5.4 5.4 0 0 0 10.8 0z" fill={A} stroke="none" />
    <rect x="6" y="4" width="20" height="24" rx="3" />
    <path d="M6 9.5h20M15 7h6.5" />
    <circle cx="10" cy="6.8" r="0.9" fill="currentColor" stroke="none" />
    <circle cx="16" cy="19" r="6" />
  </>,
  건조기: <>
    <rect x="6" y="4" width="20" height="24" rx="3" />
    <path d="M6 9.5h20M9.5 7h6" />
    <circle cx="22" cy="6.8" r="1.2" />
    <circle cx="16" cy="19" r="6" />
    <path d="M13.5 16c.8 1 .8 2 0 3s-.8 2 0 3M16 16c.8 1 .8 2 0 3s-.8 2 0 3M18.5 16c.8 1 .8 2 0 3s-.8 2 0 3" stroke={A} />
  </>,
  TV: <>
    <rect x="6" y="9" width="20" height="11" rx="1" fill={A} opacity="0.45" stroke="none" />
    <rect x="3" y="6" width="26" height="17" rx="2.5" />
    <path d="M16 23v4M11.5 27h9" />
  </>,
  제습기: <>
    <rect x="8" y="4" width="16" height="24" rx="3" />
    <path d="M11.5 8h9M11.5 10.8h9" />
    <path d="M16 14.5c-2 2.6-3.2 4.4-3.2 6a3.2 3.2 0 0 0 6.4 0c0-1.6-1.2-3.4-3.2-6z" fill={A} stroke="none" />
  </>,
  전자레인지: <>
    <rect x="6" y="10" width="15" height="12" rx="1.5" fill={A} opacity="0.5" stroke="none" />
    <rect x="3" y="7" width="26" height="18" rx="2.5" />
    <rect x="6" y="10" width="15" height="12" rx="1.5" />
    <circle cx="25" cy="12" r="1" /><circle cx="25" cy="16" r="1" /><path d="M24 21h2" />
  </>,
  공기청정기: <>
    <rect x="9" y="4" width="14" height="24" rx="4" />
    <circle cx="16" cy="11" r="3.5" fill={A} stroke="none" />
    <path d="M12 18h8M12 21h8M12 24h8" />
  </>,
  로봇청소기: <>
    <circle cx="16" cy="16" r="11" />
    <path d="M8.2 12.5a9 9 0 0 1 15.6 0" />
    <circle cx="16" cy="18.5" r="3.2" fill={A} stroke="none" />
  </>,
  식기세척기: <>
    <rect x="10" y="14" width="2.6" height="9" rx="1.3" fill={A} stroke="none" />
    <rect x="14.7" y="14" width="2.6" height="9" rx="1.3" fill={A} stroke="none" />
    <rect x="19.4" y="14" width="2.6" height="9" rx="1.3" fill={A} stroke="none" />
    <rect x="6" y="4" width="20" height="24" rx="3" />
    <path d="M6 10h20M12 7h8" />
  </>,
  에어프라이어: <>
    <rect x="7" y="5" width="18" height="23" rx="5" />
    <path d="M7 18h18" />
    <circle cx="16" cy="11" r="2.6" />
    <rect x="12.5" y="21" width="7" height="3" rx="1.2" fill={A} stroke="none" />
  </>,
  전기밥솥: <>
    <rect x="12" y="18" width="8" height="4" rx="1" fill={A} stroke="none" />
    <path d="M5 14a11 7 0 0 1 22 0v8a5 5 0 0 1-5 5H10a5 5 0 0 1-5-5z" />
    <path d="M5 14h22" />
    <rect x="13" y="4.5" width="6" height="3" rx="1.5" />
  </>,
  커피머신: <>
    <path d="M12 19h8v3a3 3 0 0 1-3 3h-2a3 3 0 0 1-3-3z" fill={A} stroke="none" />
    <path d="M8 28V6.5A2.5 2.5 0 0 1 10.5 4h11A2.5 2.5 0 0 1 24 6.5V28zM8 11h16M16 11v4M6 28h20" />
  </>,
  믹서기: <>
    <path d="M11.4 12h9.2l-1 8h-7.2z" fill={A} stroke="none" />
    <path d="M10 5h12l-2 15h-8z" />
    <rect x="9" y="20" width="14" height="8" rx="2" />
    <circle cx="16" cy="24" r="1.2" />
  </>,
  전기포트: <>
    <rect x="6" y="25.5" width="17" height="2.6" rx="1" fill={A} stroke="none" />
    <path d="M9 10h11l2 15H7zM21 12h2.5a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H22M11.5 7h6M14.5 5v2" />
  </>,
  사운드바: <>
    <rect x="3" y="12" width="26" height="8" rx="3" />
    <circle cx="9" cy="16" r="1.7" fill={A} stroke="none" />
    <circle cx="16" cy="16" r="1.7" fill={A} stroke="none" />
    <circle cx="23" cy="16" r="1.7" fill={A} stroke="none" />
  </>,
  '블루투스 스피커': <>
    <rect x="9" y="4" width="14" height="24" rx="4" />
    <circle cx="16" cy="19" r="4.5" fill={A} stroke="none" />
    <circle cx="16" cy="9.5" r="1.8" />
  </>,
  프로젝터: <>
    <rect x="4" y="10" width="24" height="13" rx="3" />
    <circle cx="20.5" cy="16.5" r="4" fill={A} stroke="none" />
    <circle cx="20.5" cy="16.5" r="4" />
    <path d="M8 14.5h5M8 18.5h5M8 23v2.5M24 23v2.5" />
  </>,
  가습기: <>
    <circle cx="16" cy="20.5" r="2.2" fill={A} stroke="none" />
    <path d="M9 13a7 7 0 0 1 14 0v12a3 3 0 0 1-3 3h-8a3 3 0 0 1-3-3z" />
    <path d="M13 8c-1-1.2-1-2.3 0-3.5M19 8c1-1.2 1-2.3 0-3.5M16 8V4" stroke={A} />
  </>,
  선풍기: <>
    <g fill={A} stroke="none">
      <path d="M16 11c-1-3.6.6-5.8 2.6-5.2 2 .7 1 3.8-2.6 5.2z" />
      <path d="M16 11c-1-3.6.6-5.8 2.6-5.2 2 .7 1 3.8-2.6 5.2z" transform="rotate(120 16 13)" />
      <path d="M16 11c-1-3.6.6-5.8 2.6-5.2 2 .7 1 3.8-2.6 5.2z" transform="rotate(240 16 13)" />
    </g>
    <circle cx="16" cy="13" r="9" />
    <circle cx="16" cy="13" r="1.6" fill="currentColor" stroke="none" />
    <path d="M16 22v5M11 27.5h10" />
  </>,
  전기히터: <>
    <path d="M10 10v12M14 10v12M18 10v12M22 10v12" stroke={A} />
    <rect x="5" y="6" width="22" height="20" rx="3" />
    <path d="M8 26v2M24 26v2" />
  </>,
  헤어드라이어: <>
    <circle cx="19" cy="12" r="3" fill={A} stroke="none" />
    <circle cx="19" cy="12" r="7" />
    <path d="M12 9.5H5.5A1.5 1.5 0 0 0 4 11v2a1.5 1.5 0 0 0 1.5 1.5H12M17 18.7 15.5 28h4l1-9" />
  </>,
  헤어스타일러: <>
    <rect x="14" y="4" width="4" height="15" rx="2" fill={A} stroke="none" />
    <rect x="14" y="4" width="4" height="15" rx="2" />
    <rect x="13" y="19" width="6" height="9" rx="2" />
    <path d="M18 8l3 1.5v6L18 17" />
  </>,
  주방가전: null,   // 아래에서 전자레인지 모양을 같이 쓴다
  전체: <>
    <rect x="18" y="18" width="8" height="8" rx="2" fill={A} stroke="none" />
    <rect x="6" y="6" width="8" height="8" rx="2" /><rect x="18" y="6" width="8" height="8" rx="2" />
    <rect x="6" y="18" width="8" height="8" rx="2" /><rect x="18" y="18" width="8" height="8" rx="2" />
  </>,
}
ICONS.주방가전 = ICONS.전자레인지
ICONS.세탁건조기 = ICONS.세탁기
ICONS.텔레비전 = ICONS.TV

export function hasApplianceIcon(name) {
  return !!ICONS[name]
}

export default function ApplianceIcon({ name, size = 28, title }) {
  const body = ICONS[name] ?? ICONS.전체
  return (
    <svg
      width={size} height={size} viewBox="0 0 32 32"
      fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"
      role={title ? 'img' : undefined} aria-label={title} aria-hidden={title ? undefined : 'true'}
    >
      {body}
    </svg>
  )
}
