import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  IconChevronDown, IconClock, IconHeadset, IconMenu2, IconMoon, IconSearch,
  IconSparkles, IconSun, IconUser, IconX, IconBell, IconLogout, IconShieldCheck, IconBuildingStore, IconReportAnalytics,
} from '@tabler/icons-react'
import LogoMark from './LogoMark'
import { useTheme } from '../../context/ThemeContext'
import { useAuth } from '../../context/AuthContext'
import { PRODUCT_CATEGORIES, isApplianceQuery } from '../../utils/applianceTerms'
import { isActiveBusiness } from '../../utils/role'
import s from '../../styles/SiteHeader.module.css'

// 사이트 공통 헤더 — 모든 화면이 같은 헤더를 쓴다 (메인 포함)
const SERVICES = [
  { to: '/timing', label: '구매 타이밍', desc: '가격 흐름으로 살 때를 확인', Icon: IconClock },
  { to: '/recommend', label: 'AI 추천', desc: '내 조건에 맞는 제품 추천', Icon: IconSparkles },
  { to: '/chat', label: 'AI 상담원', desc: '가전 구매 · 이용 방법 질문', Icon: IconHeadset },
]
const BUSINESS = [
  { to: '/b2b', label: '비즈니스 홈', desc: '사업자 전용 시장 흐름', Icon: IconBuildingStore },
  { to: '/b2b/analysis', label: '제품 분석', desc: '제품별 가격 · 검색량 · 후기', Icon: IconReportAnalytics },
]
const ERR = '가전제품 키워드를 입력해주세요 (예: 에어컨, 냉장고)'

function SearchBox({ autoFocus, onDone, onBlurOut }) {
  const navigate = useNavigate()
  const [err, setErr] = useState('')
  function submit(e) {
    e.preventDefault()
    const q = new FormData(e.currentTarget).get('q')?.toString().trim()
    if (!q) return
    if (!isApplianceQuery(q)) { setErr(ERR); return }
    setErr('')
    e.currentTarget.reset()
    onDone?.()
    navigate(`/products/${encodeURIComponent(q)}`)
  }
  return (
    <form className={s.search} role="search" onSubmit={submit}
      onBlur={e => { if (onBlurOut && !e.currentTarget.contains(e.relatedTarget)) onBlurOut() }}>
      <label className={s.searchBox}>
        <IconSearch size={18} stroke={2} aria-hidden="true" />
        <input name="q" autoFocus={autoFocus} placeholder="품목이나 모델명 검색" aria-label="가전 검색"
          onChange={() => err && setErr('')}
          onKeyDown={e => e.key === 'Escape' && onDone?.()} />
      </label>
      {err && <p className={s.searchErr} role="alert">{err}</p>}
    </form>
  )
}

function DropBtn({ k, label, active, drop, setDrop }) {
  return (
    <button className={`${s.link} ${active ? s.on : ''} ${drop === k ? s.open : ''}`}
      aria-expanded={drop === k} aria-haspopup="true" onClick={() => setDrop(d => (d === k ? null : k))}>
      {label}<IconChevronDown className={s.chev} size={15} stroke={2} />
    </button>
  )
}

function DropList({ groups, go, right }) {
  return (
    <div className={`${s.drop} ${right ? s.dropRight : ''}`} role="menu">
      {groups.map(g => (
        <div key={g.title ?? 'main'} className={s.dropGroup}>
          {g.title && <p className={s.dropTitle}>{g.title}</p>}
          {g.items.map(({ to, label, desc, Icon, onClick }) => (
            <button key={label} role="menuitem" className={s.dropItem} onClick={onClick ?? (() => go(to))}>
              <span className={s.dropIcon}><Icon size={19} stroke={1.8} /></span>
              <span><b>{label}</b>{desc && <small>{desc}</small>}</span>
            </button>
          ))}
        </div>
      ))}
    </div>
  )
}

export default function Navbar() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { isDark, toggle } = useTheme()
  const { isLoggedIn, user, logout } = useAuth()
  const [drop, setDrop] = useState(null)        // 'cat' | 'svc' | 'biz' | null
  const [searchOpen, setSearchOpen] = useState(false)
  const [panel, setPanel] = useState(false)
  const [acc, setAcc] = useState(null)          // 모바일 펼친 묶음
  const [hidden, setHidden] = useState(false)
  const [lastPath, setLastPath] = useState(pathname)
  const ref = useRef(null)
  const lastY = useRef(0)

  const business = isActiveBusiness(user) || user?.role === 'admin'
  const isHome = pathname === '/'
  const name = user?.nickname || user?.company_name || user?.email?.split('@')[0]

  // 화면을 옮기면 열린 메뉴를 닫고 헤더를 다시 보인다 (렌더 중에 맞춘다)
  if (lastPath !== pathname) {
    setLastPath(pathname); setDrop(null); setPanel(false); setSearchOpen(false); setHidden(false)
  }

  // 아래로 스크롤하면 헤더를 숨기고 위로 올리면 다시 보인다
  useEffect(() => {
    const box = document.querySelector('[data-scroll-container]')
    const target = box ?? window
    const onScroll = () => {
      const y = box ? box.scrollTop : window.scrollY
      const d = y - lastY.current
      if (Math.abs(d) < 6) return
      setHidden(d > 0 && y > 120)
      lastY.current = y
    }
    target.addEventListener('scroll', onScroll, { passive: true })
    return () => target.removeEventListener('scroll', onScroll)
  }, [pathname])

  useEffect(() => {
    if (!drop) return
    const close = e => { if (!ref.current?.contains(e.target)) setDrop(null) }
    const esc = e => e.key === 'Escape' && setDrop(null)
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [drop])

  const on = (...paths) => paths.some(p => (p === '/' ? pathname === '/' : pathname.startsWith(p)))
  const go = to => { setDrop(null); setPanel(false); navigate(to) }
  const alertTo = '/alerts'

  return (
    <>
      <header ref={ref} className={`${s.header} ${hidden && !panel && !drop ? s.hidden : ''}`}>
        <div className={s.inner}>
          <Link to="/" className={s.logo} aria-label="가전무쌍 홈">
            <LogoMark size={28} />가전무쌍
          </Link>

          <nav className={s.menu} aria-label="주 메뉴">
            <Link to="/" className={`${s.link} ${on('/') ? s.on : ''}`}>홈</Link>
            <div className={s.item}>
              <DropBtn drop={drop} setDrop={setDrop} k="cat" label="카테고리" active={on('/products', '/report')} />
              {drop === 'cat' && (
                <div className={`${s.drop} ${s.dropWide}`} role="menu">
                  {PRODUCT_CATEGORIES.map(g => (
                    <div key={g.name}>
                      <h4>{g.name}</h4>
                      {g.items.map(it => (
                        <button key={it} role="menuitem" onClick={() => go(`/products/${encodeURIComponent(it)}`)}>{it}</button>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>
            <Link to="/trend" className={`${s.link} ${on('/trend') ? s.on : ''}`}>트렌드</Link>
            <Link to="/compare" className={`${s.link} ${on('/compare') ? s.on : ''}`}>제품 비교</Link>
            <Link to={alertTo} className={`${s.link} ${on('/alerts') ? s.on : ''}`}>가격 알림</Link>
            <div className={s.item}>
              <DropBtn drop={drop} setDrop={setDrop} k="svc" label="서비스" active={on('/timing', '/recommend', '/chat', '/b2b')} />
              {drop === 'svc' && (
                <DropList go={go} groups={[
                  { items: SERVICES },
                  ...(business ? [{ title: '사업자 전용', items: BUSINESS }] : []),
                ]} />
              )}
            </div>
          </nav>

          <div className={s.right}>
            {!isHome && (
              <span className={s.desktopOnly}>
                {searchOpen
                  ? <SearchBox autoFocus onDone={() => setSearchOpen(false)} onBlurOut={() => setSearchOpen(false)} />
                  : <button className={s.iconBtn} onClick={() => setSearchOpen(true)} aria-label="검색"><IconSearch size={20} stroke={1.8} /></button>}
              </span>
            )}
            <button className={s.iconBtn} onClick={toggle} aria-label={isDark ? '라이트 모드' : '다크 모드'}>
              {isDark ? <IconSun size={20} stroke={1.8} /> : <IconMoon size={20} stroke={1.8} />}
            </button>
            {isLoggedIn ? (
              <>
                <div className={s.item}>
                  <button className={`${s.userBtn} ${drop === 'user' ? s.open : ''}`} aria-haspopup="true" aria-expanded={drop === 'user'}
                    onClick={() => setDrop(d => (d === 'user' ? null : 'user'))}>
                    <span className={s.avatar}><IconUser size={16} stroke={1.8} /></span>
                    <span className={s.userName}>{name}</span>
                    <span className={s.userType}>{isActiveBusiness(user) ? '사업자' : user?.role === 'admin' ? '관리자' : '개인'}</span>
                    <IconChevronDown className={`${s.chev} ${s.desktopOnly}`} size={15} stroke={2} />
                  </button>
                  {drop === 'user' && (
                    <DropList go={go} right groups={[{ items: [
                      { to: '/mypage', label: '마이페이지', Icon: IconUser },
                      { to: '/alerts', label: '가격 알림', Icon: IconBell },
                      ...(user?.role === 'admin' ? [{ to: '/admin', label: '관리자 페이지', Icon: IconShieldCheck }] : []),
                      { label: '로그아웃', Icon: IconLogout, onClick: () => { setDrop(null); logout() } },
                    ] }]} />
                  )}
                </div>
              </>
            ) : (
              <Link to="/login" className={s.loginBtn}>로그인</Link>
            )}
            <button className={`${s.iconBtn} ${s.ham}`} onClick={() => setPanel(p => !p)} aria-label="메뉴" aria-expanded={panel}>
              {panel ? <IconX size={22} stroke={1.8} /> : <IconMenu2 size={22} stroke={1.8} />}
            </button>
          </div>
        </div>
      </header>

      {panel && (
        <nav className={s.panel} aria-label="모바일 메뉴">
          <div className={s.panelSearch}><SearchBox onDone={() => setPanel(false)} /></div>
          <button className={s.pRow} onClick={() => go('/')}>홈</button>
          <button className={s.pRow} onClick={() => setAcc(a => (a === 'cat' ? null : 'cat'))} aria-expanded={acc === 'cat'}>
            카테고리<IconChevronDown size={18} style={{ transform: acc === 'cat' ? 'rotate(180deg)' : undefined }} />
          </button>
          {acc === 'cat' && (
            <div className={s.pSub}>
              {PRODUCT_CATEGORIES.map(g => (
                <div key={g.name}>
                  <h4>{g.name}</h4>
                  <div className={s.pChips}>
                    {g.items.map(it => <button key={it} onClick={() => go(`/products/${encodeURIComponent(it)}`)}>{it}</button>)}
                  </div>
                </div>
              ))}
            </div>
          )}
          <button className={s.pRow} onClick={() => go('/trend')}>트렌드</button>
          <button className={s.pRow} onClick={() => go('/compare')}>제품 비교</button>
          <button className={s.pRow} onClick={() => go(alertTo)}>가격 알림</button>
          {SERVICES.map(({ to, label }) => (
            <button key={to} className={s.pRow} onClick={() => go(to)}>{label}</button>
          ))}
          {business && BUSINESS.map(({ to, label }) => (
            <button key={to} className={s.pRow} onClick={() => go(to)}><span>{label}<span className={s.bizTag}>사업자</span></span></button>
          ))}
          <div className={s.pFoot}>
            {isLoggedIn ? (
              <>
                <button className={s.textBtn} onClick={() => go('/mypage')}>마이페이지</button>
                {user?.role === 'admin' && <button className={s.textBtn} onClick={() => go('/admin')}>관리자</button>}
                <button className={s.textBtn} onClick={() => { setPanel(false); logout() }}>로그아웃</button>
              </>
            ) : (
              <button className={s.loginBtn} onClick={() => go('/login')}>로그인</button>
            )}
          </div>
        </nav>
      )}
    </>
  )
}
