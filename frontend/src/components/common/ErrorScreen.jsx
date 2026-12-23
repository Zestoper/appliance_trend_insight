// 화면을 그리다 오류가 나면 하얀 빈 화면 대신 안내를 보여 준다 (다른 주소로 옮기면 다시 정상 화면)
import { Component } from 'react'
import { useLocation } from 'react-router-dom'
import ApplianceIcon from './ApplianceIcon'

const button = { padding: '12px 20px', borderRadius: 10, font: 'inherit', fontSize: 15, textDecoration: 'none', cursor: 'pointer' }

class Boundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() { return { failed: true } }

  componentDidUpdate(prev) {
    if (this.state.failed && prev.at !== this.props.at) this.setState({ failed: false })
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div style={{ minHeight: '100dvh', background: 'var(--page)' }}>
        <main role="alert" style={{ maxWidth: 520, margin: '0 auto', padding: '140px 24px 60px', textAlign: 'center', color: 'var(--ink)' }}>
          <div style={{ display: 'inline-flex', width: 72, height: 72, borderRadius: 22, alignItems: 'center', justifyContent: 'center',
            background: 'var(--brand-container)', color: 'var(--on-brand-container)', '--icon-accent': 'var(--sky)' }}>
            <ApplianceIcon name="전체" size={38} />
          </div>
          <h1 style={{ margin: '20px 0 8px', fontSize: 24, fontWeight: 800 }}>화면을 표시하지 못했어요</h1>
          <p style={{ margin: 0, color: 'var(--ink-2)', fontSize: 15, lineHeight: 1.6 }}>
            일시적인 오류가 생겼어요. 새로고침해도 같으면 홈에서 다시 찾아보세요.
          </p>
          <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 24, flexWrap: 'wrap' }}>
            <button type="button" onClick={() => window.location.reload()}
              style={{ ...button, border: 0, background: 'var(--brand)', color: 'var(--on-brand)', fontWeight: 700 }}>새로고침</button>
            <a href="/" style={{ ...button, border: '1px solid var(--line)', color: 'var(--ink)' }}>홈으로</a>
          </div>
        </main>
      </div>
    )
  }
}

export default function ErrorScreen({ children }) {
  return <Boundary at={useLocation().key}>{children}</Boundary>
}
