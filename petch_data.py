import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
LAWD_CD = os.environ.get("LAWD_CD", "41220")  # 경기도 평택시
TARGET_DONGS = ["칠원동", "지제동", "세교동", "동삭동"]  # 우선 노출 동
MOLIT_SERVICE_KEY = os.environ.get("MOLIT_SERVICE_KEY", "").strip()
NAVER_CLIENT_ID = os.environ.get("NAVER_CLIENT_ID", "").strip()
NAVER_CLIENT_SECRET = os.environ.get("NAVER_CLIENT_SECRET", "").strip()


def fetch_molit_month(deal_ymd: str) -> list[dict]:
    if not MOLIT_SERVICE_KEY:
        return []

    base_url = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
    # 이미 인코딩된 키와 디코딩된 키 모두 대응
    key_param = (
        MOLIT_SERVICE_KEY
        if "%" in MOLIT_SERVICE_KEY
        else urllib.parse.quote(MOLIT_SERVICE_KEY, safe="")
    )
    url = (
        f"{base_url}?serviceKey={key_param}"
        f"&LAWD_CD={LAWD_CD}&DEAL_YMD={deal_ymd}&pageNo=1&numOfRows=500"
    )

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")

    root = ET.fromstring(raw)
    items = []
    for item in root.findall(".//item"):
        def get_text(tag):
            el = item.find(tag)
            return el.text.strip() if el is not None and el.text else ""

        price_str = get_text("dealAmount").replace(",", "")
        if not price_str.isdigit():
            continue

        cancel_yn = get_text("cdealType")
        if cancel_yn == "O":  # 해제된 거래 제외
            continue

        year = get_text("dealYear")
        month = get_text("dealMonth").zfill(2)
        day = get_text("dealDay").zfill(2)
        dong = get_text("umdNm")
        apt = get_text("aptNm")
        area = get_text("excluUseAr")
        floor = get_text("floor")

        items.append({
            "date": f"{year}.{month}.{day}",
            "dong": dong,
            "apt": apt,
            "area": area,
            "floor": floor,
            "price": int(price_str),
            "is_target": any(t in dong for t in TARGET_DONGS),
        })
    return items


def fetch_news() -> list[dict]:
    if not (NAVER_CLIENT_ID and NAVER_CLIENT_SECRET):
        return []

    query = urllib.parse.quote("평택 지제역 부동산 아파트")
    url = f"https://openapi.naver.com/v1/search/news.json?query={query}&display=5&sort=date"
    req = urllib.request.Request(
        url,
        headers={
            "X-Naver-Client-Id": NAVER_CLIENT_ID,
            "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    news_list = []
    for n in data.get("items", []):
        title = n.get("title", "").replace("<b>", "").replace("</b>", "").replace("&quot;", '"')
        news_list.append({
            "title": title,
            "link": n.get("originallink") or n.get("link"),
            "pubDate": n.get("pubDate", "")[:16],
        })
    return news_list


def main():
    now = datetime.now(KST)
    this_ym = now.strftime("%Y%m")
    prev_month = (now.replace(day=1) - timedelta(days=1)).strftime("%Y%m")

    deals = []
    for ym in [this_ym, prev_month]:
        try:
            deals.extend(fetch_molit_month(ym))
        except Exception as e:
            print(f"[WARN] {ym} 실거래 조회 실패: {e}")

    # 관심 동(칠원/지제 등) 우선 + 최신 날짜순 정렬
    deals.sort(key=lambda x: (x["is_target"], x["date"], x["price"]), reverse=True)

    # 최근 30일(또는 조회된 전체) 최고가 뽑기
    target_deals = [d for d in deals if d["is_target"]] or deals
    top_deal = max(target_deals, key=lambda x: x["price"]) if target_deals else None

    try:
        news = fetch_news()
    except Exception as e:
        print(f"[WARN] 뉴스 조회 실패: {e}")
        news = []

    payload = {
        "updated_at": now.strftime("%m.%d %H:%M"),
        "month_label": f"{prev_month[:4]}.{prev_month[4:]}~{this_ym[4:]} 기준",
        "top_deal": top_deal,
        "deals": deals[:30],
        "news": news,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"data.json 저장 완료 (거래 {len(deals)}건, 뉴스 {len(news)}건)")


if __name__ == "__main__":
    main()