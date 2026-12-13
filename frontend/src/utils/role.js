// 사업자 회원(승인 완료)만 비즈니스 메뉴를 본다 — Navbar의 기존 조건과 같다
export function isActiveBusiness(user) {
  return user?.user_type === 'b2b' && (user.status ?? 'active') === 'active'
}
