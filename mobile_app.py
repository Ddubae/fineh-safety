import streamlit as st
import pandas as pd
import requests
import re
import concurrent.futures
from datetime import datetime
import plotly.graph_objects as go
import plotly.express as px

st.set_page_config(page_title="중대재해 알리미 (모바일)", page_icon="🚨", layout="centered")

# ------------------------------------------------------------------
# 자동 번역 방지
# ------------------------------------------------------------------
NOTRANSLATE_SCRIPT = """
<script>
(function() {
    var meta = document.createElement('meta');
    meta.name = "google";
    meta.content = "notranslate";
    document.getElementsByTagName('head')[0].appendChild(meta);
    document.documentElement.setAttribute('translate', 'no');
    document.documentElement.classList.add('notranslate');
    document.body.classList.add('notranslate');
})();
</script>
"""
st.markdown(NOTRANSLATE_SCRIPT, unsafe_allow_html=True)

# ------------------------------------------------------------------
# 상수 / API 설정 (원본과 완전히 동일 - 절대 변경 금지 영역)
# ------------------------------------------------------------------
SERVICE_KEY = "T4APyBUBFn%2FQpdNdPzL7RIdfy34G5KRx%2FbiB5OOtONuR8Uhm3o1OMPChOI4V8T%2B5r8GHs7Orr27C6FCDhHClSg%3D%3D"
URL = "https://apis.data.go.kr/B552468/disaster_api02/getdisaster_api02"
DETAIL_BASE = "https://portal.kosha.or.kr/business-apply-search/etc-biz/acc-invest-act/cont2?bbsId=B2025021314108&pstNo={arno}"

REGION_LIST = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
               "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]

WEEKDAY_KR = ["월", "화", "수", "목", "금", "토", "일"]

TYPE_KEYWORDS = {
    "떨어짐/추락": ["떨어짐", "추락", "전락", "낙하물"],
    "끼임":       ["끼임", "협착", "말림"],
    "부딪힘":     ["부딪힘", "충돌", "깔림", "전도"],
    "질식/중독":  ["질식", "중독", "산소부족", "산소 부족", "유해가스", "익사"],
    "화재/폭발":  ["화재", "폭발", "화상", "유증기"],
    "감전":       ["감전", "전기", "누전"],
    "무너짐":     ["무너짐", "붕괴", "매몰"],
}

TYPE_STYLE = {
    "떨어짐/추락": "#8E44AD",
    "끼임":       "#2C3E50",
    "부딪힘":     "#16A085",
    "질식/중독":  "#D35400",
    "화재/폭발":  "#C0392B",
    "감전":       "#B7950B",
    "무너짐":     "#7F8C8D",
    "기타":       "#34495E",
}

TYPE_SAFETY_TIPS = {
    "떨어짐/추락": {"tip": "안전대·안전난간 등 추락방지시설을 설치하고, 개구부는 덮개로 방호해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제42~43조"},
    "끼임":       {"tip": "기계 가동 중 방호장치를 해제하지 말고, 정비·수리 시에는 반드시 전원을 차단해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제87조"},
    "부딪힘":     {"tip": "작업장 내 이동경로를 확보하고, 중장비·차량 운행구역에는 유도자를 배치해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제20조"},
    "질식/중독":  {"tip": "밀폐공간 작업 전 산소농도를 측정하고, 환기 및 감시인을 반드시 배치해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제619~641조(밀폐공간 작업 프로그램)"},
    "화재/폭발":  {"tip": "인화성 물질 취급 장소에서는 화기작업을 제한하고, 소화설비를 상시 점검해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제225~241조"},
    "감전":       {"tip": "전기 기계·기구는 접지하고, 활선작업 시 절연용 보호구를 착용해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제301~319조"},
    "무너짐":     {"tip": "굴착면 기울기를 준수하고, 붕괴 우려 구간에는 흙막이 지보공을 설치해야 합니다.",
                    "law": "산업안전보건기준에 관한 규칙 제338~344조"},
    "기타":       {"tip": "작업 전 위험성 평가를 실시하고, 안전보호구 착용을 철저히 해야 합니다.",
                    "law": "산업안전보건법 제36조(위험성평가)"},
}

DATE_GRADIENT = ["#7A0000", "#B71C1C", "#D32F2F", "#EF5350", "#FFAB91", "#FFE0DC"]

# ------------------------------------------------------------------
# 텍스트 정제 / 파싱 유틸 (원본과 완전히 동일 - 절대 변경 금지 영역)
# ------------------------------------------------------------------
IMG_TAG_RE = re.compile(r"!\[.*?\]\(.*?\)|<img[^>]*>", re.IGNORECASE)
TAG_RE = re.compile(r"<[^>]+>")
FOOTER_RE = re.compile(r"※.*", re.DOTALL)

DATE_PREFIX_RE = re.compile(
    r"^\s*(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*"
    r"\(\s*[월화수목금토일]\s*\)\s*,?\s*(\d{1,2})\s*:\s*(\d{2})\s*경"
)

DATETIME_FIND_RE = re.compile(
    r"(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*\(\s*[월화수목금토일]\s*\)\s*,?\s*(\d{1,2})\s*:\s*(\d{2})"
)

LOC_RE = re.compile(r"^\s*(.*?)\s*소재\s*(.*?)\s*에서")

DEATH_RE = re.compile(r"사망\s*(\d+)\s*명")
INJURY_RE = re.compile(r"부상\s*(\d+)\s*명")

CASUALTY_PAREN_RE = re.compile(r"\([^()]*사망\s*\d+\s*명[^()]*\)")
NOTICE_KEYWORD_RE = re.compile(r"주요\s*다발사고")

BAD_ADMIN_SUFFIX_RE = re.compile(r"(광역시|특별시|특별자치시|특별자치도|통합특별시)")


def clean_display_text(raw):
    if not raw:
        return ""
    text = IMG_TAG_RE.sub("", raw)
    text = TAG_RE.sub(" ", text)
    text = text.replace("&nbsp;", " ")
    return text


def normalize_location(loc):
    loc = BAD_ADMIN_SUFFIX_RE.sub("", loc)
    loc = re.sub(r"\s{2,}", " ", loc).strip()
    for r in REGION_LIST:
        loc = re.sub(r"(" + r + r")(" + r + r")+", r"\1", loc)
    return loc.strip()


def smart_truncate(text, limit=42):
    if len(text) <= limit:
        return text
    cut = text[:limit]
    last_space = cut.rfind(" ")
    if last_space > 12:
        cut = cut[:last_space]
    return cut.strip() + "…"


def extract_parts(raw_html):
    text = clean_display_text(raw_html)
    text = FOOTER_RE.sub("", text).strip()

    dt = None
    m = DATETIME_FIND_RE.search(text)
    if m:
        y, mo, d, h, mi = map(int, m.groups())
        try:
            dt = datetime(y, mo, d, h, mi)
        except ValueError:
            dt = None

    text = DATE_PREFIX_RE.sub("", text).strip()
    text = re.sub(r"(\d{1,2}:\d{2}\s*경)(?=[가-힣])", r"\1 ", text)
    text = re.sub(r"\s*\n\s*", " ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()

    location = ""
    loc_match = LOC_RE.match(text)
    if loc_match:
        region = loc_match.group(1).strip()
        place = loc_match.group(2).strip()
        location = (region + " " + place).strip()
        text = text[loc_match.end():].strip()
    else:
        eoseo_idx = text.find("에서")
        if eoseo_idx != -1 and eoseo_idx < 60:
            location_raw = text[:eoseo_idx].replace("소재", "").strip()
            location = re.sub(r"\s{2,}", " ", location_raw)
            text = text[eoseo_idx + 2:].strip()
        else:
            found_region = next((r for r in REGION_LIST if r in text[:15]), "")
            location = found_region if found_region else "장소 미상"

    location = normalize_location(location)

    content = text.strip()
    content = CASUALTY_PAREN_RE.sub("", content)

    content = re.sub(r"\(\s*\)", "", content)
    content = re.sub(r"(\([^()]*\))\1+", r"\1", content)
    content = re.sub(r"\)\s*\(", ") (", content)
    content = re.sub(r"\s+([,.\)])", r"\1", content)
    content = re.sub(r"([\(])\s+", r"\1", content)
    content = re.sub(r"\s{2,}", " ", content).strip().rstrip(",")

    if "★" in content:
        content = content.replace("★", "").strip()
        content = re.sub(r"\s{2,}", " ", content).strip()
        content = "★ " + content

    return dt, location, content


def classify_type(text):
    for t, keywords in TYPE_KEYWORDS.items():
        if any(k in text for k in keywords):
            return t
    return "기타"


def get_weekday_str(dt):
    if dt is None:
        return ""
    return WEEKDAY_KR[dt.weekday()]


def get_date_bg(index):
    if index < len(DATE_GRADIENT):
        return DATE_GRADIENT[index]
    return DATE_GRADIENT[-1]


# ------------------------------------------------------------------
# 데이터 수집
# ------------------------------------------------------------------
def fetch_page(page_no, rows=200):
    api_url = URL + "?serviceKey=" + SERVICE_KEY + "&pageNo=" + str(page_no) + "&numOfRows=" + str(rows) + "&callApiId=1040&type=json"
    try:
        resp = requests.get(api_url, timeout=10)
        data = resp.json()
        items = data.get("body", {}).get("items", {}).get("item", [])
        total = data.get("body", {}).get("totalCount", 0)
        if isinstance(items, dict):
            items = [items]
        return items, total
    except Exception:
        return [], 0


def parse_record(item):
    raw = item.get("contents", "")
    keyword = item.get("keyword", "")
    arno = item.get("arno", "")

    dt, location, content = extract_parts(raw)
    full_text_for_type = (keyword or "") + " " + (content or "")

    acc_type = classify_type(full_text_for_type)
    deaths = 0
    injuries = 0
    dm = DEATH_RE.search(raw)
    im = INJURY_RE.search(raw)
    if dm:
        deaths = int(dm.group(1))
    if im:
        injuries = int(im.group(1))

    is_notice = bool(NOTICE_KEYWORD_RE.search(keyword or "")) or (deaths == 0 and injuries == 0)

    return {
        "arno": arno,
        "datetime": dt,
        "year": dt.year if dt else None,
        "location": location,
        "content": content,
        "type": acc_type,
        "deaths": deaths,
        "injuries": injuries,
        "detail_url": DETAIL_BASE.format(arno=arno),
        "is_notice": is_notice,
    }


@st.cache_data(ttl=300)
def fetch_latest(n=6):
    fetch_n = max(n * 3, 20)
    items, total = fetch_page(1, fetch_n)
    all_parsed = [parse_record(it) for it in items]
    actual_only = [r for r in all_parsed if not r["is_notice"]]
    return actual_only[:n], total


@st.cache_data(ttl=1800)
def fetch_all_for_stats(rows=1000):
    items0, total = fetch_page(1, rows)
    all_records = [parse_record(it) for it in items0]

    if not total or total <= rows:
        return all_records

    remaining_pages = list(range(2, (total // rows) + 2))

    def _fetch(p):
        items, _ = fetch_page(p, rows)
        return [parse_record(it) for it in items]

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
        for result in executor.map(_fetch, remaining_pages):
            all_records.extend(result)

    return all_records


# ------------------------------------------------------------------
# 모바일 전용 CSS
# ------------------------------------------------------------------
mobile_css = """
<style>
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
header {visibility: hidden;}
[data-testid="stToolbar"] {display: none;}
[data-testid="stDecoration"] {display: none;}

:root { color-scheme: light only; }
html, body, .stApp { color-scheme: light; }

.block-container {
    padding-top: 0rem;
    padding-bottom: 6.5rem;
    max-width: 480px;
    margin: 0 auto;
}
body, .stApp { background-color: #EEF1F6; }

/* 상단 앱바 */
.app-bar {
    position: sticky;
    top: 0;
    z-index: 999;
    display: flex;
    align-items: center;
    gap: 12px;
    background: linear-gradient(120deg, #0B2545, #173A6A);
    padding: 16px 18px;
    margin: 0 -1rem 16px -1rem;
    box-shadow: 0 4px 14px rgba(11,37,69,0.25);
}
.app-bar-icon {
    width: 42px; height: 42px;
    background: rgba(255,255,255,0.15);
    border-radius: 12px;
    display: flex; align-items: center; justify-content: center;
    font-size: 22px;
}
.app-bar-text { flex: 1; }
.app-bar-title { color: white !important; font-size: 18px; font-weight: 800; letter-spacing: -0.3px; }
.app-bar-sub { color: #BFD0EA !important; font-size: 12.5px; font-weight: 500; margin-top: 2px; }
.app-bar-live {
    display: flex; align-items: center; gap: 5px;
    background: rgba(198,40,40,0.85);
    color: white !important; font-size: 11px; font-weight: 800;
    padding: 5px 10px; border-radius: 999px;
}
.live-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: #FFEB3B;
    animation: blink 1.2s infinite;
}
@keyframes blink { 0%,100% {opacity:1;} 50% {opacity:0.3;} }

/* 속보 배너 */
.m-ticker {
    position: relative;
    background: #14171C;
    border-radius: 12px;
    overflow: hidden;
    margin-bottom: 18px;
    height: 40px;
}
.m-ticker-tag {
    position: absolute;
    top: 0;
    left: 0;
    bottom: 0;
    width: 72px;
    z-index: 3;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #C62828;
    color: white !important;
    font-size: 12px;
    font-weight: 800;
    white-space: nowrap;
    border-radius: 12px 0 0 12px;
    box-shadow: 3px 0 8px rgba(0,0,0,0.35);
}
.m-ticker-scroll {
    position: absolute;
    top: 0;
    left: 72px;
    right: 0;
    bottom: 0;
    overflow: hidden;
    white-space: nowrap;
    line-height: 40px;
}
.m-ticker-move {
    display: inline-block;
    padding-left: 100%;
    animation: m-scroll 60s linear infinite;
    color: #F2C744 !important;
    font-size: 13px;
    font-weight: 600;
    line-height: 40px;
}
@keyframes m-scroll { 0% { transform: translateX(0); } 100% { transform: translateX(-100%); } }

/* 섹션 타이틀 */
.m-section-title {
    font-size: 18px;
    font-weight: 800;
    color: #0B2545 !important;
    margin: 22px 2px 12px 2px;
    padding-left: 10px;
    border-left: 5px solid #C62828;
}
/* [신규] 섹션 타이틀 하단에 붙는 보조 문구(연도 구간 등) - 줄바꿈되어 잘리지 않도록 별도 스타일 */
.m-section-sub {
    display: block;
    font-size: 13px;
    font-weight: 700;
    color: #5A6B85 !important;
    margin-top: 4px;
}

/* [수정] 정의 아코디언 헤더(바)에 남색 배경을 지정하고, 글자/화살표(v)는 흰색 유지 */
[data-testid="stExpander"] {
    border: none !important;
    border-radius: 14px !important;
    overflow: hidden;
    box-shadow: 0 2px 10px rgba(15,30,60,0.07);
    margin-bottom: 6px;
    background: white !important;
}
[data-testid="stExpander"] summary {
    background: #0B2545 !important;
}
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary p,
[data-testid="stExpander"] summary span,
[data-testid="stExpander"] summary svg {
    color: #FFFFFF !important;
    fill: #FFFFFF !important;
    font-weight: 800 !important;
}
[data-testid="stExpander"] > div,
[data-testid="stExpander"] > div * {
    color: #1A1D21 !important;
}

/* 정의 항목 1~3: flex로 배지/텍스트를 분리해 줄바꿈 시 텍스트 시작 위치에 맞춰 정렬 */
.m-def-item {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    font-size: 14px;
    font-weight: 700;
    color: #222 !important;
    line-height: 1.7;
    margin-bottom: 10px;
}
.m-def-badge {
    flex-shrink: 0;
    margin-top: 1px;
    background: #0B2545;
    color: white !important;
    font-weight: 800;
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 999px;
}
.m-def-text {
    flex: 1;
    min-width: 0;
}

/* 캐러셀 (가로 스와이프 카드) */
.m-carousel {
    display: flex;
    gap: 12px;
    overflow-x: auto;
    scroll-snap-type: x mandatory;
    padding: 4px 2px 14px 2px;
    -webkit-overflow-scrolling: touch;
}
.m-carousel::-webkit-scrollbar { height: 4px; }
.m-carousel::-webkit-scrollbar-thumb { background: #C9D2DE; border-radius: 10px; }

.m-card {
    flex: 0 0 86%;
    scroll-snap-align: center;
    background: white;
    border-radius: 18px;
    box-shadow: 0 6px 18px rgba(15,30,60,0.12);
    overflow: hidden;
    border: 1px solid #E7EAEE;
}
.m-card-head {
    position: relative;
    padding: 16px 16px 18px 16px;
    text-align: center;
    color: white !important;
}
.m-card-head-top {
    display: flex;
    justify-content: flex-start;
    margin-bottom: 12px;
}
.m-badge {
    position: static;
    display: inline-block;
    padding: 5px 12px; border-radius: 999px;
    color: white !important; font-size: 12px; font-weight: 800;
    background: rgba(0,0,0,0.30);
    border: 1px solid rgba(255,255,255,0.5);
    white-space: nowrap;
}
.m-date { font-size: 17px; font-weight: 900; line-height: 1.3; color: white !important; }

.m-card-body { padding: 14px 16px 4px 16px; }
.m-field { margin-bottom: 12px; }
.m-field-label { font-size: 11.5px; font-weight: 800; color: #7A8699 !important; margin-bottom: 3px; letter-spacing: 0.2px; }
.m-field-value { font-size: 14.5px; font-weight: 600; color: #1a1a1a !important; line-height: 1.55; }
.m-tip-box, .m-law-box {
    border-radius: 10px; padding: 10px 12px; font-size: 13px; font-weight: 700; line-height: 1.5; margin-bottom: 10px;
}
.m-tip-box { background: #FFF8E1; color: #8A6D00 !important; }
.m-law-box { background: #EAF1FB; color: #1B3B6F !important; }

.m-detail-btn {
    display: block;
    text-align: center;
    background: #0B2545;
    color: white !important;
    padding: 13px;
    margin: 6px 16px 16px 16px;
    border-radius: 10px;
    text-decoration: none;
    font-weight: 800;
    font-size: 14px;
}

/* 통계 카드 */
.m-stat-grid { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 6px; }
.m-stat-card {
    flex: 1 1 28%;
    background: white; border-radius: 14px;
    box-shadow: 0 3px 10px rgba(15,30,60,0.08);
    padding: 14px 8px; text-align: center;
}
.m-stat-label { font-size: 11.5px; font-weight: 700; color: #667 !important; margin-bottom: 5px; }
.m-stat-value { font-size: 22px; font-weight: 900; }

/* 순위 카드 */
.m-top-wrap { background: white !important; border-radius: 14px; padding: 16px; box-shadow: 0 3px 10px rgba(15,30,60,0.08); margin-bottom: 16px; }
.m-top-title { font-size: 15px; font-weight: 800; color: #0B2545 !important; margin-bottom: 10px; }
.m-top-item-head { display: flex; justify-content: space-between; font-size: 13.5px; font-weight: 700; margin-bottom: 4px; }
.m-top-item-head span { color: #1A1D21 !important; }
.m-top-bar-bg { background: #EEF0F3; border-radius: 6px; height: 14px; overflow: hidden; }
.m-top-bar-fill { height: 100%; border-radius: 6px; }
.m-top-item { margin-bottom: 12px; }

/* 리스트 카드 (전체 목록) */
.m-list-wrap { max-height: 560px; overflow-y: auto; padding-right: 2px; }
.m-list-item {
    display: flex; gap: 10px;
    background: white; border-radius: 12px;
    padding: 12px 14px; margin-bottom: 8px;
    box-shadow: 0 2px 6px rgba(15,30,60,0.06);
    overflow: visible;
}
.m-list-stripe { width: 5px; border-radius: 4px; flex-shrink: 0; }
.m-list-main { flex: 1; min-width: 0; overflow: visible; }
.m-list-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; flex-wrap: wrap; gap: 6px; }
.m-list-date { font-size: 12px; font-weight: 800; color: #555 !important; }
.m-list-type {
    display: inline-block;
    font-size: 11px;
    font-weight: 800;
    line-height: 1.6 !important;
    padding: 4px 9px !important;
    border-radius: 999px;
    color: white !important;
    white-space: nowrap;
    overflow: visible !important;
    vertical-align: middle;
}
.m-list-loc { font-size: 13px; font-weight: 700; color: #0B2545 !important; margin-bottom: 3px; }
.m-list-content { font-size: 12.5px; color: #444 !important; line-height: 1.5; word-break: keep-all; }
.m-list-link { font-size: 11.5px; font-weight: 800; color: #0B2545 !important; text-decoration: none; white-space: nowrap; align-self: center; }

/* 하단 고정 바 */
.m-bottom-bar {
    position: fixed; bottom: 0; left: 0; right: 0; z-index: 998;
    background: white;
    box-shadow: 0 -4px 14px rgba(0,0,0,0.08);
    padding: 10px 16px calc(10px + env(safe-area-inset-bottom, 0px)) 16px;
}
.m-bottom-info { text-align: center; font-size: 11px; color: #8894A6 !important; margin-bottom: 6px; }
</style>
"""
st.markdown(mobile_css, unsafe_allow_html=True)

# ------------------------------------------------------------------
# 차트 터치 시 확대/이동/편집 방지용 공통 config
# ------------------------------------------------------------------
CHART_CONFIG = {
    "staticPlot": True,
    "displayModeBar": False,
    "scrollZoom": False,
    "doubleClick": False,
    "showTips": False,
    "responsive": True,
}

# ------------------------------------------------------------------
# 통계용 전체 데이터 수집을 화면 그리기와 동시에 백그라운드에서 시작
# ------------------------------------------------------------------
_bg_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
_stats_future = _bg_executor.submit(fetch_all_for_stats)

# ------------------------------------------------------------------
# 상단 앱바
# ------------------------------------------------------------------
st.markdown(
    '<div class="app-bar">'
    '<div class="app-bar-icon">🚨</div>'
    '<div class="app-bar-text">'
    '<div class="app-bar-title">중대재해 알리미</div>'
    '<div class="app-bar-sub">실시간 속보 · 누적 통계</div>'
    '</div>'
    '<div class="app-bar-live"><span class="live-dot"></span>LIVE</div>'
    '</div>',
    unsafe_allow_html=True
)

latest_records, _ = fetch_latest(6)

# ------------------------------------------------------------------
# 속보 티커
# ------------------------------------------------------------------
if latest_records:
    ticker_parts = []
    for r in latest_records[:3]:
        dt = r["datetime"]
        date_str = ""
        if dt:
            date_str = "{:02d}월 {:02d}일 {:02d}:{:02d}".format(dt.month, dt.day, dt.hour, dt.minute)
        death_str = ("사망 " + str(r["deaths"]) + "명") if r["deaths"] else ""
        short_content = smart_truncate(r["content"], 36)
        piece = "📢 " + date_str + " · " + r["location"] + " · " + short_content
        if death_str:
            piece += " (" + death_str + ")"
        ticker_parts.append(piece)

    ticker_text = "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;".join(ticker_parts)
    st.markdown(
        '<div class="m-ticker">'
        '<div class="m-ticker-tag">🔴 속보</div>'
        '<div class="m-ticker-scroll"><div class="m-ticker-move">' + ticker_text + '</div></div>'
        '</div>',
        unsafe_allow_html=True
    )

# ------------------------------------------------------------------
# 정의 아코디언
# ------------------------------------------------------------------
with st.expander("📌 중대재해 발생 정의 보기"):
    st.markdown(
        '<div class="m-def-item"><span class="m-def-badge">1</span><span class="m-def-text">사망자가 1명 이상 발생한 재해</span></div>'
        '<div class="m-def-item"><span class="m-def-badge">2</span><span class="m-def-text">동일한 사고로 6개월 이상의 치료가 필요한 부상자가 동시에 2명 이상 발생한 재해</span></div>'
        '<div class="m-def-item"><span class="m-def-badge">3</span><span class="m-def-text">동일한 유해요인으로 급성중독 등 직업성 질병자가 1년 이내에 3명 이상 발생한 재해</span></div>',
        unsafe_allow_html=True
    )

# ------------------------------------------------------------------
# 최근 발생 사고 - 가로 스와이프 캐러셀
# ------------------------------------------------------------------
st.markdown('<div class="m-section-title">🚨 최근 발생 중대재해 사고</div>', unsafe_allow_html=True)

if not latest_records:
    st.warning("⚠️ 데이터를 불러오지 못했습니다.")
    if st.button("🔄 다시 시도"):
        st.cache_data.clear()
        st.rerun()
    st.stop()


def build_mobile_card_html(rec, idx):
    dt = rec["datetime"]
    weekday = get_weekday_str(dt)
    if dt:
        date_display = "{}. {}. {}.({}) {:02d}:{:02d}".format(dt.year, dt.month, dt.day, weekday, dt.hour, dt.minute)
    else:
        date_display = "일시 미상"
    bg = get_date_bg(idx)
    acc_type = rec["type"]
    type_color = TYPE_STYLE.get(acc_type, "#34495E")
    tip_info = TYPE_SAFETY_TIPS.get(acc_type, TYPE_SAFETY_TIPS["기타"])

    content_display = rec["content"]
    if rec["deaths"]:
        content_display = content_display + " (사망 " + str(rec["deaths"]) + "명)"

    html = []
    html.append('<div class="m-card">')
    html.append('<div class="m-card-head" style="background:' + bg + ';">')
    html.append('<div class="m-card-head-top"><span class="m-badge" style="background:' + type_color + ';">' + acc_type + '</span></div>')
    html.append('<div class="m-date">' + date_display + '</div>')
    html.append('</div>')
    html.append('<div class="m-card-body">')
    html.append('<div class="m-field"><div class="m-field-label">📍 장소</div><div class="m-field-value">' + rec["location"] + '</div></div>')
    html.append('<div class="m-field"><div class="m-field-label">📝 내용</div><div class="m-field-value">' + content_display + '</div></div>')
    html.append('<div class="m-field-label">🛡️ 예방대책</div>')
    html.append('<div class="m-tip-box">⚠️ ' + tip_info["tip"] + '</div>')
    html.append('<div class="m-law-box">📌 ' + tip_info["law"] + '</div>')
    html.append('</div>')
    html.append('<a class="m-detail-btn" href="' + rec["detail_url"] + '" target="_blank">🔍 원문 자세히 보기</a>')
    html.append('</div>')
    return "".join(html)


carousel_html = '<div class="m-carousel">' + "".join(
    build_mobile_card_html(rec, idx) for idx, rec in enumerate(latest_records)
) + '</div>'
st.markdown(carousel_html, unsafe_allow_html=True)

# ------------------------------------------------------------------
# 통계 데이터 수집 (백그라운드에서 이미 병렬로 받아온 결과를 가져옴)
# ------------------------------------------------------------------
with st.spinner("통계 데이터를 불러오는 중..."):
    all_records_raw = _stats_future.result()

notice_count = sum(1 for r in all_records_raw if r["is_notice"])
all_records = [r for r in all_records_raw if not r["is_notice"]]

if all_records:
    df = pd.DataFrame(all_records).dropna(subset=["year"])
    df["year"] = df["year"].astype(int)

    current_year = datetime.now().year
    recent_years = [current_year - 2, current_year - 1, current_year]
    df_recent = df[df["year"].isin(recent_years)]

    total_acc = len(df_recent)
    total_deaths = int(df_recent["deaths"].sum())
    type_counts_recent = df_recent["type"].value_counts()
    top_type = type_counts_recent.idxmax() if not df_recent.empty else "-"
    top_type_color = TYPE_STYLE.get(top_type, "#8E44AD")

    st.markdown(
        '<div class="m-section-title">📊 중대재해 사망자 발생 누적 통계<br>'
        '<span class="m-section-sub">(' + str(recent_years[0]) + '년~' + str(recent_years[-1]) + '년)</span></div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="m-stat-grid">'
        '<div class="m-stat-card"><div class="m-stat-label">전체 건수</div><div class="m-stat-value" style="color:#1565C0;">' + "{:,}".format(total_acc) + '건</div></div>'
        '<div class="m-stat-card"><div class="m-stat-label">누적 사망자</div><div class="m-stat-value" style="color:#C62828;">' + "{:,}".format(total_deaths) + '명</div></div>'
        '<div class="m-stat-card"><div class="m-stat-label">최다 유형</div><div class="m-stat-value" style="color:' + top_type_color + '; font-size:16px;">' + top_type + '</div></div>'
        '</div>',
        unsafe_allow_html=True
    )

    year_group = df_recent.groupby("year").agg(
        accidents=("arno", "count"),
        deaths=("deaths", "sum")
    ).reset_index()

    max_bar_val = 1
    if not year_group.empty:
        max_bar_val = max(int(year_group["accidents"].max()), int(year_group["deaths"].max()), 1)

    death_list = year_group["deaths"].tolist()
    death_diff_labels = []
    for i, val in enumerate(death_list):
        if i == 0:
            death_diff_labels.append("")
        else:
            diff = int(val) - int(death_list[i - 1])
            if diff > 0:
                death_diff_labels.append("▲" + str(diff))
            elif diff < 0:
                death_diff_labels.append("▼" + str(abs(diff)))
            else:
                death_diff_labels.append("-")

    n_groups = len(year_group)
    single_width = 0.32
    line_x = [i + single_width / 2 for i in range(n_groups)]
    line_y = [v * 0.85 for v in death_list]

    fig_bar = go.Figure()
    fig_bar.add_trace(go.Bar(
        x=list(range(n_groups)), y=year_group["accidents"],
        name="사고건수", marker_color="#1565C0",
        text=year_group["accidents"], textposition="outside",
        textfont=dict(size=12, family="Arial Black", color="#FFFFFF"),
        width=single_width
    ))
    fig_bar.add_trace(go.Bar(
        x=list(range(n_groups)), y=year_group["deaths"],
        name="사망자수", marker_color="#C62828",
        text=year_group["deaths"], textposition="outside",
        textfont=dict(size=12, family="Arial Black", color="#FFFFFF"),
        width=single_width
    ))
    fig_bar.add_trace(go.Scatter(
        x=line_x, y=line_y,
        name="사망자 추이", mode="lines+markers+text",
        line=dict(color="#FFD600", width=3),
        marker=dict(size=8, color="#FFD600", symbol="circle"),
        text=death_diff_labels,
        textposition="middle right",
        textfont=dict(size=12, family="Arial Black", color="#FFD600"),
        showlegend=False
    ))

    fig_bar.update_layout(
        barmode="group",
        bargap=0.25,
        bargroupgap=0.12,
        font=dict(size=11, color="#FFFFFF"),
        paper_bgcolor="#0B2545",
        plot_bgcolor="#0B2545",
        xaxis=dict(
            title="", tickfont=dict(size=12, family="Arial Black", color="#FFFFFF"),
            tickmode="array",
            tickvals=list(range(n_groups)),
            ticktext=[str(y) for y in year_group["year"]],
            range=[-0.5, n_groups - 0.15],
            gridcolor="rgba(255,255,255,0.12)",
            zerolinecolor="rgba(255,255,255,0.25)"
        ),
        yaxis=dict(
            title="", tickfont=dict(size=10, color="#FFFFFF"),
            range=[0, max_bar_val * 1.35],
            gridcolor="rgba(255,255,255,0.12)",
            zerolinecolor="rgba(255,255,255,0.25)"
        ),
        legend=dict(font=dict(size=11, color="#FFFFFF"), orientation="h", x=0.5, xanchor="center", y=-0.14, yanchor="top"),
        height=300,
        margin=dict(t=40, b=10, l=10, r=45),
        dragmode=False
    )
    st.plotly_chart(fig_bar, use_container_width=True, config=CHART_CONFIG)

    top3 = type_counts_recent.head(3)
    max_val = int(top3.iloc[0]) if len(top3) > 0 else 1
    items_html = []
    for rank, (t_name, t_count) in enumerate(top3.items()):
        pct = int((t_count / max_val) * 100) if max_val else 0
        bar_color = TYPE_STYLE.get(t_name, "#34495E")
        items_html.append(
            '<div class="m-top-item">'
            '<div class="m-top-item-head"><span>' + str(rank + 1) + '위 · ' + t_name + '</span>'
            '<span>' + str(int(t_count)) + '건</span></div>'
            '<div class="m-top-bar-bg"><div class="m-top-bar-fill" style="width:' + str(pct) + '%; background:' + bar_color + ';"></div></div>'
            '</div>'
        )
    st.markdown(
        '<div class="m-top-wrap"><div class="m-top-title">🏆 재해유형 TOP3</div>' + "".join(items_html) + '</div>',
        unsafe_allow_html=True
    )

    type_counts_df = type_counts_recent.reset_index()
    type_counts_df.columns = ["type", "count"]
    fig_pie = px.pie(type_counts_df, names="type", values="count",
                      color="type", color_discrete_map=TYPE_STYLE, hole=0.4)
    fig_pie.update_traces(
        textfont=dict(size=12),
        textinfo="percent",
        textposition="outside",
        texttemplate="%{percent}"
    )
    fig_pie.update_layout(
        font=dict(size=11),
        legend=dict(font=dict(size=11), orientation="h", x=0.5, xanchor="center", y=-0.1, yanchor="top"),
        height=340,
        margin=dict(t=10, b=10, l=10, r=10)
    )
    st.plotly_chart(fig_pie, use_container_width=True, config=CHART_CONFIG)

    st.markdown('<div class="m-section-title">📋 최근 3년 중대재해 사망사례 전체 목록</div>', unsafe_allow_html=True)

    df_list = df_recent.sort_values("datetime", ascending=False)

    rows_html_list = ['<div class="m-list-wrap">']
    for _, r in df_list.iterrows():
        dt = r["datetime"]
        if pd.notna(dt):
            date_str = str(dt.year) + "." + str(dt.month) + "." + str(dt.day) + "(" + get_weekday_str(dt) + ")"
        else:
            date_str = "-"

        death_val = int(r["deaths"])
        content_short = r["content"][:50] + ("..." if len(r["content"]) > 50 else "")
        content_with_death = content_short + " (사망 " + str(death_val) + "명)"
        stripe_color = TYPE_STYLE.get(r["type"], "#34495E")

        item_html = (
            '<div class="m-list-item">'
            '<div class="m-list-stripe" style="background:' + stripe_color + ';"></div>'
            '<div class="m-list-main">'
            '<div class="m-list-top">'
            '<span class="m-list-date">' + date_str + ' · ' + r["location"] + '</span>'
            '<span class="m-list-type" style="background:' + stripe_color + ';">' + r["type"] + '</span>'
            '</div>'
            '<div class="m-list-content">' + content_with_death + '</div>'
            '</div>'
            '<a class="m-list-link" href="' + r["detail_url"] + '" target="_blank">원문 ›</a>'
            '</div>'
        )
        rows_html_list.append(item_html)
    rows_html_list.append('</div>')

    st.markdown("".join(rows_html_list), unsafe_allow_html=True)
else:
    st.warning("⚠️ 통계 데이터를 불러오지 못했습니다.")

# ------------------------------------------------------------------
# 하단 고정 새로고침 바
# ------------------------------------------------------------------
now_str = datetime.now().strftime("%m.%d %H:%M")
st.markdown(
    '<div class="m-bottom-bar">'
    '<div class="m-bottom-info">📡 실시간 연동 · 마지막 확인 ' + now_str + '</div>'
    '</div>',
    unsafe_allow_html=True
)
if st.button("🔄  새로고침", key="mobile_refresh", use_container_width=True):
    st.cache_data.clear()
    st.rerun()
