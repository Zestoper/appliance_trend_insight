import Navbar from './Navbar'
import { TIER_LABEL } from '../../config'
import { LEGAL } from '../../legal/legalInfo'
import s from '../../styles/TierPaywall.module.css'

export default function TierPaywall({ required, title, desc }) {
  return (
    <div className={s.page}>
      <Navbar />
      <div className={s.box}>
        <div className={s.icon}>
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <rect x="3" y="11" width="18" height="11" rx="2" />
            <path d="M7 11V7a5 5 0 0 1 10 0v4" />
          </svg>
        </div>
        <p className={s.badge}>{TIER_LABEL[required]} 등급 전용</p>
        <h1 className={s.title}>{title || `${TIER_LABEL[required]} 등급부터 열람 가능합니다`}</h1>
        <p className={s.desc}>{desc || '사업자 회원 등급은 관리자 승인으로 부여돼요. 등급 변경이 필요하면 아래 메일로 문의해 주세요.'}</p>
        <a className={s.btn} href={`mailto:${LEGAL.contactEmail}?subject=${encodeURIComponent('[등급 문의] ' + TIER_LABEL[required])}`}>
          등급 문의하기
        </a>
      </div>
    </div>
  )
}
