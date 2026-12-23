"""从巨潮资讯网下载 A 股年报 PDF（测试数据）。用法：python download_reports.py"""
import json
import os
import sys
import urllib.parse
import urllib.request

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "samples")

# (股票代码, orgId, 交易所列, 年份列表)
TARGETS = [
    ("600519", "gssh0600519", "sse", [2024, 2025]),
    ("000333", "gssz0000333", "szse", [2025]),
    ("600887", "gssh0600887", "sse", [2025]),
    ("002594", "gssz0002594", "szse", [2025]),
    ("300750", "GD165627", "szse", [2025]),
]


def query(code, org, column):
    body = urllib.parse.urlencode({
        "pageNum": 1, "pageSize": 30, "column": column, "tabName": "fulltext", "plate": "",
        "stock": f"{code},{org}", "searchkey": "", "secid": "", "category": "category_ndbg_szsh",
        "trade": "", "seDate": "", "sortName": "", "sortType": "", "isHLtitle": "true",
    }).encode()
    req = urllib.request.Request("http://www.cninfo.com.cn/new/hisAnnouncement/query", data=body, headers={
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8")).get("announcements") or []


def main():
    os.makedirs(OUT, exist_ok=True)
    only = sys.argv[1:]
    for code, org, column, years in TARGETS:
        if only and code not in only:
            continue
        anns = query(code, org, column)
        for year in years:
            for a in anns:
                t = a["announcementTitle"].replace("<em>", "").replace("</em>", "")
                if f"{year}年年度报告" in t and "摘要" not in t and "英文" not in t and "取消" not in t:
                    path = os.path.join(OUT, f"{code}_{year}.pdf")
                    if not os.path.exists(path):
                        url = "http://static.cninfo.com.cn/" + a["adjunctUrl"]
                        print("下载", t, url)
                        urllib.request.urlretrieve(url, path)
                    break
            else:
                print("未找到", code, year)


if __name__ == "__main__":
    main()
