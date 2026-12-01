import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import s from '../styles/Admin.module.css'
import { API_BASE, TIER_LABEL } from '../config'
import { ArrowLeft, ArrowRight, Ban, Building2, CircleCheck, CircleX, ClipboardList, Hourglass, Inbox, Lock, Mail, Phone, ShieldCheck } from 'lucide-react'

const API = API_BASE

function formatDate(str) {
  if (!str) return '—'
  const d = new Date(str)
  return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`
}

const STATUS_META = {
  pending:  { label: '대기 중', color: 'var(--warn)', bg: 'color-mix(in srgb, var(--warn) 12%, transparent)', border: 'color-mix(in srgb, var(--warn) 30%, transparent)', icon: Hourglass },
  active:   { label: '승인완료', color: 'var(--verdict-best)', bg: 'color-mix(in srgb, var(--verdict-best) 12%, transparent)', border: 'color-mix(in srgb, var(--verdict-best) 30%, transparent)', icon: CircleCheck },
  rejected: { label: '거절됨', color: 'var(--verdict-wait)', bg: 'color-mix(in srgb, var(--verdict-wait) 12%, transparent)', border: 'color-mix(in srgb, var(--verdict-wait) 30%, transparent)', icon: CircleX },
}

// 등급 부여 기간 (결제 없이 관리자가 정한다)
const TIER_PERIODS = [
  { days: '', label: '기간 없음' },
  { days: 30, label: '30일' },
  { days: 90, label: '90일' },
  { days: 365, label: '1년' },
]

const TABS = [
  { key: 'all', label: '전체' },
  { key: 'pending', label: '대기 중' },
  { key: 'active', label: '승인완료' },
  { key: 'rejected', label: '거절됨' },
]

export default function Admin() {
  const { user, token } = useAuth()
  const navigate = useNavigate()

  const [tab, setTab] = useState('all')
  const [users, setUsers] = useState([])
  const [counts, setCounts] = useState({ pending: 0, active: 0, rejected: 0, total: 0 })
  const [loading, setLoading] = useState(true)
  const [toast, setToast] = useState(null)
  const [busy, setBusy] = useState({})
  const [tierDraft, setTierDraft] = useState({})

  const isAdmin = user?.role === 'admin'

  const showToast = useCallback((msg, type = 'success') => {
    setToast({ msg, type })
    setTimeout(() => setToast(null), 2800)
  }, [])

  const fetchUsers = useCallback(async (statusFilter) => {
    setLoading(true)
    try {
      const res = await fetch(`${API}/api/admin/b2b-users?status=${statusFilter}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!res.ok) throw new Error()
      const data = await res.json()
      setUsers(data.users || [])
      if (data.counts) setCounts(data.counts)
    } catch {
      showToast('목록을 불러오지 못했습니다', 'error')
    } finally {
      setLoading(false)
    }
  }, [token, showToast])

  useEffect(() => {
    if (isAdmin) fetchUsers(tab)
  }, [isAdmin, tab, fetchUsers])

  async function handleAction(userId, action) {
    setBusy(prev => ({ ...prev, [userId]: true }))
    try {
      const res = await fetch(`${API}/api/admin/users/${userId}/${action}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!res.ok) throw new Error()
      const labels = { approve: '승인 완료', reject: '거절 완료' }
      showToast(labels[action] || '처리 완료')
      fetchUsers(tab)
    } catch {
      showToast('처리 중 오류가 발생했습니다', 'error')
    } finally {
      // 성공해도 목록에 그대로 남는 탭(전체 등)에서는 버튼이 '처리중…'에 멈춰 있었다 → 항상 풀어준다
      setBusy(prev => ({ ...prev, [userId]: false }))
    }
  }

  async function handleTier(u) {
    const draft = tierDraft[u.user_id] || {}
    const tier = draft.tier ?? u.tier ?? 'free'
    const days = draft.days ? Number(draft.days) : null
    setBusy(prev => ({ ...prev, [u.user_id]: true }))
    try {
      const res = await fetch(`${API}/api/admin/users/${u.user_id}/tier`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ tier, days }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.detail)
      showToast(`${TIER_LABEL[tier]} 등급으로 바꿨어요`)
      setTierDraft(prev => ({ ...prev, [u.user_id]: undefined }))
      fetchUsers(tab)
    } catch (e) {
      showToast(e.message || '등급을 바꾸지 못했습니다', 'error')
    } finally {
      setBusy(prev => ({ ...prev, [u.user_id]: false }))
    }
  }

  if (!user) {
    return (
      <div className={s.denied}>
        <div className={s.deniedIcon}><Lock size="1em" /></div>
        <h1 className={s.deniedTitle}>로그인이 필요합니다</h1>
        <p className={s.deniedSub}>관리자 계정으로 로그인해주세요</p>
        <button className={s.deniedBtn} onClick={() => navigate('/login')}>로그인 <ArrowRight size="1em" /></button>
      </div>
    )
  }
  if (!isAdmin) {
    return (
      <div className={s.denied}>
        <div className={s.deniedIcon}><Ban size="1em" /></div>
        <h1 className={s.deniedTitle}>접근 권한이 없습니다</h1>
        <p className={s.deniedSub}>관리자 계정만 접근할 수 있습니다</p>
        <button className={s.deniedBtn} onClick={() => navigate('/')}>홈으로 <ArrowRight size="1em" /></button>
      </div>
    )
  }

  const filtered = tab === 'all' ? users : users.filter(u => u.status === tab)

  return (
    <div className={s.page}>

      {/* 헤더 */}
      <div className={s.header}>
        <div className={s.titleGroup}>
          <span className={s.badge}><ShieldCheck size="1em" /> Admin</span>
          <h1 className={s.title}>B2B 사업자 관리</h1>
          <p className={s.sub}>사업자 계정 승인 · 거절과 이용 등급을 관리하세요</p>
        </div>
        <button className={s.homeBtn} onClick={() => navigate('/')}><ArrowLeft size="1em" /> 홈으로</button>
      </div>

      {/* 통계 카드 */}
      <div className={s.statsRow}>
        {[
          { label: '전체',    value: counts.total,    icon: ClipboardList, color: 'var(--brand)' },
          { label: '대기 중', value: counts.pending,  icon: Hourglass, color: 'var(--warn)' },
          { label: '승인완료',value: counts.active,   icon: CircleCheck, color: 'var(--verdict-best)' },
          { label: '거절됨',  value: counts.rejected, icon: CircleX, color: 'var(--verdict-wait)' },
        ].map(stat => (
          <div key={stat.label} className={s.statCard}>
            <span className={s.statIcon}><stat.icon size="1em" /></span>
            <span className={s.statValue} style={{ color: stat.color }}>{stat.value}</span>
            <span className={s.statLabel}>{stat.label}</span>
          </div>
        ))}
      </div>

      {/* 탭 */}
      <div className={s.tabs}>
        {TABS.map(t => (
          <button
            key={t.key}
            className={`${s.tabBtn} ${tab === t.key ? s.tabBtnActive : ''}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
            {t.key === 'pending' && counts.pending > 0 && (
              <span className={s.tabBadge}>{counts.pending}</span>
            )}
          </button>
        ))}
      </div>

      {/* 로딩 */}
      {loading && (
        <div className={s.loading}>
          <div className={s.spinner} />
          <span>불러오는 중...</span>
        </div>
      )}

      {/* 빈 상태 */}
      {!loading && filtered.length === 0 && (
        <div className={s.empty}>
          <div className={s.emptyIcon}>{tab === 'pending' ? <CircleCheck size="1em" /> : <Inbox size="1em" />}</div>
          <p className={s.emptyText}>
            {tab === 'pending' ? '대기 중인 요청이 없어요' : '해당하는 사업자가 없어요'}
          </p>
          <p className={s.emptySub}>
            {tab === 'pending' ? '모든 가입 신청이 처리됐습니다' : '다른 탭을 확인해보세요'}
          </p>
        </div>
      )}

      {/* 유저 카드 목록 */}
      {!loading && filtered.length > 0 && (
        <div className={s.list}>
          {filtered.map(u => {
            const meta = STATUS_META[u.status] || STATUS_META.pending
            return (
              <div key={u.user_id} className={s.card}>
                <div className={s.cardAvatar}><Building2 size="1em" /></div>

                <div className={s.cardBody}>
                  <div className={s.cardTop}>
                    <span className={s.companyName}>{u.company_name || '(미입력)'}</span>
                    {u.business_type && (
                      <span className={s.businessType}>{u.business_type}</span>
                    )}
                    <span
                      className={s.statusBadge}
                      style={{ color: meta.color, background: meta.bg, border: `1px solid ${meta.border}` }}
                    >
                      {meta.icon && <meta.icon size="1em" />} {meta.label}
                    </span>
                  </div>
                  <div className={s.cardMeta}>
                    <span className={s.metaItem}>
                      <span className={s.metaIcon}><Mail size="1em" /></span>{u.email}
                    </span>
                    {u.contact_phone && (
                      <span className={s.metaItem}>
                        <span className={s.metaIcon}><Phone size="1em" /></span>{u.contact_phone}
                      </span>
                    )}
                  </div>
                  {/* 이용 등급: 결제 없이 관리자가 부여 (승인된 사업자만) */}
                  {u.status === 'active' && (
                    <div className={s.tierRow}>
                      <span className={s.tierNow}>
                        현재 {TIER_LABEL[u.tier || 'free']}
                        {u.tier && u.tier !== 'free' && (u.tier_expires_at ? ` · ${formatDate(u.tier_expires_at)}까지` : ' · 기간 없음')}
                      </span>
                      <select
                        className={s.tierSelect}
                        aria-label="등급"
                        value={tierDraft[u.user_id]?.tier ?? u.tier ?? 'free'}
                        onChange={e => setTierDraft(prev => ({ ...prev, [u.user_id]: { ...prev[u.user_id], tier: e.target.value } }))}
                      >
                        {Object.entries(TIER_LABEL).map(([key, label]) => (
                          <option key={key} value={key}>{label}</option>
                        ))}
                      </select>
                      <select
                        className={s.tierSelect}
                        aria-label="기간"
                        value={tierDraft[u.user_id]?.days ?? ''}
                        onChange={e => setTierDraft(prev => ({ ...prev, [u.user_id]: { ...prev[u.user_id], days: e.target.value } }))}
                      >
                        {TIER_PERIODS.map(p => <option key={p.label} value={p.days}>{p.label}</option>)}
                      </select>
                      <button
                        className={s.tierBtn}
                        disabled={!!busy[u.user_id]}
                        onClick={() => handleTier(u)}
                      >
                        등급 적용
                      </button>
                    </div>
                  )}
                </div>

                <span className={s.cardDate}>{formatDate(u.created_at)}</span>

                <div className={s.actions}>
                  {u.status === 'pending' && (
                    <>
                      <button
                        className={s.approveBtn}
                        disabled={!!busy[u.user_id]}
                        onClick={() => handleAction(u.user_id, 'approve')}
                      >
                        {busy[u.user_id] ? '처리중…' : '승인'}
                      </button>
                      <button
                        className={s.rejectBtn}
                        disabled={!!busy[u.user_id]}
                        onClick={() => handleAction(u.user_id, 'reject')}
                      >
                        거절
                      </button>
                    </>
                  )}
                  {/* 관리자 본인 계정은 승인 취소 버튼을 숨긴다 (실수로 누르면 본인 B2B 이용이 막힘) */}
                  {u.status === 'active' && u.email === user?.email && (
                    <span className={s.metaIcon}>내 계정</span>
                  )}
                  {u.status === 'active' && u.email !== user?.email && (
                    <button
                      className={s.rejectBtn}
                      disabled={!!busy[u.user_id]}
                      onClick={() => handleAction(u.user_id, 'reject')}
                    >
                      {busy[u.user_id] ? '처리중…' : '승인 취소'}
                    </button>
                  )}
                  {u.status === 'rejected' && (
                    <button
                      className={s.approveBtn}
                      disabled={!!busy[u.user_id]}
                      onClick={() => handleAction(u.user_id, 'approve')}
                    >
                      {busy[u.user_id] ? '처리중…' : '재승인'}
                    </button>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* 토스트 */}
      {toast && (
        <div className={`${s.toast} ${toast.type === 'error' ? s.toastError : s.toastSuccess}`}>
          {toast.msg}
        </div>
      )}
    </div>
  )
}
