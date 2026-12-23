// 회색 안내 상자
import { IconInfoCircle } from '@tabler/icons-react'
import styles from '../../styles/Notice.module.css'

export default function Notice({ children }) {
  return (
    <p className={styles.notice} role="note">
      <IconInfoCircle size={18} stroke={1.8} aria-hidden="true" />
      <span>{children}</span>
    </p>
  )
}
