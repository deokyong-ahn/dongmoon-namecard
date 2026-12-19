from email.utils import parsedate_to_datetime

def fetch_news() -> list[dict]:
    if not (NAVER_CLIENT_ID and NAVER_CLIENT_SECRET):
        print("[WARN] NAVER_CLIENT_ID 또는 NAVER_CLIENT_SECRET이 비어 있습니다.")
        return []

    keywords = ["평택 부동산", "평택 아파트", "지제역", "신촌지구", "수촌지구"]
    raw_items = []

    for kw in keywords:
        query = urllib.parse.quote(kw)
        url = f"https://openapi.naver.com/v1/search/news.json?query={query}&display=15&start=1&sort=date"
        req = urllib.request.Request(
            url,
            headers={
                "X-Naver-Client-Id": NAVER_CLIENT_ID,
                "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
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
