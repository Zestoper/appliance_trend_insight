import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { IconMenu2, IconMoon, IconSun, IconUser, IconX } from '@tabler/icons-react'
import { useAuth } from '../../context/AuthContext'
import { useTheme } from '../../context/ThemeContext'
import { isActiveBusiness } from '../../utils/role'
import s from '../../styles/HomeMain.module.css'

const MENU = [
  { to: '/', label: '홈', on: true },
  { to: '/trend', label: '트렌드' },
  { to: '/mypage', label: '가격 알림', needLogin: true },
  { to: '/compare', label: '제품 비교' },
]

export default function HomeHeader() {
  const navigate = useNavigate()
  const { isLoggedIn, user, logout } = useAuth()
  const { isDark, toggle } = useTheme()
  const [open, setOpen] = useState(false)
  const business = isActiveBusiness(user)
  const items = [
    ...MENU.map(m => ({ ...m, to: m.needLogin && !isLoggedIn ? '/login' : m.to })),
    ...(business ? [{ to: '/b2b', label: '비즈니스', biz: true }] : []),
  ]
  const name = user?.nickname || user?.company_name || user?.email?.split('@')[0]

  return (
    <header className={s.header}>
      <div className={`${s.wrap} ${s.nav}`}>
        <Link to="/" className={s.logo} aria-label="가전무쌍 홈">
          <span className={s.logoMark} aria-hidden="true">무</span>가전무쌍
        </Link>
        <nav className={s.menu} aria-label="주 메뉴">
          {items.map(m => (
            <Link key={m.label} to={m.to} className={m.on ? s.menuOn : undefined}>
              {m.label}{m.biz && <span className={s.bizTag}>사업자</span>}
            </Link>
          ))}
        </nav>
        <div className={s.right}>
          <button className={s.iconBtn} onClick={toggle} aria-label={isDark ? '라이트 모드' : '다크 모드'}>
            {isDark ? <IconSun size={20} stroke={1.8} /> : <IconMoon size={20} stroke={1.8} />}
          </button>
          {isLoggedIn ? (
            <>
              {user?.role === 'admin' && <Link to="/admin" className={s.adminBtn}>관리자</Link>}
              <button className={s.userBtn} onClick={() => navigate('/mypage')}>
                <span className={s.userAvatar}><IconUser size={17} stroke={1.8} /></span>
                <span className={s.userName}>{name}</span>
                <span className={s.userType}>{business ? '사업자' : '개인'}</span>
              </button>
              <button className={`${s.adminBtn}`} onClick={logout}>로그아웃</button>
            </>
          ) : (
            <Link to="/login" className={s.loginBtn}>로그인</Link>
          )}
          <button className={`${s.iconBtn} ${s.ham}`} onClick={() => setOpen(o => !o)} aria-label="메뉴" aria-expanded={open}>
            {open ? <IconX size={22} stroke={1.8} /> : <IconMenu2 size={22} stroke={1.8} />}
          </button>
        </div>
      </div>
      {open && (
        <nav className={s.mobilePanel} aria-label="모바일 메뉴">
          {items.map(m => <Link key={m.label} to={m.to} onClick={() => setOpen(false)}>{m.label}</Link>)}
          {isLoggedIn && <Link to="/mypage" onClick={() => setOpen(false)}>마이페이지</Link>}
          {isLoggedIn && <a href="#logout" onClick={e => { e.preventDefault(); logout(); setOpen(false) }}>로그아웃</a>}
        </nav>
      )}
    </header>
  )
}
