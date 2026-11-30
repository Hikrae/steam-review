# 스팀 평가 비교

Steam 인기 게임(리뷰 10만 개 이상, 최대 200개)의 **한국 vs 해외 평가**를 비교하고, 한국어 리뷰에 자주 나오는 **매력 키워드**, 유용한 한국어 리뷰(긍정/부정 10개씩), 게이머 코멘트를 보는 사이트입니다.

- 사이트: https://hikrae.github.io/steam-review/
- 화면: GitHub Pages (정적 파일)
- 코멘트 저장: Supabase
- 데이터 갱신: GitHub Actions가 매주 월요일 새벽 4시(한국 시간)에 자동 실행

## 파일

| 파일 | 내용 |
|---|---|
| `index.html` | 사이트 화면 전체 |
| `data.js` | 게임 목록·평가 통계·매력 키워드 (`collect.py`가 생성) |
| `reviews/<appid>.js` | 게임별 한국어 리뷰 (상세 창을 열 때만 불러옴) |
| `collect.py` | Steam에서 데이터를 모으는 스크립트 |
| `.github/workflows/update-data.yml` | 주 1회 자동 갱신 |
| `supabase/schema.sql` | 코멘트용 테이블과 함수 (새 프로젝트용) |
| `supabase/migrate_002_any_game.sql` | 기존 프로젝트를 게임 목록 자동 갱신에 맞게 바꾸는 변경 |

## 데이터 기준

- 게임: Steam 상점 기준 리뷰 10만 개 이상, 리뷰 수 상위 최대 200개. 후보는 SteamSpy 목록에서 가져옵니다.
- 제외: Steam 콘텐츠 설명자 "성인 전용 성적 콘텐츠" 게임
- 리뷰: Steam 커뮤니티의 "가장 유용한" 순 한국어 리뷰. 무료로 받은 제품 리뷰와 20자 미만 리뷰는 화면에서 제외
- 매력 키워드: 게임마다 유용한 한국어 긍정·부정 리뷰를 최대 약 60개씩 읽고, `collect.py`의 `KEYWORDS` 사전에 있는 표현이 나온 리뷰의 비율을 셉니다. 키워드를 바꾸려면 이 사전을 고치면 됩니다.

## 자동 갱신

- 저장소의 **Actions → 주간 데이터 갱신**에서 실행 기록을 볼 수 있고, **Run workflow**로 바로 실행할 수도 있습니다.
- 수집이 실패하거나 게임이 너무 적게 모이면(Steam 접속 문제 등) 저장하지 않고 이전 데이터를 그대로 둡니다.

## 직접 데이터 받기

```bash
python collect.py               # 전체 (약 1시간)
python collect.py --limit 50    # 게임 수를 줄여서
```

## Supabase 설정 (코멘트)

1. 새 프로젝트를 만들고 **SQL Editor**에서 `supabase/schema.sql`을 실행합니다.
2. `index.html`의 `SUPABASE_URL`, `SUPABASE_ANON_KEY`에 Project URL과 공개용 키(`sb_publishable_...` 또는 `anon`)를 넣습니다. **`service_role`·`sb_secret_` 키는 절대 넣지 마세요.**

코멘트 규칙(Supabase 함수에서 검사): 닉네임 2~16자, 내용 5~500자, 태그 최대 3개, 욕설·광고·링크 금지, 같은 브라우저/IP는 30초에 한 번, 서로 다른 3명이 신고하면 숨김, 본인 코멘트만 삭제.
