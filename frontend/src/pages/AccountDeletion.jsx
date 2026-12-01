import { Link } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import s from '../styles/Legal.module.css'
import { LEGAL } from '../legal/legalInfo'

// 계정 삭제 요청 안내 — Google Play '계정 삭제 요청' URL로 등록하는 페이지 (/account-deletion)
// 앱을 지운 사람도 웹에서 삭제 방법을 볼 수 있어야 해서 로그인 없이 열린다.
// 지워지는 항목은 backend/app/routers/auth.py 의 withdraw (_WITHDRAW_TABLES + ON DELETE CASCADE) 기준으로 적었다.
export default function AccountDeletion() {
  const { service, contactEmail } = LEGAL
  const mailto = `mailto:${contactEmail}?subject=${encodeURIComponent('[계정 삭제 요청]')}`
  return (
    <div className={s.page}>
      <Navbar />
      <div className={s.inner}>
        <h1 className={s.title}>계정 삭제 요청</h1>
        <p className={s.meta}>{service} 웹사이트 · 안드로이드 앱 (com.gajeonmusang.app)</p>

        <p>
          {service} 계정은 언제든지 직접 삭제할 수 있어요. 삭제하면 계정과 관련 정보가 바로 지워지고 되돌릴 수 없어요.
        </p>

        <h2>1. 앱에서 삭제하기</h2>
        <ol>
          <li>{service} 앱에서 로그인한 뒤 메뉴의 <b>마이페이지</b>로 들어가요.</li>
          <li>맨 아래 <b>회원 탈퇴</b>를 눌러요.</li>
          <li>이메일 회원은 비밀번호를 · 카카오 · 구글 로그인 회원은 '탈퇴'를 입력해요.</li>
          <li><b>탈퇴하기</b>를 누르면 바로 삭제돼요.</li>
        </ol>

        <h2>2. 웹에서 삭제하기</h2>
        <ol>
          <li>앱을 지웠다면 웹사이트에서 같은 계정으로 <Link to="/login">로그인</Link>해요.</li>
          <li><Link to="/mypage">마이페이지</Link> 맨 아래 <b>회원 탈퇴</b>를 눌러요.</li>
          <li>앱과 같은 방법으로 확인하면 바로 삭제돼요.</li>
        </ol>

        <h2>3. 로그인할 수 없을 때</h2>
        <p>
          비밀번호를 잊었다면 먼저 <Link to="/find-password">비밀번호 찾기</Link>로 다시 로그인할 수 있어요.
          그래도 어렵다면 가입한 이메일로 <a href={mailto}>{contactEmail}</a>에 제목을 '[계정 삭제 요청]'으로 보내 주세요.
          가입 방법(이메일 · 카카오 · 구글)을 함께 적어 주시면 본인 확인 후 지체 없이 삭제하고 결과를 답장으로 알려 드려요.
        </p>

        <h2>4. 삭제되는 정보</h2>
        <ul>
          <li>회원 정보: 이메일 · 닉네임 · 비밀번호(암호화된 값)</li>
          <li>개인 · 기업 회원 프로필 (기업 회원의 회사명 · 업종 · 담당자 연락처 포함)</li>
          <li>카카오 · 구글 로그인 연결 정보</li>
          <li>등록한 가격 알림과 푸시 알림 수신 정보</li>
          <li>발급된 비밀번호 재설정 링크</li>
        </ul>

        <h2>5. 삭제 후에도 보관되는 정보</h2>
        <ul>
          <li>유료 구독 결제 내역: 관계 법령에 따라 5년 보관해요. 회원 정보와의 연결은 끊고 결제 기록만 남겨요.</li>
          <li>서버 접속 기록: 3개월 보관 후 삭제해요.</li>
          <li>앱의 '최근 본 제품'은 휴대폰 안에만 저장돼 있어서 앱을 지우면 함께 지워져요.</li>
        </ul>
        <p>자세한 내용은 <Link to="/privacy">개인정보처리방침</Link>에서 볼 수 있어요.</p>

        <p className={s.links}>
          <Link to="/privacy">개인정보처리방침</Link>
          <Link to="/terms">이용약관</Link>
          <Link to="/">홈으로</Link>
        </p>
      </div>
    </div>
  )
}
