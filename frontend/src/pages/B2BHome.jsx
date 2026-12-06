import { useState, useEffect } from 'react'
import { LEGAL } from '../legal/legalInfo'
import { useNavigate } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import { useAuth } from '../context/AuthContext'
import s from '../styles/B2BHome.module.css'
import anim from '../styles/animations.module.css'
import { useInView } from '../hooks/useInView'
import { ArrowRight, Bell, Building2, ChartBar, CircleCheck, Hourglass, Lock, ShieldCheck, TrendingUp } from 'lucide-react'

const TYPING_PHRASES = [
  '에어컨 검색 관심도 분석 중',
  '냉장고 경쟁 제품 비교 중',
  '로봇청소기 실사용 후기 정리 중',
  '가전 카테고리 시장 데이터 수집 중',
]

function useTypingEffect(phrases) {
  const [displayed, setDisplayed] = useState('')
  const [phraseIdx, setPhraseIdx] = useState(0)
  const [charIdx, setCharIdx] = useState(0)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    const current = phrases[phraseIdx]
    const speed = deleting ? 38 : 75

    const timeout = setTimeout(() => {
      if (!deleting && charIdx === current.length) {
        setTimeout(() => setDeleting(true), 1800)
        return
      }
      if (deleting && charIdx === 0) {
        setDeleting(false)
        setPhraseIdx(i => (i + 1) % phrases.length)
        return
      }
      setDisplayed(current.slice(0, charIdx + (deleting ? -1 : 1)))
      setCharIdx(i => i + (deleting ? -1 : 1))
    }, speed)

    return () => clearTimeout(timeout)
  }, [charIdx, deleting, phraseIdx, phrases])

  return displayed
}

const FEATURES = [
  {
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="11" cy="11" r="8" />
        <line x1="21" y1="21" x2="16.65" y2="16.65" />
        <line x1="11" y1="8" x2="11" y2="14" />
        <line x1="8" y1="11" x2="14" y2="11" />
      </svg>
    ),
    title: '제품 심층 분석',
    desc: '뉴스·리뷰·DataLab·유튜브를 통합해 개별 제품의 시장 포지션과 경쟁사를 진단',
    path: '/products/냉장고',
    cta: '리포트 보기',
    color: 'var(--brand)',
    tags: ['시장 포지션', '경쟁사 진단', '리뷰 · 뉴스'],
  },
  {
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="12" cy="12" r="10" />
        <polyline points="12 6 12 12 16 14" />
      </svg>
    ),
    title: '구매 타이밍 분석',
    desc: '90일 검색 관심도 추이로 시장 수요가 고점/저점인 시점을 사전에 포착',
    path: '/timing',
    cta: '타이밍 확인',
    color: 'var(--verdict-good)',
    tags: ['90일 추이', '고점 · 저점', '수요 흐름'],
  },
  {
    icon: <ChartBar size={22} strokeWidth={1.8} />,
    title: '제품 검색 기반 시장 분석',
    desc: '제품명을 검색해 상품 하나를 고르면 제품 정보·비슷한 제품·경쟁 제품 장단점·검색량 추이·실사용 후기를 한 번에 보여줍니다',
    path: '/b2b/analysis',
    cta: '분석 시작',
    color: 'var(--brand)',
    tags: ['경쟁 제품 비교', '검색량 추이', '실사용 후기'],
  },
]

const WHY = [
  {
    icon: TrendingUp,
    title: '실제 데이터만 보여줍니다',
    desc: '예측값을 지어내지 않고 네이버 데이터랩 검색량과 다나와·에누리 가격처럼 실제로 수집한 데이터만 보여줍니다',
    tag: '데이터랩 · 실시간 가격',
    color: 'var(--brand)',
  },
  {
    icon: ShieldCheck,
    title: '지어내지 않는 AI 리포트',
    desc: '실제 리뷰·뉴스·블로그를 벡터 검색(RAG)으로 찾아 근거로 삼아 리포트를 작성합니다',
    tag: 'RAG · pgvector',
    color: 'var(--brand)',
  },
  {
    icon: Bell,
    title: '놓치지 않는 매입 타이밍',
    desc: '검색 관심도 추이에서 수요 고점과 저점을 포착해 매입 시점 판단을 돕습니다',
    tag: '90일 관심도 추이',
    color: 'var(--verdict-good)',
  },
  {
    icon: CircleCheck,
    title: '끊기지 않는 분석',
    desc: 'Groq 한도가 소진되면 Cerebras로 자동 전환해 리포트 생성이 멈추지 않습니다',
    tag: 'LLM 이중화',
    color: 'var(--verdict-best)',
  },
]

const STATS = [
  { value: '4개', label: '통합 데이터 소스' },
  { value: '20개+', label: '가전 카테고리' },
  { value: '실시간', label: '데이터 업데이트' },
  { value: 'AI', label: 'Groq · Cerebras 분석 엔진' },
]

function AccessGate({ user, navigate }) {
  if (!user) {
    return (
      <div className={s.gate}>
        <div className={s.gateIcon}>
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <rect x="3" y="11" width="18" height="11" rx="2" />
            <path d="M7 11V7a5 5 0 0 1 10 0v4" />
          </svg>
        </div>
        <p className={s.gateTitle}>B2B 전용 서비스입니다</p>
        <p className={s.gateDesc}>B2B 계정으로 로그인하면 모든 기능을 이용할 수 있어요</p>
        <div className={s.gateBtns}>
          <button className={s.gateBtnPrimary} onClick={() => navigate('/login')}>로그인</button>
          <button className={s.gateBtnSecondary} onClick={() => navigate('/signup')}>B2B 가입 신청</button>
        </div>
      </div>
    )
  }
  if (user.user_type !== 'b2b' && user.role !== 'admin') {
    return (
      <div className={s.gate}>
        <div className={s.gateIcon}><Building2 size="1em" /></div>
        <p className={s.gateTitle}>B2B 계정이 필요합니다</p>
        <p className={s.gateDesc}>현재 계정은 B2C 계정입니다. B2B 서비스를 이용하려면 별도 가입이 필요해요</p>
        <button className={s.gateBtnPrimary} onClick={() => navigate('/signup')}>B2B 가입 신청</button>
      </div>
    )
  }
  if (user.status === 'rejected') {
    return (
      <div className={s.gate}>
        <div className={s.gateIcon}><Building2 size="1em" /></div>
        <p className={s.gateTitle}>사업자 승인이 거절됐어요</p>
        <p className={s.gateDesc}>개인 기능은 계속 이용할 수 있어요. 문의: {LEGAL.contactEmail}</p>
      </div>
    )
  }
  if (user.status === 'pending') {
    return (
      <div className={s.gate}>
        <div className={s.gateIcon}><Hourglass size="1em" /></div>
        <p className={s.gateTitle}>승인 대기 중</p>
        <p className={s.gateDesc}>관리자 승인 후 모든 B2B 기능을 이용할 수 있어요. 보통 1~2 영업일이 소요됩니다. 그동안 개인 기능은 바로 쓸 수 있어요</p>
      </div>
    )
  }
  return null
}

const STEPS = [
  {
    num: '01',
    icon: (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <ellipse cx="12" cy="5" rx="9" ry="3" />
        <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" />
        <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
      </svg>
    ),
    title: '데이터 수집',
    desc: '다나와·에누리 가격과 뉴스·DataLab·유튜브 등에서 가전 시장 데이터를 실시간으로 수집합니다',
    color: 'var(--brand)',
  },
  {
    num: '02',
    icon: (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
      </svg>
    ),
    title: 'AI 분석',
    desc: 'Groq LLM이 수집된 데이터를 분석해 소비자 트렌드와 시장 기회를 자동으로 파악합니다',
    color: 'var(--brand)',
  },
  {
    num: '03',
    icon: (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <line x1="18" y1="20" x2="18" y2="10" />
        <line x1="12" y1="20" x2="12" y2="4" />
        <line x1="6" y1="20" x2="6" y2="14" />
        <line x1="2" y1="20" x2="22" y2="20" />
      </svg>
    ),
    title: '판단 근거 정리',
    desc: '경쟁 제품 장단점·검색량 추이·실사용 후기를 한 화면에 모아 매입·판매 판단의 근거로 쓸 수 있게 정리합니다',
    color: 'var(--verdict-good)',
  },
]

const DELAYS = [anim.delay0, anim.delay100, anim.delay200, anim.delay300, anim.delay300, anim.delay300]

export default function B2BHome() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const typingText = useTypingEffect(TYPING_PHRASES)

  const statsRef    = useInView({ threshold: 0.1 })
  const gateRef     = useInView({ threshold: 0.1 })
  const gridRef     = useInView({ threshold: 0.05 })
  const workflowRef = useInView({ threshold: 0.1 })
  const whyRef      = useInView({ threshold: 0.1 })

  const isB2BActive = (user?.user_type === 'b2b' && user?.status === 'active') || user?.role === 'admin'

  return (
    <div className={s.page}>
      <Navbar />

      <div className={s.scrollBody} data-scroll-container>

        {/* ── 히어로 ── */}
        <div className={s.hero}>
          <div className={s.blobWrap}>
            <div className={`${s.blob} ${s.blobIndigo}`} />
            <div className={`${s.blob} ${s.blobViolet}`} />
            <div className={`${s.blob} ${s.blobCyan}`} />
          </div>

          <div className={s.heroContent}>
            <span className={s.badge}>B2B 가전 시장 인사이트 플랫폼</span>
            <h1 className={s.headline}>
              가전 시장 데이터로
              <span className={s.gradientText}>비즈니스 인사이트를 얻으세요</span>
            </h1>
            <p className={s.subtitle}>
              지금 이 순간,&nbsp;
              <span className={s.typingText}>{typingText}</span>
            </p>
            {isB2BActive && (
              <div className={s.heroBtns}>
                <button className={s.btnPrimary} onClick={() => navigate('/products/냉장고')}>
                 제품 심층 분석 <ArrowRight size="1em" />
                </button>
                <button className={s.btnSecondary} onClick={() => navigate('/timing')}>
                  구매 타이밍 확인
                </button>
              </div>
            )}
          </div>
        </div>

        {/* ── 워크플로우 ── */}
        <div className={s.workflow}>
          <div className={s.workflowHeader}>
            <span className={s.workflowBadge}>어떻게 작동하나요</span>
            <h2 className={s.workflowTitle}>3단계로 시장 인사이트를 얻으세요</h2>
            <p className={s.workflowSub}>복잡한 데이터 수집과 분석을 AI가 자동으로 처리합니다</p>
          </div>
          <div className={s.workflowSteps} ref={workflowRef.ref}>
            {STEPS.map((step, i) => (
              <div key={step.num} className={s.stepWrap}>
                <div
                  className={`${s.workflowStep} ${anim.hidden} ${workflowRef.inView ? anim.visible : ''} ${DELAYS[i]}`}
                  style={{ '--step-color': step.color }}
                >
                  <div className={s.stepNumBadge}>{step.num}</div>
                  <div className={s.stepIconWrap}>{step.icon}</div>
                  <h3 className={s.stepTitle}>{step.title}</h3>
                  <p className={s.stepDesc}>{step.desc}</p>
                </div>
                {i < STEPS.length - 1 && (
                  <div className={s.stepArrow}>
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                      strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                      <line x1="5" y1="12" x2="19" y2="12" />
                      <polyline points="12 5 19 12 12 19" />
                    </svg>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* ── 기능 카드 ── */}
        <div className={s.featSection}>
          <div className={s.container}>

            <div
              ref={statsRef.ref}
              className={`${s.statsRow} ${anim.hidden} ${statsRef.inView ? anim.visible : ''}`}
            >
              {STATS.map(st => (
                <div key={st.label} className={s.statItem}>
                  <span className={s.statValue}>{st.value}</span>
                  <span className={s.statLabel}>{st.label}</span>
                </div>
              ))}
            </div>

            {!isB2BActive && (
              <div
                ref={gateRef.ref}
                className={`${anim.hidden} ${gateRef.inView ? anim.visible : ''}`}
              >
                <AccessGate user={user} navigate={navigate} />
              </div>
            )}

            <div className={s.featHeader}>
              <span className={s.workflowBadge}>핵심 기능</span>
              <h2 className={s.featHeading}>지금 바로 써볼 수 있는 분석 3가지</h2>
            </div>

            <div ref={gridRef.ref} className={s.featureGrid}>
              {FEATURES.map((f, i) => (
                <div
                  key={f.title}
                  className={`${s.featureCard} ${!isB2BActive ? s.featureCardLocked : ''} ${anim.hidden} ${gridRef.inView ? anim.visible : ''} ${DELAYS[i]}`}
                  style={{ '--card-color': f.color }}
                  onClick={() => isB2BActive && navigate(f.path)}
                >
                  <div className={s.featureAccent} />
                  <div className={s.featureIcon}>{f.icon}</div>
                  <h3 className={s.featureTitle}>{f.title}</h3>
                  <p className={s.featureDesc}>{f.desc}</p>
                  <div className={s.featureTags}>
                    {f.tags.map(tag => <span key={tag} className={s.featureTag}>{tag}</span>)}
                  </div>
                  {isB2BActive && (
                    <span className={s.featureCta}>{f.cta} <ArrowRight size="1em" /></span>
                  )}
                  {!isB2BActive && <span className={s.featureLock}><Lock size="1em" /></span>}
                </div>
              ))}
            </div>

          </div>
        </div>

        {/* ── 왜 가전무쌍인가 ── */}
        <div className={s.whySection}>
          <div className={s.whyInner}>
            <div className={s.featHeader}>
              <span className={s.workflowBadge}>왜 가전무쌍인가</span>
              <h2 className={s.featHeading}>감이 아니라 근거로 결정합니다</h2>
            </div>
            <div ref={whyRef.ref} className={s.whyGrid}>
              {WHY.map((w, i) => {
                const Icon = w.icon
                return (
                  <div
                    key={w.title}
                    className={`${s.whyCard} ${anim.hidden} ${whyRef.inView ? anim.visible : ''} ${DELAYS[i]}`}
                    style={{ '--card-color': w.color }}
                  >
                    <div className={s.whyIcon}><Icon size={22} strokeWidth={1.8} /></div>
                    <div className={s.whyBody}>
                      <div className={s.whyTop}>
                        <h3 className={s.whyTitle}>{w.title}</h3>
                        <span className={s.featureTag}>{w.tag}</span>
                      </div>
                      <p className={s.whyDesc}>{w.desc}</p>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>

      </div>
    </div>
  )
}
