// 가전무쌍 로고 마크: 앱 아이콘과 같은 그림 (냉장고 + 가격표) · 웹은 네이비 바탕
export default function LogoMark({ size = 28, className }) {
  return (
    <svg className={className} width={size} height={size} viewBox="12 12 76 76" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
      <rect x="12" y="12" width="76" height="76" rx="18" fill="#1E3A5F" />
      <path d="M36,20 H58 A6,6 0 0 1 64,26 V74 A6,6 0 0 1 58,80 H36 A6,6 0 0 1 30,74 V26 A6,6 0 0 1 36,20 Z" fill="none" stroke="#fff" strokeWidth="5" />
      <path d="M30,42 H64" stroke="#fff" strokeWidth="5" />
      <path d="M38,28 V35 M38,50 V60" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
      <g transform="rotate(-20 66 64)">
        <path d="M56,56 h18 a4,4 0 0 1 4,4 v12 a4,4 0 0 1 -4,4 h-18 l-8,-10 z" fill="#FBBF24" />
        <circle cx="56" cy="66" r="2.5" fill="#1E3A5F" />
      </g>
    </svg>
  )
}
