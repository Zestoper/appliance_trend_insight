import { Link } from 'react-router-dom'
import Navbar from '../components/common/Navbar'
import s from '../styles/Legal.module.css'
import { LEGAL } from '../legal/legalInfo'

// 이용약관 — 웹과 안드로이드 앱이 같은 주소(/terms)를 쓴다
export default function Terms() {
  const { service, operator, contactEmail, effectiveDate } = LEGAL
  return (
    <div className={s.page}>
      <Navbar />
      <div className={s.inner}>
        <h1 className={s.title}>이용약관</h1>
        <p className={s.meta}>시행일 {effectiveDate}</p>

        <h2>제1조 (목적)</h2>
        <p>
          이 약관은 {operator}(이하 '운영자')가 제공하는 {service} 웹사이트와 안드로이드 앱(이하 '서비스')의
          이용 조건과 절차 · 운영자와 이용자의 권리 · 의무를 정합니다.
        </p>

        <h2>제2조 (서비스 내용)</h2>
        <ul>
          <li>가전제품 가격 비교 · 가격 추이 · 구매 시점 분석</li>
          <li>트렌드 · 뉴스 · 리뷰 정보 제공과 AI 분석</li>
          <li>가격 알림</li>
        </ul>

        <h2>제3조 (회원가입과 탈퇴)</h2>
        <ol>
          <li>이용자는 이메일 또는 카카오 · 구글 계정으로 가입할 수 있으며 만 14세 이상이어야 합니다.</li>
          <li>회원은 언제든지 웹 마이페이지 또는 앱 설정에서 탈퇴할 수 있으며 탈퇴하면 회원 정보는 개인정보처리방침에 따라 삭제됩니다.</li>
        </ol>

        <h2>제4조 (정보의 정확성)</h2>
        <p>
          서비스가 보여주는 가격 · 순위 · 분석은 외부 쇼핑몰과 공개 자료를 자동으로 모은 것으로 실제 판매 가격 · 재고와
          다를 수 있습니다. AI 분석은 참고용이며 구매 결정은 이용자의 판단에 따릅니다. 실제 구매는 해당 판매처에서 이루어지며
          운영자는 판매 당사자가 아닙니다.
        </p>

        <h2>제5조 (이용 요금)</h2>
        <p>서비스는 무료이며 유료 결제를 받지 않습니다.</p>

        <h2>제6조 (이용자의 의무)</h2>
        <ul>
          <li>다른 사람의 정보를 도용하거나 거짓 정보로 가입하지 않습니다.</li>
          <li>서비스를 자동화 도구로 과도하게 호출하거나 운영을 방해하지 않습니다.</li>
          <li>서비스의 정보를 운영자 동의 없이 상업적으로 다시 배포하지 않습니다.</li>
        </ul>

        <h2>제7조 (서비스 변경과 중단)</h2>
        <p>
          운영자는 서비스 개선 · 점검 · 외부 자료 제공처의 사정 등으로 서비스 일부를 바꾸거나 잠시 중단할 수 있으며
          가능한 경우 미리 알립니다.
        </p>

        <h2>제8조 (책임의 한계)</h2>
        <p>
          운영자는 천재지변 · 외부 서비스 장애 등 운영자가 통제할 수 없는 사유로 생긴 손해와 이용자의 귀책 사유로 생긴
          손해에 대해 책임지지 않습니다. 단 운영자의 고의 또는 중대한 과실이 있는 경우는 예외로 합니다.
        </p>

        <h2>제9조 (약관의 변경)</h2>
        <p>약관이 바뀌면 시행 7일 전부터 서비스에 공지합니다. 이용자에게 불리한 변경은 30일 전부터 공지합니다.</p>

        <h2>제10조 (문의와 분쟁 해결)</h2>
        <p>
          문의는 <a href={`mailto:${contactEmail}`}>{contactEmail}</a>로 받습니다.
          이 약관과 관련된 분쟁은 대한민국 법률에 따릅니다.
        </p>

        <p className={s.links}>
          <Link to="/privacy">개인정보처리방침</Link>
          <Link to="/">홈으로</Link>
        </p>
      </div>
    </div>
  )
}
