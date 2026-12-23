# 가전무쌍 — 가전 구매 타이밍 · 비교 서비스
가전을 사려는 사람이 **무엇을 언제 살지** 정하도록 제품 상세 · 비교 · 구매 타이밍 · 추천 · 가격 알림을 제공합니다.

## 화면 미리보기
![가전무쌍 화면 미리보기](docs/demo.gif)

> 메인 → 냉장고 카테고리 → 제품 상세(검색 관심도 추이 · 최신 뉴스) · 배포된 실제 사이트에서 녹화

**서비스**: https://gajeon.junyoungp.dev
> 백엔드는 Render 무료 플랜이라 처음 접속 시 서버가 깨어나는 데 최대 1분 정도 걸립니다.

---

## 배포

| 구분 | URL | 플랫폼 |
|------|-----|--------|
| **서비스 (Frontend)** | https://gajeon.junyoungp.dev | Vercel |
| **Backend** | FastAPI (Python 런타임) | Render |
| **DB** | PostgreSQL + pgvector | Supabase (서울 리전) |

### Backend 배포 (Render)

Render Web Service · Python 런타임 · Root Directory `backend` · 시작 명령 `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
`.env`에 정의된 환경 변수는 Render 대시보드의 Environment에 동일하게 등록합니다.
무료 인스턴스(512MB)라 시작할 때 `mallopt`로 메모리 영역 수를 제한하고 무거운 요청은 동시에 2개까지만 처리합니다.

### Frontend 배포 (Vercel)

`frontend/vercel.json`의 SPA 라우팅 설정을 사용하며, 빌드된 백엔드 URL을 `VITE_API_BASE` 환경 변수로 주입합니다.

```env
# frontend/.env.production
VITE_API_BASE=https://your-backend-name.onrender.com
```

---

## 주요 기능

### 소비자 기능
| 화면 | 내용 |
|---|---|
| 제품 상세 | 최저가 · 한 달 전기료 · 세부 사양 · 비슷한 제품 · AI 장단점 요약 · 실사용 후기 · 검색 관심도 · 뉴스 |
| 제품 비교 | 최대 3개를 나란히 비교 · 앞의 두 제품은 AI가 후기로 장단점 비교 (로그인) |
| 조달청 등록 제품 | 조달청 나라장터쇼핑몰에 등록된 가전을 사진 · 규격 · 공공기관 계약 가격과 함께 보기 |
| 품목 가격 흐름 · 5년 비용 | 통계청 품목별 물가지수로 살 때를 보고 가격에 전기료를 더해 비교 |
| 구매 타이밍 · 트렌드 · AI 추천 | 가격 흐름과 검색량으로 살 때와 제품을 고르는 데 도움 |
| 가격 알림 | 목표가 도달 · 30일 최저가 갱신 |
| AI 상담 채팅 | 실제 가격 이력으로 답변 · 리포트는 RAG(pgvector) 문서를 함께 참고 |

**비슷한 제품을 고르는 기준** — 같은 품목에서 가격이 절반~2배 안이고 크기(L · kg · 인치 · 평) 차이가 20% 이내인 상품만 보여줍니다. 종류(양문형 · 김치냉장고 등)가 같은 제품을 먼저 고릅니다. 조건에 맞는 제품이 적으면 다른 제품으로 채우지 않습니다.

### 조달청 제품을 따로 보여주는 이유
다나와 · 에누리가 서버 접속을 막은 뒤 새 제품과 사진을 받을 곳이 없어졌습니다. 우회하지 않고 이용이 허락된 공공데이터를 찾아 조달청 나라장터쇼핑몰 등록 정보를 쓰기로 했습니다.
- 이 가격은 **공공기관이 계약으로 사는 단가**입니다. 판매처 최저가와 기준이 달라 목록을 탭으로 나누고 가격 이력 · 가격 알림에는 넣지 않습니다. 비교 화면에 두 종류가 섞이면 어느 쪽이 싼지 표시하지 않습니다
- 업소용 냉장고 · 산업용 제습기 · 설치 부품처럼 집에서 쓰지 않는 제품과 브랜드를 알 수 없는 제품은 뺍니다
- 모르는 값은 비워 둡니다. 효율등급은 조달청 인증 정보에 없으면 에너지공단 자료에서 같은 모델을 찾습니다

### 사업자(B2B) 화면을 닫은 이유
처음에는 사업자용 시장 분석 서비스로 시작했습니다. 하지만 사업자에게 필요한 판매량 · 도매가 데이터를 구할 수 없었고 가진 데이터(가격 · 검색량 · 후기)는 가전을 사려는 사람에게 더 쓸모 있었습니다. 그래서 비슷한 제품과 비교 기능을 제품 상세로 옮기고 사업자 화면을 닫았습니다.

### 예측과 매입 판단을 화면에서 뺀 이유
처음에는 AI 매입 판단과 22주 수요 예측을 보여줬습니다. 하지만 틀린 예측이 매입 판단을 그르칠 수 있어 **실제로 수집한 데이터만 보여주는 것**을 원칙으로 바꿨습니다.
예측 모델은 서버에 남겨 두고 관리자용 백테스트로 정확도를 확인합니다.

- 후보: Holt-Winters · 최근값 유지 · 최근 4주 평균 · '최근 수준 + 작년 같은 시기 변화'를 30~100% 반영하는 방식
- 품목마다 과거 4개 시점에서 8주를 가리고 맞혀본 오차(MAPE)가 가장 작은 모델을 매일 새벽 고릅니다
  (예: 에어컨 · 제습기는 계절 반영형 · 세탁기 · TV는 최근값 유지)
- Holt-Winters는 순수 파이썬으로 구현 — 처음엔 Prophet을 썼으나 Render 무료 인스턴스(512MB)에서 메모리 초과로 서버가 재시작되어 교체
- 날씨를 1주 앞 예측에 넣으면 오차가 줄어드는지 비교하는 관리자 백테스트(`/api/admin/backtest-weather`)도 있습니다

### 소셜 로그인
- 카카오 · 구글 계정으로 바로 가입 · 로그인 (`/api/auth/{kakao|google}/login`)
- 인증된 같은 이메일의 기존 계정은 자동 연결
- 로그인 상태값(state)을 서명해 10분 안에만 유효하게 처리하고 발급한 토큰은 주소 뒤 `#token=`으로 넘겨 서버 로그에 남지 않게 함

### 지원 카테고리
에어컨 · 냉장고 · 세탁기 · 건조기 · TV · 선풍기 · 공기청정기 · 제습기 · 가습기 · 로봇청소기 · 식기세척기 · 에어프라이어 · 전기밥솥

---

## 기술 스택

| 영역 | 기술 |
|------|------|
| Frontend | React 18, Vite, React Router |
| Backend | FastAPI, Python 3.11 |
| 인증 | JWT · 카카오/구글 OAuth2 소셜 로그인 |
| DB / 캐시 | PostgreSQL + pgvector (Supabase) |
| AI / LLM | Groq (openai/gpt-oss-120b → openai/gpt-oss-20b), Cerebras (gpt-oss-120b) |
| 임베딩 | Gemini 임베딩(768차원) → HuggingFace all-MiniLM-L6-v2(384차원) → 키워드 검색 폴백 |
| 예측 모델 (관리자용) | Holt-Winters · 계절 반영형 등 후보 중 품목별 백테스트로 선택 (순수 파이썬) |
| 외부 데이터 | 네이버 DataLab · 쇼핑 · 검색, 다나와, 에누리, 기상청 ASOS, 에어코리아, 한국소비자원, 에너지공단 KEMCO, 조달청 나라장터쇼핑몰, 통계청 KOSIS |
| 배포 · 자동화 | Render (Backend), Vercel (Frontend), GitHub Actions (매일 새벽 수집 · PR마다 자동 검사) |
| 테스트 | pytest (백엔드) |

---

## 프로젝트 구조

```
├── .github/workflows/
│   ├── ci.yml                    # PR마다 백엔드 테스트와 프런트 빌드
│   └── daily-collect.yml         # 매일 03:23 KST 서버를 깨우고 수집이 끝날 때까지 유지
├── backend/
│   ├── app/
│   │   ├── routers/
│   │   │   ├── analysis.py / insights.py / naver.py  # 제품 분석 · 트렌드 · 상품 검색
│   │   │   ├── product_info.py          # 세부 사양 · 비슷한 제품 · 한 달 전기료
│   │   │   ├── public_products.py       # 조달청 등록 제품 목록
│   │   │   ├── admin.py                 # 예측 백테스트 (관리자용)
│   │   │   ├── auth.py / oauth.py / user.py / home.py
│   │   ├── services/
│   │   │   ├── llm.py               # Groq → Cerebras 폴백 호출
│   │   │   ├── product_match.py / product_price.py / similar_products.py  # 품목 판별 · 가격 계산 · 비슷한 제품
│   │   │   ├── forecast_models.py / forecast_backtest.py  # 예측 후보 모델 · 품목별 백테스트
│   │   │   ├── public_data.py       # 공공데이터 수집 + 하루 1회 갱신
│   │   │   ├── g2b_shop.py          # 조달청 제품 받기 · 집에서 쓰는 제품만 고르기 · 검색
│   │   │   ├── public_insights.py   # 날씨 상관 · 안전사고 TOP 3 · 월 전기료 계산
│   │   │   ├── price_service.py     # 매일 가격 수집 (메모리 300MB 넘으면 중단)
│   │   │   ├── danawa_search.py / tracking.py / naver_cache.py
│   │   ├── rag_service.py           # pgvector RAG
│   │   └── main.py
│   └── scripts/
│       ├── refresh_ext_data.py      # 공공데이터 수동 수집 (선택)
│       └── seed_rag_local.py        # RAG 문서 로컬 시딩
└── frontend/src/pages/
    ├── Home.jsx / ProductList.jsx / Compare.jsx / Recommend.jsx / Timing.jsx / Trend.jsx / ProductReport.jsx / Chat.jsx
    └── MyPage.jsx / Alerts.jsx / Login.jsx …
```

---

## 환경 변수 설정

### Backend (.env)

```env
# 네이버 API
NAVER_CLIENT_ID=
NAVER_CLIENT_SECRET=

# YouTube
YOUTUBE_API_KEY=

# LLM
GROQ_API_KEY=
CEREBRAS_API_KEY=

# PostgreSQL (Supabase)
DB_HOST=
DB_PORT=5432
DB_USER=postgres
DB_PASSWORD=
DB_NAME=postgres
DATABASE_URL=

# 공공데이터 (data.go.kr 통합 키)
# 필요 서비스: 기상청 ASOS / 에어코리아 / 에너지공단 효율등급 / 소비자원 위해정보
PUBLIC_DATA_API_KEY=

# 통계청 KOSIS (kosis.kr)
KOSIS_API_KEY=

# 조달청 나라장터쇼핑몰 품목정보 서비스 (data.go.kr 15129471 · 활용신청한 계정의 일반 인증키)
G2B_API_KEY=

# 다나와 · 에누리 상품 가격 가져오기 (기본 off · 허락을 받은 경우에만 on)
LIVE_PRICE_FETCH=off

# RAG 임베딩 (Gemini 우선 → 막히면 HuggingFace)
GEMINI_API_KEY=
HUGGINGFACE_API_KEY=

# RAG 활성화 여부
ENABLE_RAG=true

# JWT
JWT_SECRET=

# 소셜 로그인 (선택 — 비워두면 해당 버튼만 비활성화)
#   콜백 주소는 {BACKEND_URL}/api/auth/{kakao|google}/callback 로 서버가 만든다
#   → 카카오 · 구글 콘솔의 Redirect URI 에 이 주소를 등록
BACKEND_URL=http://localhost:8000
FRONTEND_URL=http://localhost:5173
KAKAO_REST_API_KEY=
KAKAO_CLIENT_SECRET=          # 카카오 콘솔에서 Client Secret 을 켰을 때만
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

# 이메일 (Gmail SMTP)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
```

---

## 로컬 실행

### Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### 테스트
DB나 API 키 없이 실행됩니다. PR을 올리면 GitHub Actions가 자동으로 실행합니다.
```bash
cd backend
pip install pytest
python -m pytest tests -q
```

> **데이터 수집**: 별도 스크립트 없이 서버가 매일 자동으로 수집합니다. 수집 대상 · 기간 · 주기는 아래 [데이터 수집](#데이터-수집-기간--주기)을 참고하세요.

---

## 데이터 수집 (기간 · 주기)

### 수집 기간

| 데이터 | 출처 | 수집 기간 | 쓰이는 곳 |
|---|---|---|---|
| 검색량 추이 (주간) | 네이버 데이터랩 검색어 트렌드 | 최근 **4년** (주 단위 · 52주 계절성 학습) | 예측 모델 백테스트 (관리자용) |
| 쇼핑 클릭 추이 (월간) | 네이버 데이터랩 쇼핑인사이트 | 최근 **730일** (월 단위) | 판매 흐름 분석 (서버 계산 · 화면에는 안 씀) |
| 검색량 추이 (일간) | 네이버 데이터랩 검색어 트렌드 | 최근 **30일** (일 단위) | 트렌드 TOP10 · 제품 리포트 · 구매 타이밍 관심도 |
| 제품 가격 이력 | 다나와 가격 이력 + 매일 자체 수집 | 다나와 최대 **24개월** / 화면은 최근 **30일** | 구매 타이밍 · 출시가 대비 할인율 |
| 카테고리 가격 통계 | 다나와 검색 (매일 자체 수집) | 수집 시작일부터 누적 | 품목 안 가격 위치 · 품목 가격 흐름 답변 |
| 기온 · 습도 | 기상청 ASOS | 최근 **730일** | 날씨와 검색량 분석 (서버 계산 · 화면에는 안 씀) |
| 미세먼지 PM2.5 · PM10 | 에어코리아 | 최근 **90일** | 미세먼지와 검색량 분석 (서버 계산 · 화면에는 안 씀) |
| 품목별 소비자물가지수 | 통계청(국가데이터처) KOSIS | 최근 **25개월** | 제품 상세 · 구매 타이밍 · 메인의 품목 가격 흐름 · AI 상담 |
| 위해 피해 접수 | 한국소비자원 | 최근 최대 3,000건을 품목 12개로 나눔 | 안전사고 접수 TOP 3 (서버 계산 · 화면에는 안 씀) |
| 조달청 등록 제품 | 조달청 나라장터쇼핑몰 | 최근 **4년** 등록분 중 지금 계약 중인 것 (1년씩 나눠 조회) | 제품 목록 · 상세 · 비교의 조달청 탭 |
| 에너지효율 등급 | 한국에너지공단 | 카테고리 7개 모델별 등급 · 월간 소비전력량 | 효율 등급 · 한 달 전기료 |

### 수집 주기

| 주기 | 무엇을 | 방식 |
|---|---|---|
| **매일 1회** (새벽 3:23 KST) | 카테고리 24개 가격 통계 + 관련도 상위 5개 + **출시가 가장 최근인 3개** 가격 / 추적 제품(최근 7일 안에 조회됐거나 최신 제품 · 최대 150개) 가격 / 데이터랩 일간 검색량 | GitHub Actions가 서버를 깨우고 수집이 끝날 때까지 유지 (`.github/workflows/daily-collect.yml`) |
| **매일 1회** (가격 수집 2분 뒤) | 기상청 · 에어코리아 · KOSIS · 소비자원 · 에너지공단 · 조달청 | 서버 백그라운드 작업 |
| **볼 때마다** | 제품 목록 · 검색 · 비교 (다나와 실시간, 같은 검색어 30분 캐시) / 트렌드 TOP10 (30분 캐시) / 구매 타이밍 현재가 / 제품 상세의 뉴스 · 유튜브 · 리뷰 | 요청 시 수집 |

> 상품 가격은 2026년 12월 22일에 마지막으로 가져온 값입니다. 다나와 · 에누리가 서버 접속을 막아 요청을 꺼 두었고(`LIVE_PRICE_FETCH`) 화면마다 기준일을 표시합니다.

- 20시간 안에 이미 수집했으면 다시 돌지 않습니다 (서버가 하루에 여러 번 깨어나도 1회)
- Render 무료 서버(512MB) 보호: 수집 중 메모리가 300MB를 넘으면 멈추고 다음 기동 때 다시 수집
- 실사용자가 없어도 카테고리별 최신 제품 가격 이력이 매일 쌓입니다

---

## 공공데이터 활용 상세

`backend/app/services/public_insights.py`

> 지금 화면에 보이는 것은 제품 상세의 **한 달 전기료**입니다. 날씨 · 안전사고 분석은 서버에서 계산하지만 화면에서는 뺐습니다.

### 1. 날씨 · 미세먼지와 검색량
- 일별 날씨를 검색량 주(週)에 맞춰 주 평균으로 묶고 최근 104주의 상관계수와 회귀 기울기를 계산합니다
- 제품 라인 검색량은 신제품 · 광고로 튀어서 날씨와 관계가 흐려지므로 **품목('에어컨') 검색량** 기준으로 계산합니다
- 지난주 날씨를 작년 같은 주와 비교합니다

| 품목 | 비교 변수 |
|---|---|
| 에어컨 · 선풍기 | 기온 |
| 제습기 · 가습기 | 습도 |
| 공기청정기 | 초미세먼지(PM2.5) |

### 2. 안전사고 접수 TOP 3
- 소비자원 위해정보를 한 번에 여러 페이지 받아 품목별로 나눕니다
- 원인 → 증상 → 다친 부위 순으로 '해당없음' 같은 값을 뺀 의미 있는 값이 3건 이상인 항목을 씁니다 (없으면 비워 둠)

### 3. 한 달 전기료
- 에너지공단 모델별 자료에서 월간 소비전력량(kWh)을 읽어 한전 주택용 2단계 요금(kWh당 214.6원)을 곱합니다 · 기본요금과 세금 제외
- 제습기는 에너지공단이 주는 월간 에너지비용을 그대로 씁니다
- 정부 API가 느려서 사용자 요청 중이 아니라 새벽 수집 때 미리 받아둡니다

---

## pgvector 활용

### 테이블 구조

| 테이블 | 용도 |
|--------|------|
| `rag_documents` | 소비자 후기·뉴스 임베딩 벡터 저장 (pgvector) |
| `naver_cache` | 네이버 DataLab·공공데이터·AI리포트 캐시 (JSONB) |

### RAG 파이프라인

`backend/app/rag_service.py`

```
네이버 뉴스·블로그 수집
        ↓
Gemini 임베딩 (768차원) · 막히면 HuggingFace all-MiniLM-L6-v2 (384차원)
        ↓
rag_documents 테이블에 모델별 칸으로 나눠 저장 (pgvector)
        ↓
AI 리포트 생성 시 코사인 유사도 검색 (<=> 연산자) · 임베딩이 모두 막히면 키워드 검색
        ↓
상위 N개 청크를 LLM 프롬프트 컨텍스트로 주입
```

### 캐시 레이어 (naver_cache)

| 캐시 키 패턴 | 내용 | TTL |
|---|---|---|
| `ext:kma:history` | 기상청 기온·습도 2년치 | 30시간 |
| `ext:airkorea:history` | 에어코리아 PM2.5·PM10 | 30시간 |
| `ext:kosis:cpi` | 통계청 소비자물가지수 24개월치 | 30일 |
| `ext:kca:{category}` | 소비자원 위해 접수 (원인 · 증상) | 7일 |
| `ext:kemco:{category}` | 에너지공단 1등급 비율 | 30일 |
| `kemco_model_grades:v4:{category}` | 모델별 등급 · 월간 소비전력량 | 7일 |
| `g2b:products:v1` | 조달청 등록 제품 (품목별 · 실패한 품목은 전날 것 유지) | 30일 |
| `forecast_model_choice:v1` | 품목별 백테스트로 고른 예측 모델 | 8일 |

---

## 공공데이터 API 출처

| 데이터 | 제공기관 | 신청처 |
|--------|----------|--------|
| 기온·습도 (ASOS 일자료) | 기상청 | data.go.kr |
| PM2.5·PM10 (실시간) | 한국환경공단 에어코리아 | data.go.kr |
| 소비자 피해 접수 | 한국소비자원 | data.go.kr |
| 에너지소비효율 등급 | 한국에너지공단 KEMCO | data.go.kr |
| 품목별 소비자물가지수 (2025=100) | 통계청(국가데이터처) | kosis.kr |
| 나라장터쇼핑몰 품목정보 (제품 · 사진 · 계약 단가) | 조달청 | data.go.kr |
