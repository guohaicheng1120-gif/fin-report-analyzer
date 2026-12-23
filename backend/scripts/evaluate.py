"""批量评估财报解析效果：输出识别的公司信息、各科目提取结果、校验结果与耗时。

用法：python scripts/evaluate.py samples/*.pdf
可选：在 samples/ground_truth.json 中填写人工核对的真实值，脚本会自动计算准确率。
格式：{"600519_2025.pdf": {"revenue": 170899152276.33, ...}}  （单位：元）
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.parser.financial_extractor import extract_financials  # noqa: E402
from app.parser.items import CORE_KEYS  # noqa: E402
from app.parser.pdf_reader import parse_document  # noqa: E402


def fmt(v):
    return "—" if v is None else f"{v / 1e8:,.2f}亿"


def main():
    files = []
    for pattern in sys.argv[1:] or ["samples/*.pdf"]:
        files.extend(glob.glob(pattern))
    gt_path = os.path.join(os.path.dirname(files[0]) if files else "samples", "ground_truth.json")
    ground_truth = json.load(open(gt_path, encoding="utf-8")) if os.path.exists(gt_path) else {}

    total_core, found_core, gt_total, gt_correct = 0, 0, 0, 0
    for path in sorted(files):
        t0 = time.time()
        doc = parse_document(path)
        t1 = time.time()
        res = extract_financials(path, doc.pages)
        t2 = time.time()
        name = os.path.basename(path)
        print("=" * 80)
        print(f"{name}: {doc.company_name} / {doc.full_name} / {doc.stock_code} / {doc.year}  共{doc.page_count}页")
        print(f"耗时：全文 {t1 - t0:.1f}s，报表提取 {t2 - t1:.1f}s；单位：{res.unit}；章节页码：{res.sections}")
        for key, v in res.values.items():
            flag = "*" if key in CORE_KEYS else " "
            print(f"  {flag} {v['name']:<24} 本期 {fmt(v['current']):>14}  上期 {fmt(v['previous']):>14}  [{v['source']}]")
        print("  校验：", [(c["name"], c["passed"]) for c in res.checks])
        core_found = sum(1 for k in CORE_KEYS if res.values[k]["current"] is not None)
        total_core += len(CORE_KEYS)
        found_core += core_found
        print(f"  核心科目提取：{core_found}/{len(CORE_KEYS)}")
        for key, truth in ground_truth.get(name, {}).items():
            gt_total += 1
            got = res.values[key]["current"]
            if got is not None and abs(got - truth) <= max(abs(truth) * 1e-4, 1):
                gt_correct += 1
            else:
                print(f"  ✗ {key}: 提取 {got}，真实 {truth}")
    print("=" * 80)
    if total_core:
        print(f"核心科目覆盖率：{found_core}/{total_core} = {found_core / total_core:.1%}")
    if gt_total:
        print(f"对照人工标注准确率：{gt_correct}/{gt_total} = {gt_correct / gt_total:.1%}")


if __name__ == "__main__":
    main()
