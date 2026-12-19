import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9))
LAWD_CD = os.environ.get("LAWD_CD", "41220")  # 경기도 평택시
TARGET_DONGS = ["칠원동", "지제동", "세교동", "동삭동"]
MONTHS_TO_FETCH = 6  # 최근 6개월 조회 (필요시 3~12로 조절)
MAX_DEALS = 300      # data.json에 저장할 최대 거래 건수
MAX_NEWS = 30        # 저장할 최대 뉴스 건수

MOLIT_SERVICE_KEY = os.environ.get("MOLIT_SERVICE_KEY", "").strip()
NAVER_CLIENT_ID = os.environ.get("NAVER_CLIENT_ID", "").strip()
NAVER_CLIENT_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "").strip()


def get_recent_months(base_dt: datetime, count: int) -> list[str]:
    months = []
    y, m = base_dt.year, base_dt.month
    for _ in range(count):
        months.append(f"{y}{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return months


def normalize_apt_name(raw_name: str) -> str:
    name = raw_name.strip()
    if "동문" in name and ("맘시티" in name or "디이스트" in name):
        match = re.search(r"([1-5])\s*단지", name)
        if match:
            return f"동문디이스트 {match.group(1)}단지"
    return name


def fetch_molit_month(deal_ymd: str) -> list[dict]:
    if not MOLIT_SERVICE_KEY:
        return []

    base_url = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"
    key_param = (
        MOLIT_SERVICE_KEY
        if "%" in MOLIT_SERVICE_KEY
        else urllib.parse.quote(MOLIT_SERVICE_KEY, safe="")
    )
    url = (
        f"{base_url}?serviceKey={key_param}"
        f"&LAWD_CD={LAWD_CD}&DEAL_YMD={deal_ymd}&pageNo=1&numOfRows=1000"
    )

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")

    root = ET.fromstring(raw)
    result_code = root.findtext(".//resultCode")
    if result_code and result_code not in ("00", "000"):
        result_msg = root.findtext(".//resultMsg") or "알 수 없는 API 오류"
        raise RuntimeError(f"MOLIT API 오류 ({result_code}): {result_msg}")

    items = []
    for item in root.findall(".//item"):
        def get_text(tag):
            el = item.find(tag)
            return el.text.strip() if el is not None and el.text else ""

        price_str = get_text("dealAmount").replace(",", "")
        if not price_str.isdigit():
            continue

        if get_text("cdealType") == "O":  # 해제 거래 제외
            continue

        year = get_text("dealYear")
        month = get_text("dealMonth").zfill(2)
        day = get_text("dealDay").zfill(2)
        dong = get_text("umdNm")
        apt_raw = get_text("aptNm")
        apt = normalize_apt_name(apt_raw)
        area = get_text("excluUseAr")
        floor = get_text("floor")

        items.append({
            "date": f"{year}.{month}.{day}",
            "dong": dong,
            "apt": apt,
            "area": area,
            "floor": floor,
            "price": int(price_str),
            "is_dongmun": "동문" in apt,
            "is_target": any(t in dong for t in TARGET_DONGS),
        })
    return items


def fetch_news() -> list[dict]:
    if not (NAVER_CLIENT_ID and NAVER_CLIENT_SECRET):
        print("[WARN] NAVER_CLIENT_ID 또는 NAVER_CLIENT_SECRET이 비어 있습니다.")
        return []

    keywords = ["평택 부동산", "평택 아파트", "지제역", "신촌지구", "수촌지구"]
    raw_items = []

    for kw in keywords:
        query = urllib.parse.quote(kw)
       url = f"https://naverapihub.apigw.ntruss.com/search/v1/news?query={query}&display={MAX_NEWS}&sort=date"
    req = urllib.request.Request(
            url,
            headers={
            "X-NCP-APIGW-API-KEY-ID": NAVER_CLIENT_ID,
            "X-NCP-APIGW-API-KEY": NAVER_CLIENT_SECRET,
        },
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_items.extend(data.get("items", []))
        except Exception as e:
            print(f"[WARN] '{kw}' 뉴스 조회 실패: {e}")

    news_list = []
    seen = set()
    for n in raw_items:
        title = (
            n.get("title", "")
            .replace("<b>", "")
            .replace("</b>", "")
            .replace("&quot;", '"')
            .replace("&amp;", "&")
            .strip()
        )
        link = (n.get("originallink") or n.get("link") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)

        pub_raw = (n.get("pubDate") or "").strip()
        pub_str = pub_raw
        ts = 0
        if pub_raw:
            try:
                dt = parsedate_to_datetime(pub_raw).astimezone(KST)
                pub_str = dt.strftime("%Y-%m-%d %H:%M")
                ts = dt.timestamp()
            except Exception:
                pass

        news_list.append({
            "title": title,
            "link": link,
            "pubDate": pub_str,
            "_ts": ts,
        })

    news_list.sort(key=lambda x: x["_ts"], reverse=True)
    return [
        {"title": x["title"], "link": x["link"], "pubDate": x["pubDate"]}
        for x in news_list[:MAX_NEWS]
    ]


def main():
    now = datetime.now(KST)
    month_list = get_recent_months(now, MONTHS_TO_FETCH)

    deals = []
    seen = set()
    for ym in month_list:
        try:
            for d in fetch_molit_month(ym):
                key = (d["date"], d["apt"], d["area"], d["floor"], d["price"])
                if key not in seen:
                    seen.add(key)
                    deals.append(d)
        except Exception as e:
            print(f"[WARN] {ym} 실거래 조회 실패: {e}")

    deals.sort(
        key=lambda x: (x["is_dongmun"], x["is_target"], x["date"], x["price"]),
        reverse=True,
    )

    dongmun_deals = [d for d in deals if d["is_dongmun"]]
    target_deals = dongmun_deals or [d for d in deals if d["is_target"]] or deals
    top_deal = max(target_deals, key=lambda x: x["price"]) if target_deals else None

    try:
        news = fetch_news()
    except Exception as e:
        print(f"[WARN] 뉴스 조회 실패: {e}")
        news = []

    oldest_ym = month_list[-1]
    newest_ym = month_list[0]
    payload = {
        "updated_at": now.strftime("%m.%d %H:%M"),
        "month_label": f"{oldest_ym[:4]}.{oldest_ym[4:]}~{newest_ym[4:]} 기준",
        "top_deal": top_deal,
        "deals": deals[:MAX_DEALS],
        "news": news,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"data.json 저장 완료 (전체 {len(deals)}건 중 {min(len(deals), MAX_DEALS)}건 저장, "
        f"동문 {len(dongmun_deals)}건, 뉴스 {len(news)}건)"
    )


if __name__ == "__main__":
    main()
