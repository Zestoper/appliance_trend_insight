// 없는 주소로 들어왔을 때 (예전엔 빈 화면만 나왔다)
import { Link } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import ApplianceIcon from '../components/common/ApplianceIcon'

export default function NotFound() {
  return (
    <div style={{ minHeight: '100dvh', background: 'var(--page)' }}>
      <Navbar />
      <main style={{ maxWidth: 520, margin: '0 auto', padding: '140px 24px 60px', textAlign: 'center', color: 'var(--ink)' }}>
        <div style={{ display: 'inline-flex', width: 72, height: 72, borderRadius: 22, alignItems: 'center', justifyContent: 'center',
          background: 'var(--brand-container)', color: 'var(--on-brand-container)', '--icon-accent': 'var(--sky)' }}>
          <ApplianceIcon name="전체" size={38} />
        </div>
        <h1 style={{ margin: '20px 0 8px', fontSize: 24, fontWeight: 800 }}>페이지를 찾을 수 없어요</h1>
        <p style={{ margin: 0, color: 'var(--ink-2)', fontSize: 15, lineHeight: 1.6 }}>
          주소가 바뀌었거나 없어진 페이지예요. 홈에서 다시 찾아보세요.
        </p>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 24, flexWrap: 'wrap' }}>
          <Link to="/" style={{ padding: '12px 20px', borderRadius: 10, background: 'var(--brand)', color: 'var(--on-brand)', fontWeight: 700, textDecoration: 'none' }}>홈으로</Link>
          <Link to="/compare" style={{ padding: '12px 20px', borderRadius: 10, border: '1px solid var(--line)', color: 'var(--ink)', textDecoration: 'none' }}>제품 비교</Link>
        </div>
      </main>
    </div>
  )
}
