"""
Steam 인기 게임(리뷰 10만 개 이상, 최대 200개)의 한국어 평가 데이터를 모읍니다.

결과
  data.js              게임 목록·평가 통계·매력 키워드 (사이트가 처음에 읽는 파일)
  reviews/<appid>.js   게임별 한국어 리뷰 긍정/부정 10개 (상세 창을 열 때 읽음)

데이터 출처
  - 후보 게임:      SteamSpy 전체 목록(리뷰 수 근사치) + 직전 data.js 의 게임
  - 게임 정보:      store.steampowered.com/api/appdetails (장르, 플레이 방식, 콘텐츠 설명자)
  - 평가 통계·태그: Steam 상점 페이지 (전체 / 한국어 리뷰 수, 사용자 태그)
  - 한국어 리뷰:    steamcommunity.com 리뷰 목록 (가장 유용한 순, 긍정/부정 따로)

실행
  python collect.py               # 전체 수집 (200개 기준 약 1시간)
  python collect.py --limit 50    # 게임 수를 바꿔서 수집
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data.js"
REVIEW_DIR = ROOT / "reviews"

MIN_REVIEWS = 100_000      # 상점에 표시되는 전체 리뷰 수 기준
PER_TYPE = 10              # 화면에 보여줄 긍정/부정 리뷰 수
SAMPLE_PER_TYPE = 50       # 매력 키워드를 셀 때 읽는 긍정/부정 리뷰 수
MIN_TEXT_LEN = 20          # 화면에 보여줄 리뷰의 최소 글자 수
ADULT_ONLY_SEXUAL = 3      # Steam 콘텐츠 설명자: 성인 전용 성적 콘텐츠
MIN_OK_RATIO = 0.6         # 수집된 게임이 목표의 60% 미만이면 저장하지 않음 (Steam 차단 등 대비)

# SteamSpy 에 늦게 잡히는 최신 인기작 등을 위해 항상 확인하는 후보
EXTRA_CANDIDATES = [
    2358720, 553850, 1623730, 2767030, 2246340, 1966720, 2881650, 2139460, 1203220, 2357570,
    1086940, 1245620, 1091500, 739630, 892970, 1172620, 548430, 108600, 444090, 1938090,
]

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
STORE_COOKIE = ("birthtime=0; lastagecheckage=1-January-1980; wants_mature_content=1; "
                "Steam_Language=koreana")

# ---------- 매력 키워드 사전 ----------
# 표시 이름: 리뷰 본문에서 찾을 표현들(소문자, 정규식)
KEYWORDS = {
    "그래픽": r"그래픽|비주얼|풍경|graphic",
    "스토리": r"스토리|서사|줄거리|엔딩|세계관",
    "캐릭터": r"캐릭터|요원|영웅",
    "전투·액션": r"전투|액션|보스|타격감|손맛",
    "조작감": r"조작|컨트롤|키보드|패드|조이스틱",
    "자유도": r"자유도|오픈\s?월드|샌드박스",
    "콘텐츠 양": r"콘텐츠|컨텐츠|볼륨|분량|할\s?게\s?(많|없)",
    "몰입감·분위기": r"몰입|분위기",
    "공포": r"무섭|무서|공포|소름|점프\s?스케어",
    "중독성": r"중독|시간\s?순삭|순삭|밤\s?새|시간\s?가는\s?줄",
    "음악·사운드": r"사운드|음악|bgm|ost|브금",
    "친구·협동": r"친구|협동|코옵|co-?op|같이\s?하",
    "멀티·PvP": r"멀티|pvp|대전|랭크|경쟁",
    "난이도": r"난이도|어렵|어려운|빡세|쉬움|쉬운",
    "가격·가성비": r"가격|가성비|할인|세일|돈값|비싸|싸다",
    "과금": r"과금|현질|가챠|뽑기|페이\s?투\s?윈|p2w|배틀\s?패스|유료\s?dlc",
    "한글화": r"한글|한국어|번역|자막|더빙",
    "최적화": r"최적화|프레임|버벅|끊김|발열|사양",
    "버그": r"버그|오류|튕|크래시|crash",
    "서버·접속": r"서버|접속|핑|렉|랙|튕김",
    "매칭": r"매칭|큐\s|대기\s?시간",
    "핵·치터": r"핵\b|핵쟁이|핵 유저|치터|치트|에임봇",
    "운영·업데이트": r"운영|개발사|개발진|업데이트|패치|소통",
    "모드": r"모드|창작\s?마당|워크샵|workshop",
    "초보 추천": r"입문|초보|뉴비|처음\s?하",
}
KEYWORD_RES = {k: re.compile(v) for k, v in KEYWORDS.items()}


def get(url, headers=None, retries=4):
    h = dict(UA)
    if headers:
        h.update(headers)
    for i in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # 429 등은 잠깐 쉬었다 재시도
            wait = 5 * (i + 1)
            print(f"   ! {e} -> {wait}s 후 재시도", flush=True)
            time.sleep(wait)
    return None


def load_previous():
    if not OUT.exists():
        return {}
    txt = OUT.read_text(encoding="utf-8")
    try:
        return {g["appid"]: g for g in json.loads(txt[txt.index("{"):txt.rindex("}") + 1])["games"]}
    except (ValueError, KeyError):
        return {}


# ---------- 후보 ----------
def candidates(previous):
    ids = []
    for page in range(3):  # SteamSpy 는 보유자 수 순, 페이지당 1000개
        txt = get(f"https://steamspy.com/api.php?request=all&page={page}")
        if not txt:
            continue
        for a in json.loads(txt).values():
            if (a.get("positive") or 0) + (a.get("negative") or 0) >= MIN_REVIEWS * 0.8:
                ids.append(int(a["appid"]))
        time.sleep(1)
    ids += EXTRA_CANDIDATES + list(previous)
    return list(dict.fromkeys(ids))


# ---------- 게임 정보 ----------
PLAY_MODES = [  # (표시 이름, 해당하는 Steam 카테고리 id)
    ("싱글", {2}),
    ("멀티", {1, 9, 20, 27, 36, 37, 38, 39, 47, 48, 49}),
    ("협동", {9, 38, 39, 48}),
    ("PvP", {36, 37, 47, 49}),
    ("온라인", {36, 38, 20}),
    ("LAN", {47, 48}),
    ("로컬/화면분할", {24, 37, 39}),
    ("MMO", {20}),
]


def app_details(appid):
    txt = get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=koreana&cc=KR")
    if not txt:
        return None
    try:
        d = json.loads(txt).get(str(appid), {})
    except ValueError:
        return None
    return d["data"] if d.get("success") else None


def store_page(appid):
    """상점 페이지에서 평가 통계(전체/한국어)와 사용자 태그를 꺼냅니다."""
    page = get(f"https://store.steampowered.com/app/{appid}/?l=koreana&cc=KR", {"Cookie": STORE_COOKIE})
    if not page:
        return None, []
    tags = [html.unescape(t).strip() for t in re.findall(r'class="app_tag"[^>]*>([^<]+)<', page)]
    m = re.search(r'data-featuretarget="appreviews" data-props="([^"]+)"', page)
    if not m:
        return None, tags
    props = json.loads(html.unescape(m.group(1)))
    so, fo = props.get("summary_options", {}), props.get("filter_options", {})
    glob = so.get("summaryGlobalNoOutliers") or so.get("summaryDisplayed") or {}
    ko = next((x for x in fo.get("rgLanguageOutliers") or [] if x.get("strLanguage") == "koreana"), None)
    ko = ko or so.get("summaryYourLanguage") or {}
    return {
        # 무료 게임은 Steam이 리뷰를 '비구매'로 분류하므로, 상점에 표시되는 전체 리뷰 수를 씁니다.
        "steamPurchase": glob.get("nReviews", 0),
        "globalTotal": glob.get("nReviews", 0),
        "globalPositive": glob.get("nReviewsPositive", 0),
        "koTotal": ko.get("nReviews", 0),
        "koPositive": ko.get("nReviewsPositive", 0),
    }, tags


# ---------- 한국어 리뷰 ----------
CARD_SPLIT = re.compile(r'<div[^>]*class="apphub_Card modalContentLink')


def clean_text(raw):
    raw = re.sub(r'<div class="early_access_review">.*?</div>', "", raw, flags=re.S)  # 'Early Access Review' 표시 제거
    raw = re.sub(r"<br\s*/?>", "\n", raw)
    raw = re.sub(r"</(div|p|li|h\d)>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t]+\n", "\n", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip()


def parse_cards(page):
    out = []
    for card in CARD_SPLIT.split(page)[1:]:
        link = re.search(r'data-modal-content-url="([^"]+)"', card)
        helpful = re.search(r"([\d,]+) (?:people|person) found this review helpful", card)
        rec = re.search(r'<div class="title">([^<]+)</div>', card)
        hours = re.search(r'<div class="hours">([\d,.]+) hrs', card)
        date = re.search(r'<div class="date_posted">Posted:\s*([^<]+)</div>', card)
        author = re.search(r'<div class="apphub_CardContentAuthorName[^"]*">\s*<a[^>]*>([^<]*)</a>', card)
        body = re.search(r'<div class="date_posted">.*?</div>(.*?)</div>\s*(?:<div class="UserReviewCardContent_Footer|</div>\s*<div class="apphub_CardContentAuthorBlock)', card, re.S)
        if not (rec and body):
            continue
        out.append({
            "positive": rec.group(1).strip() == "Recommended",
            "helpful": int(helpful.group(1).replace(",", "")) if helpful else 0,
            "hours": float(hours.group(1).replace(",", "")) if hours else None,
            "date": date.group(1).strip() if date else "",
            "author": html.unescape(author.group(1)).strip() if author else "",
            "url": link.group(1) if link else "",
            "free": "Product received for free" in card,
            "text": clean_text(body.group(1)),
        })
    return out


def reviews_of_type(appid, positive):
    """appHubSubSection 16 = 긍정만, 17 = 부정만 (가장 유용한 순). 다음 페이지는 커서로 넘어갑니다."""
    sub = 16 if positive else 17
    sample, seen, cursor = [], set(), "*"
    for p in range(1, SAMPLE_PER_TYPE // 10 + 2):
        url = (f"https://steamcommunity.com/app/{appid}/homecontent/?userreviewsoffset={(p - 1) * 10}"
               f"&userreviewscursor={urllib.parse.quote(cursor)}"
               f"&p={p}&numperpage=10&browsefilter=toprated&appid={appid}&appHubSubSection={sub}"
               f"&l=english&filterLanguage=koreana&searchText=&maxInappropriateScore=50&forceanon=1")
        page = get(url)
        if not page:
            break
        nxt = re.search(r'name="userreviewscursor" value="([^"]*)"', page)
        cursor = nxt.group(1) if nxt else None
        cards = parse_cards(page)
        if not cards:
            break
        for c in cards:
            if c["url"] in seen or c["free"] or c["positive"] != positive:
                continue
            seen.add(c["url"])
            sample.append(c)
        if len(sample) >= SAMPLE_PER_TYPE or not cursor:
            break
        time.sleep(0.7)
    shown = sorted((c for c in sample if len(c["text"]) >= MIN_TEXT_LEN), key=lambda c: -c["helpful"])[:PER_TYPE]
    shown = [{k: v for k, v in c.items() if k not in ("positive", "free")} for c in shown]
    return shown, [c["text"] for c in sample]


def keyword_stats(texts, top=6):
    """각 키워드가 몇 개의 리뷰에 나오는지 세어, 많이 나온 순으로 돌려줍니다."""
    n = len(texts)
    if not n:
        return {"sample": 0, "items": []}
    low = [t.lower() for t in texts]
    counts = [(k, sum(1 for t in low if r.search(t))) for k, r in KEYWORD_RES.items()]
    counts = [(k, c) for k, c in counts if c >= 2]
    counts.sort(key=lambda x: -x[1])
    return {"sample": n, "items": [{"k": k, "n": c, "pct": round(c / n * 100)} for k, c in counts[:top]]}


def write_reviews(appid, pos, neg):
    REVIEW_DIR.mkdir(exist_ok=True)
    js = json.dumps({"positive": pos, "negative": neg}, ensure_ascii=False)
    (REVIEW_DIR / f"{appid}.js").write_text(
        f"(window.__REVIEWS=window.__REVIEWS||{{}})[{appid}]={js};\n", encoding="utf-8")


# ---------- 메인 ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200)
    args = ap.parse_args()

    previous = load_previous()
    ids = candidates(previous)
    print(f"후보 {len(ids)}개 조회 시작", flush=True)

    rows = []
    for i, appid in enumerate(ids, 1):
        d = app_details(appid)
        time.sleep(1.2)
        if not d or d.get("type") != "game":
            print(f"[{i}/{len(ids)}] - {appid}: 게임 아님/정보 없음", flush=True)
            continue
        if ADULT_ONLY_SEXUAL in set((d.get("content_descriptors") or {}).get("ids") or []):
            print(f"[{i}/{len(ids)}] - {appid} {d.get('name')}: 성인 전용 성적 콘텐츠 -> 제외", flush=True)
            continue
        s, tags = store_page(appid)
        time.sleep(1.0)
        if not s or s["steamPurchase"] < MIN_REVIEWS:
            print(f"[{i}/{len(ids)}] - {appid} {d.get('name')}: 리뷰 {s and s['steamPurchase']} -> 기준 미달", flush=True)
            continue
        cats = {c["id"] for c in d.get("categories") or []}
        rows.append({
            "appid": appid,
            "name": d.get("name"),
            "image": d.get("header_image"),
            "genres": [g["description"] for g in d.get("genres") or []],
            "tags": tags,
            "modes": [name for name, idset in PLAY_MODES if cats & idset],
            "free": d.get("is_free", False),
            "release": (d.get("release_date") or {}).get("date", ""),
            "developer": ", ".join(d.get("developers") or []),
            "stats": s,
        })
        print(f"[{i}/{len(ids)}] + {appid} {d.get('name')}: 리뷰 {s['steamPurchase']:,}", flush=True)

    rows.sort(key=lambda r: -r["stats"]["steamPurchase"])
    rows = rows[:args.limit]
    need = min(args.limit, len(previous) or args.limit) * MIN_OK_RATIO
    if len(rows) < need:
        print(f"\n게임이 {len(rows)}개밖에 모이지 않아 저장하지 않습니다 (기준 {need:.0f}개). Steam 접속 문제일 수 있어요.")
        sys.exit(1)

    print(f"\n상위 {len(rows)}개 게임의 한국어 리뷰·키워드 수집", flush=True)
    for i, r in enumerate(rows, 1):
        pos, pos_texts = reviews_of_type(r["appid"], True)
        neg, neg_texts = reviews_of_type(r["appid"], False)
        if not pos and not neg and r["appid"] in previous and (REVIEW_DIR / f"{r['appid']}.js").exists():
            r["keywords"] = previous[r["appid"]].get("keywords", {})  # 이번에 못 받았으면 이전 것 유지
            print(f"[{i}/{len(rows)}] {r['name']}: 리뷰를 못 받아 이전 데이터 유지", flush=True)
            continue
        write_reviews(r["appid"], pos, neg)
        r["keywords"] = {"positive": keyword_stats(pos_texts), "negative": keyword_stats(neg_texts)}
        r["reviewCount"] = {"positive": len(pos), "negative": len(neg)}
        top = ", ".join(x["k"] for x in r["keywords"]["positive"]["items"][:3])
        print(f"[{i}/{len(rows)}] {r['name']}: 긍정 {len(pos)} / 부정 {len(neg)}  키워드: {top}", flush=True)

    # 목록에서 빠진 게임의 리뷰 파일 정리
    keep = {f"{r['appid']}.js" for r in rows}
    for f in REVIEW_DIR.glob("*.js"):
        if f.name not in keep:
            f.unlink()

    kst = timezone(timedelta(hours=9))
    payload = {"updated": datetime.now(kst).strftime("%Y-%m-%d"), "games": rows}
    OUT.write_text("window.STEAM_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"\n저장 완료: 게임 {len(rows)}개 -> {OUT.name}, reviews/", flush=True)


if __name__ == "__main__":
    main()
