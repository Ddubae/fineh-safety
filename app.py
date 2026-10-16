import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import requests
import re
import concurrent.futures
from datetime import datetime
from urllib.parse import quote
import plotly.graph_objects as go
import plotly.express as px

st.set_page_config(page_title="중대재해 발생 알리미", layout="wide")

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
# PC-모바일 하이브리드 사이즈닝
# ------------------------------------------------------------------
MOBILE_SCALE_SCRIPT = """
<script>
(function() {
    var BASE_WIDTH = 1200;
    var MIN_SCALE = 0.34;
    var MAX_SCALE = 1;

    function applyScale() {
        try {
            var doc = window.parent.document;
            var container = doc.querySelector('[data-testid="stMainBlockContainer"]')
                          || doc.querySelector('.main .block-container');
            if (!container) return;

            var vw = window.parent.innerWidth;

            if (vw < 900) {
                var scale = vw / BASE_WIDTH;
                if (scale < MIN_SCALE) scale = MIN_SCALE;
                if (scale > MAX_SCALE) scale = MAX_SCALE;

                container.style.zoom = scale;
                container.style.width = (100 / scale) + '%';
                container.style.maxWidth = (100 / scale) + '%';

                var hblocks = doc.querySelectorAll('[data-testid="stHorizontalBlock"]');
                hblocks.forEach(function(el){ el.style.flexWrap = 'nowrap'; });
            } else {
                container.style.zoom = '';
                container.style.width = '';
                container.style.maxWidth = '';
            }
        } catch (e) {}
    }

    window.parent.addEventListener('resize', applyScale);
    window.parent.addEventListener('orientationchange', applyScale);
    setTimeout(applyScale, 300);
    setTimeout(applyScale, 1000);
    setInterval(applyScale, 2000);
})();
</script>
"""
components.html(MOBILE_SCALE_SCRIPT, height=0, width=0)

# ------------------------------------------------------------------
# 상수 / API 설정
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

RULE = "산업안전보건기준에 관한 규칙"

TYPE_SAFETY_TIPS = {
    "떨어짐/추락": {"tip": "안전대·안전난간 등 추락방지시설을 설치하고, 개구부는 덮개로 방호해야 합니다.",
                    "laws": [(RULE, "제42조", "추락의 방지"),
                             (RULE, "제43조", "개구부 등의 방호 조치")]},
    "끼임":       {"tip": "기계 가동 중 방호장치를 해제하지 말고, 정비·수리 시에는 반드시 전원을 차단해야 합니다.",
                    "laws": [(RULE, "제93조", "방호장치의 해체 금지"),
                             (RULE, "제92조", "정비 등의 작업 시의 운전정지 등")]},
    "부딪힘":     {"tip": "작업장 내 이동경로를 확보하고, 중장비·차량 운행구역에는 유도자를 배치해야 합니다.",
                    "laws": [(RULE, "제22조", "통로의 설치"),
                             (RULE, "제172조", "접촉의 방지 - 차량계 하역운반기계 유도자"),
                             (RULE, "제200조", "접촉 방지 - 차량계 건설기계 유도자")]},
    "질식/중독":  {"tip": "밀폐공간 작업 전 산소농도를 측정하고, 환기 및 감시인을 반드시 배치해야 합니다.",
                    "laws": [(RULE, "제619조의2", "산소 및 유해가스 농도의 측정"),
                             (RULE, "제620조", "환기 등"),
                             (RULE, "제623조", "감시인의 배치 등")]},
    "화재/폭발":  {"tip": "인화성 물질 취급 장소에서는 화기작업을 제한하고, 소화설비를 상시 점검해야 합니다.",
                    "laws": [(RULE, "제241조", "화재위험작업 시의 준수사항"),
                             (RULE, "제243조", "소화설비")]},
    "감전":       {"tip": "전기 기계·기구는 접지하고 누전차단기를 설치하며, 전기작업 전에는 전로를 차단해야 합니다.",
                    "laws": [(RULE, "제302조", "전기 기계·기구의 접지"),
                             (RULE, "제304조", "누전차단기에 의한 감전방지"),
                             (RULE, "제319조", "정전전로에서의 전기작업")]},
    "무너짐":     {"tip": "굴착면 기울기를 준수하고, 붕괴 우려 구간에는 흙막이 지보공을 설치해야 합니다.",
                    "laws": [(RULE, "제339조", "굴착면의 붕괴 등에 의한 위험방지"),
                             (RULE, "제340조", "굴착작업 시 위험방지")]},
    # [변경] 문서(작업계획서)·평가·보호구 제외 → 설치·출입금지 등 실제 작업 조치 조항
    "기타":       {"tip": "낙하·전도 위험 구간에는 방호망 등 방호설비를 설치하고, 위험구역에는 근로자 출입을 금지해야 합니다.",
                    "laws": [(RULE, "제14조", "낙하물에 의한 위험의 방지"),
                             (RULE, "제20조", "출입의 금지 등")]},
}

DATE_GRADIENT = ["#7A0000", "#B71C1C", "#D32F2F", "#EF5350", "#FFAB91", "#FFE0DC"]


# ------------------------------------------------------------------
# 법제처 조문 링크 - 조문별 링크 생성
# 예) https://www.law.go.kr/법령/산업안전보건기준에관한규칙/제22조
# ------------------------------------------------------------------
def law_url(law_name, article):
    return "https://www.law.go.kr/법령/" + quote(law_name.replace(" ", "")) + "/" + quote(article)


def law_rows_html(laws):
    groups = []
    for name, article, title in laws:
        if groups and groups[-1][0] == name:
            groups[-1][1].append((article, title))
        else:
            groups.append((name, [(article, title)]))

    parts = []
    for name, items in groups:
        parts.append('<div class="law-group-name">📌 ' + name + '</div>')
        parts.append('<div class="law-table">')
        for article, title in items:
            parts.append(
                '<div class="law-item">'
                '<span class="law-no">' + article + '</span>'
                '<span class="law-title">' + title + '</span>'
                '<a class="law-link" href="' + law_url(name, article) + '" target="_blank" rel="noopener">📖 법령 보기</a>'
                '</div>'
            )
        parts.append('</div>')
    return "".join(parts)


# ------------------------------------------------------------------
# 차트 고정용 설정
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
# 텍스트 정제 / 파싱 유틸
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
def fetch_all_for_stats(rows=500):
    items0, total = fetch_page(1, rows)
    all_records = [parse_record(it) for it in items0]

    if not total or total <= rows:
        return all_records

    remaining_pages = list(range(2, (total // rows) + 2))

    def _fetch(p):
        items, _ = fetch_page(p, rows)
        return [parse_record(it) for it in items]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        for result in executor.map(_fetch, remaining_pages):
            all_records.extend(result)

    return all_records


# ------------------------------------------------------------------
# CSS
# ------------------------------------------------------------------
css_style = """
<style>
body, .stApp { background-color: #F3F5F8; }

.stApp::before {
    content: "";
    position: fixed;
    inset: 0;
    z-index: 999999;
    pointer-events: none;
    border: 22px solid transparent;
    border-image: repeating-linear-gradient(
        45deg,
        #FFC400 0px, #FFC400 26px,
        #111111 26px, #111111 52px
    ) 22;
    box-shadow: inset 0 0 0 3px #111111, inset 0 0 18px rgba(0,0,0,0.35);
}
[data-testid="stMainBlockContainer"], .main .block-container {
    padding-top: 60px !important;
    padding-left: 56px !important;
    padding-right: 56px !important;
    padding-bottom: 70px !important;
}
@media (max-width: 900px) {
    .stApp::before { border-width: 10px; border-image-width: 10px; }
}

.main-title {
    font-size: 36px;
    font-weight: 800;
    color: #0B2545;
    margin-bottom: 6px;
    letter-spacing: -0.5px;
}
.main-desc-bar {
    background: linear-gradient(90deg, #0B2545, #1B3B6F);
    color: white;
    padding: 14px 22px;
    border-radius: 10px;
    font-size: 23px;
    font-weight: 700;
    margin-bottom: 16px;
    box-shadow: 0 3px 10px rgba(11,37,69,0.25);
}

.definition-box {
    background: #FFFFFF;
    border: 1px solid #E7EAEE;
    border-left: 6px solid #0B2545;
    border-radius: 10px;
    padding: 18px 22px;
    margin-bottom: 22px;
    box-shadow: 0 2px 8px rgba(15,30,60,0.06);
}
.definition-title {
    font-size: 25px;
    font-weight: 800;
    color: #0B2545;
    margin-bottom: 14px;
}
.definition-item {
    font-size: 20px;
    font-weight: 800;
    color: #222;
    line-height: 1.8;
    margin-bottom: 6px;
}
.definition-badge {
    display: inline-block;
    background: #0B2545;
    color: white;
    font-weight: 800;
    font-size: 17px;
    padding: 3px 11px;
    border-radius: 999px;
    margin-right: 10px;
}

.ticker-wrap {
    display: flex;
    align-items: stretch;
    background: #14171C;
    border-radius: 8px;
    overflow: hidden;
    margin-bottom: 26px;
}
.ticker-label {
    flex-shrink: 0;
    background: #C62828;
    color: #FFFFFF;
    font-size: 23px;
    font-weight: 900;
    padding: 18px 26px;
    display: flex;
    align-items: center;
    justify-content: center;
    white-space: nowrap;
    letter-spacing: 1px;
}
.ticker-scroll-area {
    flex: 1;
    overflow: hidden;
    white-space: nowrap;
    padding: 18px 0;
}
.ticker-move {
    display: inline-block;
    padding-left: 100%;
    animation: ticker-scroll 85s linear infinite;
    color: #F2C744;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: 0.2px;
}
@keyframes ticker-scroll {
    0%   { transform: translateX(0); }
    100% { transform: translateX(-100%); }
}

.acc-card {
    background: white;
    border-radius: 16px;
    box-shadow: 0 4px 16px rgba(15,30,60,0.10);
    margin-bottom: 24px;
    overflow: hidden;
    border: 1px solid #E7EAEE;
    display: flex;
    flex-direction: column;
}
.date-bar {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 140px;
    padding: 16px 20px;
    text-align: center;
    color: white !important;
}
.type-badge {
    position: absolute;
    top: 14px;
    left: 16px;
    display: inline-block;
    padding: 10px 22px;
    border-radius: 999px;
    color: white;
    font-size: 20px;
    font-weight: 900;
    letter-spacing: 0.4px;
    border: 1px solid rgba(255,255,255,0.6);
    background: rgba(0,0,0,0.25);
    white-space: nowrap;
    line-height: 1.3;
}
.date-text {
    font-size: 34px;
    font-weight: 900;
    line-height: 1.25;
}
.info-row {
    display: flex;
    border-bottom: 1px solid #EEF0F3;
}
.info-label {
    width: 104px;
    min-width: 104px;
    background: #0B2545;
    color: white;
    font-weight: 700;
    font-size: 20px;
    white-space: nowrap;
    display: flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 12px 4px;
}
.info-value {
    flex: 1;
    padding: 14px 18px;
    font-size: 21px;
    line-height: 1.6;
    color: #1a1a1a;
    display: flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    min-height: 46px;
}
.row-content .info-value { min-height: 86px; }
.row-tip .info-value { background: #FFF8E1; }

/* 관련법령: 위쪽 기준 정렬 (카드끼리 법령명·첫 줄 위치 일치) */
.row-law .info-value {
    background: #EAF1FB;
    flex-direction: column;
    align-items: stretch;
    justify-content: flex-start;
    text-align: left;
    gap: 0;
    padding: 12px 16px;
}
.law-group-name {
    font-size: 19px;
    font-weight: 800;
    color: #0B2545;
    text-align: center;
    word-break: keep-all;
    padding-bottom: 8px;
    border-bottom: 2px solid #1B3B6F;
}
/* 조항이 1줄이어도 3줄 높이 확보 → 카드 간 높이·버튼 위치 일치 */
.law-table {
    width: 100%;
    min-height: 162px;
}
/* 칸 너비 고정 (조항 130px | 제목 | 버튼 120px) */
.law-item {
    display: grid;
    grid-template-columns: 130px 1fr 120px;
    align-items: center;
    column-gap: 12px;
    padding: 10px 0;
    border-bottom: 1px solid #C9D6EA;
}
.law-item:last-child { border-bottom: none; }
.law-no {
    font-size: 19px;
    font-weight: 800;
    color: #0B2545;
    white-space: nowrap;
    text-align: left;
}
.law-title {
    font-size: 18px;
    font-weight: 700;
    color: #1B3B6F;
    line-height: 1.4;
    word-break: keep-all;
    text-align: left;
}
.tip-text {
    font-size: 20px;
    font-weight: 700;
    color: #8A6D00;
}
.law-link {
    justify-self: end;
    display: inline-block;
    background: #1B3B6F;
    color: #FFFFFF !important;
    padding: 5px 12px;
    border-radius: 6px;
    font-size: 16px;
    font-weight: 700;
    text-decoration: none !important;
    white-space: nowrap;
    line-height: 1.4;
}
.law-link:hover { background: #0B2545; }

.detail-btn-wrap {
    padding: 14px;
    text-align: center;
    margin-top: auto;
}
.detail-btn {
    display: inline-block;
    background: #0B2545;
    color: white !important;
    padding: 11px 24px;
    border-radius: 8px;
    text-decoration: none;
    font-weight: 700;
    font-size: 19px;
    white-space: nowrap;
}

.section-gap {
    height: 1px;
    background: #D5DAE1;
    margin: 70px 0 20px 0;
}

.stat-box {
    text-align: center;
    padding: 10px;
}
.stat-label {
    font-size: 22px;
    font-weight: 700;
    color: #333;
    margin-bottom: 6px;
    white-space: nowrap;
}
.stat-value {
    font-size: 40px;
    font-weight: 900;
}
.section-title {
    font-size: 36px;
    font-weight: 800;
    color: #0B2545;
    margin: 32px 0 16px 0;
    padding-left: 10px;
    border-left: 8px solid #0B2545;
}

.top3-wrap {
    display: flex;
    flex-direction: column;
    justify-content: center;
    height: 100%;
    gap: 20px;
    padding: 10px 20px;
}
.top3-title {
    font-size: 24px;
    font-weight: 800;
    color: #0B2545;
    margin-bottom: 8px;
}
.top3-item { }
.top3-item-head {
    display: flex;
    justify-content: space-between;
    font-size: 21px;
    font-weight: 700;
    margin-bottom: 5px;
    white-space: nowrap;
}
.top3-bar-bg {
    background: #E7EAEE;
    border-radius: 6px;
    height: 22px;
    overflow: hidden;
}
.top3-bar-fill {
    height: 100%;
    border-radius: 6px;
}

.full-table-wrap {
    max-height: 650px;
    overflow-y: auto;
    border: 1px solid #E7EAEE;
    border-radius: 10px;
}
.full-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 19px;
}
.full-table th {
    position: sticky;
    top: 0;
    background: #0B2545;
    color: white;
    text-align: center;
    padding: 12px 8px;
    font-size: 19px;
    white-space: nowrap;
}
.full-table td {
    padding: 10px 8px;
    border-bottom: 1px solid #EEE;
    text-align: center;
    vertical-align: middle;
    white-space: nowrap;
}
.full-table td.content-cell {
    text-align: left;
    white-space: normal;
}
.full-table .detail-link {
    color: white;
    background: #0B2545;
    padding: 6px 14px;
    border-radius: 6px;
    text-decoration: none;
    font-weight: 700;
    font-size: 17px;
    white-space: nowrap;
    display: inline-block;
}

/* [추가] 하단 데이터 출처 */
.source-box {
    background: #FFFFFF;
    border: 1px solid #E7EAEE;
    border-left: 6px solid #0B2545;
    border-radius: 10px;
    padding: 18px 22px;
    margin-top: 30px;
    box-shadow: 0 2px 8px rgba(15,30,60,0.06);
}
.source-title {
    font-size: 24px;
    font-weight: 800;
    color: #0B2545;
    margin-bottom: 12px;
}
.source-row {
    display: grid;
    grid-template-columns: 300px 1fr;
    column-gap: 16px;
    align-items: center;
    padding: 10px 0;
    border-bottom: 1px solid #EEF0F3;
}
.source-row:last-child { border-bottom: none; }
.source-item {
    font-size: 19px;
    font-weight: 800;
    color: #0B2545;
    word-break: keep-all;
}
.source-desc {
    font-size: 18px;
    font-weight: 600;
    color: #333;
    line-height: 1.5;
    word-break: keep-all;
}
.source-desc a {
    color: #1565C0 !important;
    font-weight: 700;
    text-decoration: underline;
}
</style>
"""
st.markdown(css_style, unsafe_allow_html=True)

# ------------------------------------------------------------------
# 헤더 / 정의 박스 / 티커
# ------------------------------------------------------------------
st.markdown('<div class="main-title">🚨 중대재해 발생 알리미</div>', unsafe_allow_html=True)
st.markdown('<div class="main-desc-bar">실시간 중대재해 발생 속보를 전하며, 누적 발생 통계를 제공합니다</div>', unsafe_allow_html=True)

definition_html = (
    '<div class="definition-box">'
    '<div class="definition-title">📌 중대재해 발생 정의</div>'
    '<div class="definition-item"><span class="definition-badge">1</span>사망자가 1명 이상 발생한 재해</div>'
    '<div class="definition-item"><span class="definition-badge">2</span>동일한 사고로 6개월 이상의 치료가 필요한 부상자가 동시에 2명 이상 발생한 재해</div>'
    '<div class="definition-item"><span class="definition-badge">3</span>동일한 유해요인으로 급성중독 등 직업성 질병자가 1년 이내에 3명 이상 발생한 재해</div>'
    '</div>'
)
st.markdown(definition_html, unsafe_allow_html=True)

latest_records, _ = fetch_latest(6)

if latest_records:
    ticker_parts = []
    for r in latest_records[:3]:
        dt = r["datetime"]
        date_str = ""
        if dt:
            date_str = "{:02d}월 {:02d}일 {:02d}:{:02d}".format(dt.month, dt.day, dt.hour, dt.minute)

        death_str = ""
        if r["deaths"]:
            death_str = "사망 " + str(r["deaths"]) + "명"

        short_content = smart_truncate(r["content"], 42)
        piece = "📢 " + date_str + " · " + r["location"] + " · " + short_content
        if death_str:
            piece += " (" + death_str + ")"
        ticker_parts.append(piece)

    ticker_text = "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;".join(ticker_parts)
    ticker_html = (
        '<div class="ticker-wrap">'
        '<div class="ticker-label">🔴 속보 알림</div>'
        '<div class="ticker-scroll-area"><div class="ticker-move">' + ticker_text + '</div></div>'
        '</div>'
    )
    st.markdown(ticker_html, unsafe_allow_html=True)

st.markdown('<div class="section-title">🚨 최근 발생 중대재해 사고</div>', unsafe_allow_html=True)

if not latest_records:
    st.warning("⚠️ 데이터를 불러오지 못했습니다.")
    if st.button("🔄 다시 시도"):
        st.cache_data.clear()
        st.rerun()
    st.stop()


def build_card_html(rec, idx):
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

    lines = []
    lines.append('<div class="acc-card">')
    lines.append('<div class="date-bar" style="background:' + bg + ';">')
    lines.append('<span class="type-badge" style="background:' + type_color + ';">' + acc_type + '</span>')
    lines.append('<span class="date-text">' + date_display + '</span>')
    lines.append('</div>')
    lines.append('<div class="info-row row-place"><div class="info-label">장소</div><div class="info-value">' + rec["location"] + '</div></div>')
    lines.append('<div class="info-row row-content"><div class="info-label">내용</div><div class="info-value">' + content_display + '</div></div>')
    lines.append('<div class="info-row row-tip"><div class="info-label">예방수칙</div><div class="info-value"><span class="tip-text">⚠️ ' + tip_info["tip"] + '</span></div></div>')
    lines.append('<div class="info-row row-law"><div class="info-label">관련법령</div><div class="info-value">'
                 + law_rows_html(tip_info["laws"]) +
                 '</div></div>')
    lines.append('<div class="detail-btn-wrap"><a class="detail-btn" href="' + rec["detail_url"] + '" target="_blank">🔍 원문 자세히 보기</a></div>')
    lines.append('</div>')
    return "".join(lines)


cols_per_row = 3
for row_start in range(0, len(latest_records), cols_per_row):
    row_records = latest_records[row_start:row_start + cols_per_row]
    cols = st.columns(cols_per_row)
    for i, rec in enumerate(row_records):
        idx = row_start + i
        with cols[i]:
            st.markdown(build_card_html(rec, idx), unsafe_allow_html=True)

# ------------------------------------------------------------------
# 통계 데이터 수집
# ------------------------------------------------------------------
with st.spinner("통계 데이터를 불러오는 중..."):
    all_records_raw = fetch_all_for_stats()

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

    st.markdown('<div class="section-gap"></div>', unsafe_allow_html=True)

    st.markdown('<div class="section-title">📊 중대재해 사망자 발생 누적 통계 (최근 3년: ' + str(recent_years[0]) + '년~' + str(recent_years[-1]) + '년)</div>', unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown('<div class="stat-box"><div class="stat-label">중대재해 전체 건수</div><div class="stat-value" style="color:#1565C0;">' + "{:,}".format(total_acc) + ' 건</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="stat-box"><div class="stat-label">누적 사망자수</div><div class="stat-value" style="color:#C62828;">' + "{:,}".format(total_deaths) + ' 명</div></div>', unsafe_allow_html=True)
    with c3:
        st.markdown('<div class="stat-box"><div class="stat-label">최다 발생 유형</div><div class="stat-value" style="color:' + top_type_color + '; font-size:28px;">' + top_type + '</div></div>', unsafe_allow_html=True)

    year_group = df_recent.groupby("year").agg(
        accidents=("arno", "count"),
        deaths=("deaths", "sum")
    ).reset_index()

    max_bar_val = 1
    if not year_group.empty:
        max_bar_val = max(int(year_group["accidents"].max()), int(year_group["deaths"].max()), 1)

    death_list = year_group["deaths"].tolist()
    death_display_labels = []
    for i, val in enumerate(death_list):
        if i == 0:
            death_display_labels.append(str(int(val)))
        else:
            diff = int(val) - int(death_list[i - 1])
            if diff > 0:
                death_display_labels.append(str(int(val)) + " (▲" + str(diff) + ")")
            elif diff < 0:
                death_display_labels.append(str(int(val)) + " (▼" + str(abs(diff)) + ")")
            else:
                death_display_labels.append(str(int(val)) + " (-)")

    n_groups = len(year_group)
    bar_group_gap = 0.2
    bar_gap = 0.15
    group_width = (1 - bar_group_gap)
    single_width = group_width * (1 - bar_gap) / 2
    line_x = [i + single_width / 2 for i in range(n_groups)]
    line_y = [v * 0.9 for v in death_list]

    fig_bar = go.Figure()
    fig_bar.add_trace(go.Bar(
        x=list(range(n_groups)), y=year_group["accidents"],
        name="사고건수", marker_color="#1565C0",
        text=year_group["accidents"], textposition="outside",
        textfont=dict(size=22, family="Arial Black", color="#000000"),
        width=single_width
    ))
    fig_bar.add_trace(go.Bar(
        x=list(range(n_groups)), y=year_group["deaths"],
        name="사망자수", marker_color="#C62828",
        text=death_display_labels, textposition="outside",
        textfont=dict(size=20, family="Arial Black", color="#000000"),
        width=single_width
    ))
    fig_bar.add_trace(go.Scatter(
        x=line_x, y=line_y,
        name="사망자 추이", mode="lines+markers",
        line=dict(color="#4A0000", width=4),
        marker=dict(size=11, color="#4A0000", symbol="circle"),
        showlegend=False
    ))

    fig_bar.update_layout(
        barmode="group",
        bargap=bar_group_gap,
        bargroupgap=bar_gap,
        font=dict(size=19),
        xaxis=dict(
            title="", tickfont=dict(size=21, family="Arial Black"),
            tickmode="array",
            tickvals=list(range(n_groups)),
            ticktext=[str(y) for y in year_group["year"]],
            range=[-0.5, n_groups - 0.5]
        ),
        yaxis=dict(title="", tickfont=dict(size=19), range=[0, max_bar_val * 1.18]),
        legend=dict(font=dict(size=21), orientation="h", x=1.0, xanchor="right", y=1.08, yanchor="bottom"),
        height=440,
        margin=dict(t=60, b=10)
    )
    st.plotly_chart(fig_bar, use_container_width=True, config=CHART_CONFIG)

    col_top3, col_pie = st.columns([1, 2])

    with col_top3:
        top3 = type_counts_recent.head(3)
        max_val = int(top3.iloc[0]) if len(top3) > 0 else 1
        items_html = []
        for rank, (t_name, t_count) in enumerate(top3.items()):
            pct = int((t_count / max_val) * 100) if max_val else 0
            bar_color = TYPE_STYLE.get(t_name, "#34495E")
            items_html.append(
                '<div class="top3-item">'
                '<div class="top3-item-head"><span>' + str(rank + 1) + '위 · ' + t_name + '</span>'
                '<span>' + str(int(t_count)) + '건</span></div>'
                '<div class="top3-bar-bg"><div class="top3-bar-fill" style="width:' + str(pct) + '%; background:' + bar_color + ';"></div></div>'
                '</div>'
            )
        top3_html = (
            '<div class="top3-wrap">'
            '<div class="top3-title">🏆 재해유형 TOP3</div>'
            + "".join(items_html) +
            '</div>'
        )
        st.markdown(top3_html, unsafe_allow_html=True)

    with col_pie:
        type_counts_df = type_counts_recent.reset_index()
        type_counts_df.columns = ["type", "count"]
        fig_pie = px.pie(type_counts_df, names="type", values="count",
                          color="type", color_discrete_map=TYPE_STYLE, hole=0.35)
        fig_pie.update_traces(
            textfont=dict(size=20),
            textinfo="percent",
            textposition="outside",
            texttemplate="%{percent}",
            domain=dict(x=[0, 0.60])
        )
        fig_pie.update_layout(
            font=dict(size=20),
            legend=dict(font=dict(size=21), x=0.78, y=0.5, xanchor="left", yanchor="middle"),
            height=480,
            margin=dict(t=50, b=70, l=20, r=150)
        )
        st.plotly_chart(fig_pie, use_container_width=True, config=CHART_CONFIG)

    st.markdown('<div class="section-title">📋 최근 3년 중대재해 사망사례 전체 목록</div>', unsafe_allow_html=True)

    df_list = df_recent.sort_values("datetime", ascending=False)

    rows_html_list = []
    for _, r in df_list.iterrows():
        dt = r["datetime"]
        if pd.notna(dt):
            date_str = str(dt.year) + "." + str(dt.month) + "." + str(dt.day) + "(" + get_weekday_str(dt) + ")"
        else:
            date_str = "-"

        death_val = int(r["deaths"])
        content_short = r["content"][:60] + ("..." if len(r["content"]) > 60 else "")
        content_with_death = content_short + " (사망 " + str(death_val) + "명)"

        row_html = (
            "<tr><td>" + date_str + "</td>"
            "<td>" + r["location"] + "</td>"
            "<td>" + r["type"] + "</td>"
            "<td>" + str(death_val) + "명</td>"
            "<td class='content-cell'>" + content_with_death + "</td>"
            "<td><a class='detail-link' href='" + r["detail_url"] + "' target='_blank'>🔍 원문 조회</a></td></tr>"
        )
        rows_html_list.append(row_html)

    table_html = (
        '<div class="full-table-wrap"><table class="full-table">'
        '<thead><tr><th>날짜</th><th>지역</th><th>유형</th><th>사망</th><th>내용</th><th>원문</th></tr></thead>'
        '<tbody>' + "".join(rows_html_list) + '</tbody></table></div>'
    )
    st.markdown(table_html, unsafe_allow_html=True)
else:
    st.warning("⚠️ 통계 데이터를 불러오지 못했습니다.")

st.markdown("---")
if st.button("🔄 데이터 새로고침"):
    st.cache_data.clear()
    st.rerun()

# ------------------------------------------------------------------
# [추가] 데이터 출처 (항목별)
# ------------------------------------------------------------------
SOURCE_LIST = [
    ("속보 알림 · 최근 발생 중대재해 사고",
     '한국산업안전보건공단(KOSHA) 중대재해 사고 속보 — '
     '<a href="https://www.data.go.kr" target="_blank" rel="noopener">공공데이터포털(data.go.kr)</a> Open API'),
    ("원문 자세히 보기 · 원문 조회",
     '<a href="https://portal.kosha.or.kr" target="_blank" rel="noopener">한국산업안전보건공단 안전보건포털(portal.kosha.or.kr)</a>'),
    ("사망자 발생 누적 통계 · 재해유형 · 전체 목록",
     '위 공공데이터포털 API 데이터를 바탕으로 이 앱에서 자체 집계 (사고 내용 키워드로 재해유형 분류)'),
    ("중대재해 발생 정의",
     '「중대재해 처벌 등에 관한 법률」 제2조 — '
     '<a href="' + law_url("중대재해 처벌 등에 관한 법률", "제2조") + '" target="_blank" rel="noopener">법제처 국가법령정보센터</a>'),
    ("예방수칙 · 관련법령",
     '「산업안전보건기준에 관한 규칙」 — '
     '<a href="https://www.law.go.kr" target="_blank" rel="noopener">법제처 국가법령정보센터(law.go.kr)</a>'),
]

source_rows = "".join(
    '<div class="source-row"><div class="source-item">' + item + '</div>'
    '<div class="source-desc">' + desc + '</div></div>'
    for item, desc in SOURCE_LIST
)
st.markdown(
    '<div class="source-box"><div class="source-title">📚 데이터 출처</div>' + source_rows + '</div>',
    unsafe_allow_html=True
)
