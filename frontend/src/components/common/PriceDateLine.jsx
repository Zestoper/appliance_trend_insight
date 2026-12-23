// 새 가격을 못 받는 동안 제목 아래에 붙는 한 줄 (day가 없으면 = 지금 가격을 받고 있으면 그리지 않는다)
import styles from '../../styles/Notice.module.css'

export default function PriceDateLine({ day, text }) {
  if (!day) return null
  return <p className={styles.line}>{text ?? `가격은 ${day} 기준이에요. 지금 가격은 판매처에서 확인해 주세요.`}</p>
}
