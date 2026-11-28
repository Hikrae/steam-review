"""
Steam 인기 게임 50개의 한국어 평가 데이터를 수집해서 data.js 로 저장합니다.

데이터 출처
  - 게임 정보(이름, 장르, 플레이 방식, 콘텐츠 설명자): store.steampowered.com/api/appdetails
  - 평가 통계(한국어 / 전체, Steam 구매자 기준):        상점 페이지의 appreviews data-props
  - 한국어 리뷰(유용한 순):                              steamcommunity.com 리뷰 목록 (browsefilter=toprated)

실행:  python collect.py
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = Path(__file__).with_name("data.js")
TARGET = 50
MIN_REVIEWS = 100_000      # Steam 구매자 기준 전체 리뷰 수
PER_TYPE = 10              # 긍정/부정 각각 10개
MAX_PAGES = 6              # 긍정/부정 각각 최대 탐색 페이지(페이지당 10개)
MIN_TEXT_LEN = 20          # 너무 짧은 한 줄 리뷰 제외
ADULT_ONLY_SEXUAL = 3      # Steam 콘텐츠 설명자: 성인 전용 성적 콘텐츠

# 후보 목록. 실제 리뷰 수를 조회해서 상위 50개만 남깁니다.
CANDIDATES = [
    730, 570, 578080, 271590, 105600, 252490, 1172470, 359550, 4000, 440,
    413150, 292030, 1245620, 1091500, 945360, 1086940, 1174180, 550, 1097150, 1085660,
    346110, 739630, 892970, 381210, 252950, 230410, 582010, 1966720, 553850, 1623730,
    367520, 620, 489830, 377160, 814380, 374320, 2358720, 227300, 322330, 264710,
    108600, 1426210, 990080, 648800, 304930, 1172620, 548430, 782330, 1326470, 242760,
    291550, 236390, 238960, 2767030, 2246340, 1599340, 1145360, 218620, 1938090, 2399830,
    271590, 8930, 289070, 294100, 236850, 1063730, 945360, 1517290, 1818750, 2050650,
    2073850, 2881650, 2139460, 1203220, 1144200, 230410, 1240440, 700330, 1222670, 2357570,
    10, 240, 400, 1449850, 1817070, 312520, 431240, 1888930, 444090, 444200,
]

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
STORE_COOKIE = ("birthtime=0; lastagecheckage=1-January-1980; wants_mature_content=1; "
                "Steam_Language=koreana")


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
    d = json.loads(txt).get(str(appid), {})
    if not d.get("success"):
        return None
    return d["data"]


def review_summary(appid):
    """상점 페이지에서 한국어/전체 평가 통계를 꺼냅니다 (Steam 구매자 기준)."""
    page = get(f"https://store.steampowered.com/app/{appid}/?l=koreana&cc=KR",
               {"Cookie": STORE_COOKIE})
    if not page:
        return None
    m = re.search(r'data-featuretarget="appreviews" data-props="([^"]+)"', page)
    if not m:
        return None
    props = json.loads(html.unescape(m.group(1)))
    so = props.get("summary_options", {})
    fo = props.get("filter_options", {})
    glob = so.get("summaryGlobalNoOutliers") or so.get("summaryDisplayed") or {}
    ko = None
    for lang in fo.get("rgLanguageOutliers", []) or []:
        if lang.get("strLanguage") == "koreana":
            ko = lang
    if ko is None:
        ko = so.get("summaryYourLanguage")
    return {
        # 무료 게임은 Steam이 리뷰를 '비구매'로 분류하므로, 상점에 표시되는 전체 리뷰 수를 기준으로 씁니다.
        "steamPurchase": glob.get("nReviews", 0),
        "globalTotal": glob.get("nReviews", 0),
        "globalPositive": glob.get("nReviewsPositive", 0),
        "koTotal": (ko or {}).get("nReviews", 0),
        "koPositive": (ko or {}).get("nReviewsPositive", 0),
    }


def store_tags(appid):
    """상점 페이지의 사용자 태그(인기 순, 한국어). 예: 공포, 생존 공포, 협동 ..."""
    page = get(f"https://store.steampowered.com/app/{appid}/?l=koreana&cc=KR",
               {"Cookie": STORE_COOKIE})
    if not page:
        return []
    return [html.unescape(t).strip() for t in re.findall(r'class="app_tag"[^>]*>([^<]+)<', page)]


# ---------- 한국어 리뷰 ----------
CARD_SPLIT = re.compile(r'<div[^>]*class="apphub_Card modalContentLink')


def clean_text(raw):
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
        funny = re.search(r"([\d,]+) (?:people|person) found this review funny", card)
        rec = re.search(r'<div class="title">([^<]+)</div>', card)
        hours = re.search(r'<div class="hours">([\d,.]+) hrs', card)
        date = re.search(r'<div class="date_posted">Posted:\s*([^<]+)</div>', card)
        author = re.search(r'<div class="apphub_CardContentAuthorName[^"]*">\s*<a[^>]*>([^<]*)</a>', card)
        body = re.search(r'<div class="date_posted">.*?</div>(.*?)</div>\s*(?:<div class="UserReviewCardContent_Footer|</div>\s*<div class="apphub_CardContentAuthorBlock)', card, re.S)
        if not (rec and body):
            continue
        text = clean_text(body.group(1))
        out.append({
            "positive": rec.group(1).strip() == "Recommended",
            "helpful": int(helpful.group(1).replace(",", "")) if helpful else 0,
            "funny": int(funny.group(1).replace(",", "")) if funny else 0,
            "hours": float(hours.group(1).replace(",", "")) if hours else None,
            "date": date.group(1).strip() if date else "",
            "author": html.unescape(author.group(1)).strip() if author else "",
            "url": link.group(1) if link else "",
            "free": "Product received for free" in card,
            "text": text,
        })
    return out


def reviews_of_type(appid, positive):
    """appHubSubSection 16 = 긍정 리뷰만, 17 = 부정 리뷰만 (유용한 순)."""
    sub = 16 if positive else 17
    picked, seen, cursor = [], set(), "*"
    for p in range(1, MAX_PAGES + 1):
        # 다음 페이지는 앞 페이지가 알려주는 커서(userreviewscursor)로만 넘어갑니다.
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
            if (c["url"] in seen or c["free"] or c["positive"] != positive
                    or len(c["text"]) < MIN_TEXT_LEN):
                continue
            seen.add(c["url"])
            picked.append(c)
        if len(picked) >= PER_TYPE + 5 or not cursor:  # 정렬 여유분 / 마지막 페이지
            break
        time.sleep(0.8)
    picked.sort(key=lambda c: -c["helpful"])
    return [{k: v for k, v in c.items() if k not in ("positive", "free")}
            for c in picked[:PER_TYPE]]


def korean_reviews(appid):
    return reviews_of_type(appid, True), reviews_of_type(appid, False)


# ---------- 메인 ----------
def refresh_reviews_only():
    """이미 저장된 data.js 의 게임 목록은 그대로 두고 리뷰만 다시 받습니다."""
    txt = OUT.read_text(encoding="utf-8")
    payload = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
    rows = payload["games"]
    only_short = "--only-short" in sys.argv  # 10개가 안 채워진 게임만 다시 받기
    for i, r in enumerate(rows, 1):
        if only_short and len(r.get("positive", [])) >= PER_TYPE and len(r.get("negative", [])) >= PER_TYPE:
            continue
        r["positive"], r["negative"] = korean_reviews(r["appid"])
        print(f"[{i}/{len(rows)}] {r['name']}: 긍정 {len(r['positive'])} / 부정 {len(r['negative'])}", flush=True)
    payload["updated"] = datetime.now().strftime("%Y-%m-%d")
    OUT.write_text("window.STEAM_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n",
                   encoding="utf-8")
    print(f"\n저장 완료: {OUT}")


def refresh_tags_only():
    """저장된 data.js 의 게임마다 사용자 태그만 다시 받습니다."""
    txt = OUT.read_text(encoding="utf-8")
    payload = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
    for i, r in enumerate(payload["games"], 1):
        r["tags"] = store_tags(r["appid"])
        print(f"[{i}/{len(payload['games'])}] {r['name']}: {', '.join(r['tags'][:6])}", flush=True)
        time.sleep(1.0)
    OUT.write_text("window.STEAM_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n",
                   encoding="utf-8")
    print(f"\n저장 완료: {OUT}")


def main():
    if "--reviews-only" in sys.argv:
        return refresh_reviews_only()
    if "--tags-only" in sys.argv:
        return refresh_tags_only()
    ids = list(dict.fromkeys(CANDIDATES))
    print(f"후보 {len(ids)}개 조회 시작")
    rows = []
    for appid in ids:
        d = app_details(appid)
        time.sleep(1.2)
        if not d or d.get("type") != "game":
            print(f"- {appid}: 게임 아님/정보 없음 -> 제외")
            continue
        desc_ids = set((d.get("content_descriptors") or {}).get("ids") or [])
        if ADULT_ONLY_SEXUAL in desc_ids:
            print(f"- {appid} {d.get('name')}: 성인 전용 성적 콘텐츠 -> 제외")
            continue
        s = review_summary(appid)
        time.sleep(1.0)
        if not s or s["steamPurchase"] < MIN_REVIEWS:
            print(f"- {appid} {d.get('name')}: 리뷰 {s and s['steamPurchase']} -> 기준 미달")
            continue
        cats = {c["id"] for c in d.get("categories") or []}
        rows.append({
            "appid": appid,
            "name": d.get("name"),
            "image": d.get("header_image"),
            "genres": [g["description"] for g in d.get("genres") or []],
            "tags": store_tags(appid),
            "modes": [name for name, idset in PLAY_MODES if cats & idset],
            "free": d.get("is_free", False),
            "release": (d.get("release_date") or {}).get("date", ""),
            "developer": ", ".join(d.get("developers") or []),
            "stats": s,
        })
        print(f"+ {appid} {d.get('name')}: Steam 구매 리뷰 {s['steamPurchase']:,}", flush=True)

    rows.sort(key=lambda r: -r["stats"]["steamPurchase"])
    rows = rows[:TARGET]
    print(f"\n상위 {len(rows)}개 게임의 한국어 리뷰 수집")
    for i, r in enumerate(rows, 1):
        r["positive"], r["negative"] = korean_reviews(r["appid"])
        print(f"[{i}/{len(rows)}] {r['name']}: 긍정 {len(r['positive'])} / 부정 {len(r['negative'])}", flush=True)

    payload = {"updated": datetime.now().strftime("%Y-%m-%d"), "games": rows}
    OUT.write_text("window.STEAM_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n",
                   encoding="utf-8")
    print(f"\n저장 완료: {OUT}")


if __name__ == "__main__":
    main()
