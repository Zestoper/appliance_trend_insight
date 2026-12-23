// 판매처 제품과 조달청 등록 제품을 나눠 보는 탭 — 가격 기준이 달라서 한 목록에 섞지 않는다
import { IconInfoCircle } from '@tabler/icons-react'
import { usePriceStatus } from './PriceNotice'
import styles from '../../styles/SourceTabs.module.css'
import notice from '../../styles/PriceNotice.module.css'

export function SourceTabs({ source, onChange, publicCount }) {
  const tabs = [['shop', '판매처 가격'], ['public', '조달청 등록 제품']]
  return (
    <div className={styles.tabs} role="tablist" aria-label="제품 목록 종류">
      {tabs.map(([key, label]) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={source === key}
          className={`${styles.tab} ${source === key ? styles.on : ''}`}
          onClick={() => source !== key && onChange(key)}
        >
          {label}
          {key === 'public' && publicCount > 0 && <span className={styles.count}>{publicCount.toLocaleString()}</span>}
        </button>
      ))}
    </div>
  )
}

export function PublicNotice() {
  const [, m, d] = (usePriceStatus()?.public_at || '').slice(0, 10).split('-').map(Number)
  return (
    <p className={notice.notice} role="note">
      <IconInfoCircle size={18} stroke={1.8} aria-hidden="true" />
      <span>
        <b>공공기관이 조달청 계약으로 사는 제품과 가격</b>이에요. 일반 판매 가격과 다르니 살 때는 판매처 가격을 확인해 주세요.
        {' '}출처 조달청 나라장터쇼핑몰{m && d ? ` · ${m}월 ${d}일 기준` : ''}
      </span>
    </p>
  )
}
