# 스팀 평가 비교

Steam 인기 게임 50개의 **한국 vs 해외 평가**를 비교하고, 유용한 한국어 리뷰(긍정/부정 10개씩)와 게이머 코멘트를 보는 사이트입니다.

- 화면: GitHub Pages (정적 파일 `index.html`, `data.js`)
- 코멘트 저장: Supabase (무료 플랜으로 충분)

## 파일

| 파일 | 내용 |
|---|---|
| `index.html` | 사이트 화면 전체 |
| `data.js` | 게임·평가·리뷰 데이터 (`collect.py`로 생성) |
| `collect.py` | Steam에서 데이터를 다시 모으는 스크립트 |
| `supabase/schema.sql` | 코멘트용 테이블과 함수 |

## 1. Supabase 설정 (코멘트)

1. [supabase.com](https://supabase.com)에서 새 프로젝트를 만듭니다.
2. 왼쪽 메뉴 **SQL Editor** → `supabase/schema.sql` 내용을 전부 붙여 넣고 **Run**.
3. **Project Settings**에서 두 값을 복사합니다.
   - Project URL (예: `https://abcd1234.supabase.co`)
   - 공개용 키: `anon` `public` 키(`eyJ...`) 또는 `sb_publishable_...` 키 중 하나
4. `index.html`에서 아래 두 줄을 찾아 값을 넣습니다.
   ```js
   const SUPABASE_URL = "https://abcd1234.supabase.co";
   const SUPABASE_ANON_KEY = "sb_publishable_... 또는 eyJ...";
   ```
   - 공개용 키라 넣어도 됩니다. **`service_role` 키나 `sb_secret_...` 키는 절대 넣지 마세요.**
   - 두 값이 비어 있으면 코멘트가 각자 브라우저에만 저장됩니다.

## 2. GitHub Pages 배포

1. GitHub에서 새 저장소를 만들고 이 폴더의 파일을 올립니다 (`index.html`이 저장소 맨 위에 있어야 합니다).
2. 저장소 **Settings → Pages → Build and deployment**에서 Source를 **Deploy from a branch**, Branch를 `main` / `(root)`로 저장합니다.
3. 1~2분 뒤 `https://<아이디>.github.io/<저장소이름>/` 에서 열립니다.

## 데이터 새로 받기

```bash
python collect.py                         # 전체 다시 수집 (약 20분)
python collect.py --reviews-only          # 게임 목록은 두고 리뷰만
python collect.py --reviews-only --only-short   # 10개가 안 채워진 게임만
python collect.py --tags-only             # 사용자 태그(공포 분류용)만
```

게임 목록이 바뀌면 `supabase/schema.sql`의 `allowed_games` 목록에도 새 appid를 추가하고 다시 Run 하세요.

## 코멘트 규칙 (Supabase 함수에서 검사)

- 닉네임 2~16자, 내용 5~500자, 태그 최대 3개
- 욕설·광고·링크 금지
- 같은 브라우저/IP는 30초에 한 번 작성
- 서로 다른 3명이 신고하면 숨김
- 본인 코멘트만 삭제 가능 (로그인 대신 브라우저마다 만든 임의 ID로 구분)
