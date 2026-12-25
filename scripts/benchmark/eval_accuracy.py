"""A股跨行业财报解析准确率与性能批量评测脚本（毕业论文第 5 章实验数据自动生成）。

用法示例：
  1) 仅评测本地样例目录（离线秒跑）：
     python scripts/benchmark/eval_accuracy.py --dir backend/samples --out docs/benchmark_report.md

  2) 从巨潮资讯网自动拉取 10 家跨行业 A 股代表公司最新年报进行大规模评测：
     python scripts/benchmark/eval_accuracy.py --fetch --limit 10 --out docs/benchmark_report.md
"""
import argparse
import csv
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.analysis.indicators import compute_altman_z, detect_financial_company  # noqa: E402
from app.parser.financial_extractor import extract_financials  # noqa: E402
from app.parser.items import CORE_KEYS  # noqa: E402
from app.parser.pdf_reader import parse_document  # noqa: E402
from app.services.cninfo import download_pdf, list_annual_reports, search_stocks  # noqa: E402

CROSS_INDUSTRY_SAMPLES = [
    ("600519", "贵州茅台", "食品饮料/白酒"),
    ("300750", "宁德时代", "电力设备/新能源"),
    ("600050", "中国联通", "通信运营商"),
    ("002594", "比亚迪", "新能源汽车"),
    ("600887", "伊利股份", "乳品消费"),
    ("000333", "美的集团", "家用电器"),
    ("600276", "恒瑞医药", "生物医药"),
    ("002415", "海康威视", "电子安防"),
    ("601899", "紫金矿业", "有色金属"),
    ("600036", "招商银行", "金融/银行"),
]


def evaluate_pdf(pdf_path: Path, industry: str = "未分类") -> dict:
    t0 = time.perf_counter()
    doc = parse_document(str(pdf_path))
    result = extract_financials(str(pdf_path), doc.pages)
    elapsed = round(time.perf_counter() - t0, 2)

    cur = {k: v.get("current") for k, v in result.values.items()}
    is_fin = detect_financial_company(doc.company_name, doc.full_name, cur)

    # 金融企业天然不适用存货/流动资产/流动负债/营业成本等非金融科目
    fin_skip = {"current_assets", "current_liabilities", "inventory", "accounts_receivable", "operating_cost"} if is_fin else set()
    applicable_core = [k for k in CORE_KEYS if k not in fin_skip]
    found_core = [k for k in applicable_core if cur.get(k) is not None]
    coverage = round(len(found_core) / len(applicable_core) * 100, 1) if applicable_core else 0.0

    checked = [c for c in result.checks if c.get("passed") is not None]
    passed = [c for c in checked if c.get("passed") is True]
    z = compute_altman_z(cur, is_financial=is_fin)

    return {
        "file": pdf_path.name,
        "stock_code": doc.stock_code or "—",
        "company_name": doc.company_name or pdf_path.stem,
        "industry": industry,
        "year": doc.year or "—",
        "page_count": doc.page_count,
        "unit": result.unit,
        "parse_seconds": elapsed,
        "core_found": len(found_core),
        "core_total": len(applicable_core),
        "coverage_pct": coverage,
        "checks_passed": f"{len(passed)}/{len(checked)}",
        "all_checks_ok": len(checked) > 0 and len(passed) == len(checked),
        "altman_z": z.get("score") if z.get("applicable") else "N/A",
        "missing_keys": ", ".join(k for k in applicable_core if cur.get(k) is None) or "无",
    }


def write_reports(rows: list, out_md: Path, out_csv: Path):
    out_md.parent.mkdir(parents=True, exist_ok=True)
    if out_csv:
        with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    avg_cov = round(sum(r["coverage_pct"] for r in rows) / len(rows), 2)
    avg_sec = round(sum(r["parse_seconds"] for r in rows) / len(rows), 2)
    avg_pages = round(sum(r["page_count"] for r in rows) / len(rows), 1)
    chk_ok_rate = round(sum(1 for r in rows if r["all_checks_ok"]) / len(rows) * 100, 1)

    lines = [
        "# A股跨行业年报解析准确率与性能评测报告",
        "",
        f"- 样本数量：**{len(rows)} 份**",
        f"- 核心科目平均提取覆盖率：**{avg_cov}%**（任务书目标：≥ 90%）",
        f"- 会计恒等式全通过率：**{chk_ok_rate}%**",
        f"- 平均单份页数 / 纯 PDF 解析耗时：**{avg_pages} 页 / {avg_sec}s**",
        "",
        "| 代码 | 公司 | 行业 | 年度 | 页数 | 原文单位 | 解析耗时(s) | 核心科目提取 | 覆盖率(%) | 恒等式校验 | Altman Z'' | 缺失科目 |",
        "|---|---|---|---|---:|---|---:|---|---:|---|---:|---|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['stock_code']}` | {r['company_name']} | {r['industry']} | {r['year']} | {r['page_count']} "
            f"| {r['unit']} | {r['parse_seconds']} | {r['core_found']}/{r['core_total']} | **{r['coverage_pct']}%** "
            f"| {r['checks_passed']} | {r['altman_z']} | {r['missing_keys']} |"
        )
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n评测完成！平均核心科目覆盖率 = {avg_cov}%，平均解析耗时 = {avg_sec}s")
    print(f"Markdown 报告：{out_md}")
    if out_csv:
        print(f"CSV 数据表：{out_csv}")


def main():
    parser = argparse.ArgumentParser(description="A股财报解析准确率与性能批量评测")
    parser.add_argument("--dir", type=str, default="", help="评测本地 PDF 目录（例如 backend/samples）")
    parser.add_argument("--fetch", action="store_true", help="从巨潮资讯网实时下载跨行业代表公司最新年报进行评测")
    parser.add_argument("--limit", type=int, default=10, help="在线拉取公司数量上限（默认 10）")
    parser.add_argument("--out", type=str, default="docs/benchmark_report.md", help="输出 Markdown 报告路径")
    args = parser.parse_args()

    rows = []
    if args.dir:
        folder = Path(args.dir)
        for pdf in sorted(folder.glob("*.pdf")):
            print(f"[本地评测] {pdf.name} ...")
            rows.append(evaluate_pdf(pdf, industry="本地样本"))

    if args.fetch:
        with tempfile.TemporaryDirectory() as tmp:
            for code, name, industry in CROSS_INDUSTRY_SAMPLES[: args.limit]:
                try:
                    hits = search_stocks(code)
                    org_id = hits[0]["org_id"] if hits else ""
                    anns = list_annual_reports(code, org_id, limit=1)
                    if not anns:
                        print(f"[跳过] {code} {name}: 未查到年报")
                        continue
                    ann = anns[0]
                    pdf_bytes = download_pdf(ann["adjunct_url"])
                    p = Path(tmp) / f"{code}_{name}_{ann.get('year') or 'latest'}.pdf"
                    p.write_bytes(pdf_bytes)
                    print(f"[在线评测] {code} {name} ({industry}) ...")
                    rows.append(evaluate_pdf(p, industry=industry))
                except Exception as e:
                    print(f"[失败] {code} {name}: {e}")

    if not rows:
        print("未找到任何待评测 PDF，请指定 --dir 或 --fetch。")
        sys.exit(1)

    out_md = ROOT / args.out
    out_csv = out_md.with_suffix(".csv")
    write_reports(rows, out_md, out_csv)


if __name__ == "__main__":
    main()
