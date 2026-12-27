"""多 Sheet 格式化 Excel (.xlsx) 研报导出服务。"""
import io
from typing import Any, Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..llm import service as llm
from ..models import Report

_CUR_YI_MAP = {
    "CNY": "亿元",
    "USD": "亿美元",
    "HKD": "亿港元",
    "EUR": "亿欧元",
    "TWD": "亿新台币",
    "JPY": "亿日元",
    "GBP": "亿英镑",
    "DKK": "亿丹麦克朗",
}

_HEADER_FILL = PatternFill("solid", fgColor="1E3A8A")
_SUBHEADER_FILL = PatternFill("solid", fgColor="EFF6FF")
_HIGH_FILL = PatternFill("solid", fgColor="FEE2E2")
_MED_FILL = PatternFill("solid", fgColor="FEF3C7")
_OK_FILL = PatternFill("solid", fgColor="DCFCE7")

_HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
_TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color="0F172A")
_SECTION_FONT = Font(name="Microsoft YaHei", size=11, bold=True, color="1E3A8A")
_BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
_BOLD_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="0F172A")

_THIN = Side(border_style="thin", color="CBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _style_header(ws, row_idx: int, col_count: int):
    for c in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
    ws.row_dimensions[row_idx].height = 24


def _autofit(ws, max_width: int = 44):
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        best = 10
        for cell in col:
            val = "" if cell.value is None else str(cell.value)
            # 中文字符按约 1.8 宽估算
            width = sum(1.8 if ord(ch) > 127 else 1.0 for ch in val.split("\n")[0])
            best = max(best, min(max_width, int(width) + 3))
        ws.column_dimensions[col_letter].width = best


def _to_yi(v: Any):
    if v is None:
        return None
    try:
        return round(float(v) / 1e8, 4)
    except (TypeError, ValueError):
        return None


def _safe_text(val: Any) -> str:
    """清除 XML 非法控制字符并防范 Excel 公式注入（CWE-1236）。"""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    if val is None:
        return ""
    s = ILLEGAL_CHARACTERS_RE.sub("", str(val))
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return s


def build_report_xlsx(report: Report) -> bytes:
    """生成包含 5 个专业 Sheet 的 .xlsx 财务分析工作簿（兼容多币种与 AI 研报核验）。"""
    from ..analysis.indicators import compute_altman_z

    wb = Workbook()
    currency = ((report.financials or {}).get("currency") or "CNY").upper()
    yi_unit = _CUR_YI_MAP.get(currency, f"亿{currency}")

    # ------------------------------------------------------------------
    # Sheet 1: 概览与风险
    # ------------------------------------------------------------------
    ws1 = wb.active
    ws1.title = "概览与风险"
    ws1["A1"] = _safe_text(f"{report.company_name or report.filename} ({report.stock_code or '—'}) {report.year or ''} 年度财务分析工作簿")
    ws1["A1"].font = _TITLE_FONT
    ws1.merge_cells("A1:E1")
    ws1.row_dimensions[1].height = 28

    meta_rows = [
        ("公司全称", _safe_text(report.full_name or report.company_name or "—"), "股票代码", _safe_text(report.stock_code or "—")),
        ("报告年度", str(report.year or "—"), "原文页数", f"{report.page_count or '—'} 页"),
        ("原文单位", _safe_text(report.unit or "元"), "PDF解析 / 总耗时", f"{report.parse_seconds or '—'}s / {report.total_seconds or '—'}s"),
    ]
    for idx, (k1, v1, k2, v2) in enumerate(meta_rows, start=3):
        ws1.cell(idx, 1, k1).font = _BOLD_FONT
        ws1.cell(idx, 2, v1).font = _BODY_FONT
        ws1.cell(idx, 3, k2).font = _BOLD_FONT
        ws1.cell(idx, 4, v2).font = _BODY_FONT
        for c in range(1, 5):
            ws1.cell(idx, c).border = _BORDER
            if c in (1, 3):
                ws1.cell(idx, c).fill = _SUBHEADER_FILL

    # 五维能力评分 + Altman Z''-Score
    row = 7
    ws1.cell(row, 1, "一、五维综合能力评分与安全评级").font = _SECTION_FONT
    row += 1
    ws1.append(["维度", "得分 (0-100)", "说明"])
    _style_header(ws1, row, 3)
    scores = (report.indicators or {}).get("scores") or {}
    dim_map = [
        ("profitability", "盈利能力"),
        ("growth", "成长能力"),
        ("solvency", "偿债能力"),
        ("operation", "营运能力"),
        ("cashflow", "现金流质量"),
    ]
    for k, label in dim_map:
        row += 1
        ws1.cell(row, 1, label).font = _BODY_FONT
        val = scores.get(k)
        c_val = ws1.cell(row, 2, val if val is not None else "—")
        c_val.alignment = Alignment(horizontal="right")
        ws1.cell(row, 3, "综合百分制评分").font = _BODY_FONT
        for c in range(1, 4):
            ws1.cell(row, c).border = _BORDER

    z_info = (report.indicators or {}).get("altman_z") or {}
    if not z_info and report.financials:
        cur_map = {k: (v or {}).get("current") for k, v in ((report.financials or {}).get("items") or {}).items()}
        z_info = compute_altman_z(cur_map, is_financial=bool((report.indicators or {}).get("is_financial_company")))
    if z_info:
        row += 1
        ws1.cell(row, 1, "Altman Z″ 财务安全评分").font = _BOLD_FONT
        ws1.cell(row, 2, z_info.get("score") if z_info.get("score") is not None else "不适用").font = _BOLD_FONT
        ws1.cell(row, 3, _safe_text(f"{z_info.get('zone', '')} {z_info.get('summary') or z_info.get('reason') or ''}".strip())).font = _BODY_FONT
        for c in range(1, 4):
            ws1.cell(row, c).border = _BORDER

    # 会计恒等式校验
    row += 2
    ws1.cell(row, 1, "二、会计恒等式与数据勾稽校验").font = _SECTION_FONT
    row += 1
    ws1.cell(row, 1, "校验项目")
    ws1.cell(row, 2, "结果")
    ws1.cell(row, 3, "相对误差")
    _style_header(ws1, row, 3)
    for chk in (report.financials or {}).get("checks", []):
        row += 1
        ws1.cell(row, 1, chk.get("name", "")).font = _BODY_FONT
        passed = chk.get("passed")
        c_res = ws1.cell(row, 2, "通过" if passed is True else ("未通过" if passed is False else "待核对"))
        c_res.alignment = Alignment(horizontal="center")
        if passed is True:
            c_res.fill = _OK_FILL
        elif passed is False:
            c_res.fill = _HIGH_FILL
        ws1.cell(row, 3, chk.get("diff_pct") if chk.get("diff_pct") is not None else "—").font = _BODY_FONT
        for c in range(1, 4):
            ws1.cell(row, c).border = _BORDER

    # 风险信号
    row += 2
    ws1.cell(row, 1, "三、规则引擎识别的风险信号").font = _SECTION_FONT
    row += 1
    ws1.cell(row, 1, "等级")
    ws1.cell(row, 2, "类别")
    ws1.cell(row, 3, "风险标题")
    ws1.cell(row, 4, "详细说明")
    _style_header(ws1, row, 4)
    level_label = {"high": "高风险", "medium": "中风险", "low": "低风险"}
    risks: List[Dict[str, Any]] = report.risks or []
    if not risks:
        row += 1
        ws1.cell(row, 1, "无").font = _BODY_FONT
        ws1.cell(row, 4, "未识别出明显财务风险信号").font = _BODY_FONT
    else:
        for r in risks:
            row += 1
            lv = r.get("level", "low")
            c1 = ws1.cell(row, 1, level_label.get(lv, lv))
            c1.alignment = Alignment(horizontal="center")
            if lv == "high":
                c1.fill = _HIGH_FILL
            elif lv == "medium":
                c1.fill = _MED_FILL
            ws1.cell(row, 2, _safe_text(r.get("category", ""))).font = _BODY_FONT
            ws1.cell(row, 3, _safe_text(r.get("title", ""))).font = _BOLD_FONT
            c4 = ws1.cell(row, 4, _safe_text(r.get("detail", "")))
            c4.font = _BODY_FONT
            c4.alignment = Alignment(wrap_text=True)
            for c in range(1, 5):
                ws1.cell(row, c).border = _BORDER
    _autofit(ws1, max_width=52)

    # ------------------------------------------------------------------
    # Sheet 2: 三大财务报表
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet("三大财务报表")
    ws2.append(["报表类型", "会计科目", f"本期金额({yi_unit})", f"上期金额({yi_unit})", "同比变动(%)", "来源页码", "提取方式"])
    _style_header(ws2, 1, 7)
    ws2.freeze_panes = "A2"
    st_names = {"balance": "资产负债表", "income": "利润表", "cashflow": "现金流量表"}
    items = (report.financials or {}).get("items") or {}
    for item in items.values():
        if not isinstance(item, dict):
            continue
        raw_cur = item.get("current")
        raw_prev = item.get("previous")
        cur_yi = _to_yi(raw_cur)
        prev_yi = _to_yi(raw_prev)
        yoy = None
        if raw_cur is not None and raw_prev is not None and raw_prev != 0:
            yoy = round((float(raw_cur) - float(raw_prev)) / abs(float(raw_prev)) * 100, 2)
        ws2.append([
            st_names.get(item.get("statement"), ""),
            _safe_text(item.get("name", "")),
            cur_yi,
            prev_yi,
            yoy,
            f"第{item['page']}页" if item.get("page") else "—",
            _safe_text(item.get("source") or "—"),
        ])
        r_idx = ws2.max_row
        for c in range(1, 8):
            cell = ws2.cell(r_idx, c)
            cell.font = _BODY_FONT
            cell.border = _BORDER
            if c in (3, 4) and cell.value is not None:
                cell.number_format = "#,##0.00"
            elif c == 5 and cell.value is not None:
                cell.number_format = "0.00"
    _autofit(ws2)

    # ------------------------------------------------------------------
    # Sheet 3: 财务指标与杜邦分解
    # ------------------------------------------------------------------
    ws3 = wb.create_sheet("财务指标与杜邦")
    ws3.append(["指标分类", "指标名称", "本期数值", "上期数值", "单位", "适用性", "计算公式"])
    _style_header(ws3, 1, 7)
    ws3.freeze_panes = "A2"
    for ind in (report.indicators or {}).get("items", []):
        ws3.append([
            ind.get("category_name", ""),
            ind.get("name", ""),
            ind.get("value"),
            ind.get("previous"),
            ind.get("unit", ""),
            "适用" if ind.get("applicable", True) else (ind.get("na_reason") or "不适用"),
            ind.get("formula", ""),
        ])
        r_idx = ws3.max_row
        for c in range(1, 8):
            cell = ws3.cell(r_idx, c)
            cell.font = _BODY_FONT
            cell.border = _BORDER
            if c in (3, 4) and isinstance(cell.value, (int, float)):
                cell.number_format = "0.00"

    dupont = (report.indicators or {}).get("dupont") or {}
    if dupont:
        cur_d = dupont.get("current") or {}
        prev_d = dupont.get("previous") or {}
        r0 = ws3.max_row + 2
        ws3.cell(r0, 1, "杜邦分解（ROE = 销售净利率 × 总资产周转率 × 权益乘数）").font = _SECTION_FONT
        ws3.append(["杜邦因子", "本期", "上期", "单位"])
        _style_header(ws3, r0 + 1, 4)
        for label, key, unit in [
            ("总净资产收益率 (ROE)", "roe", "%"),
            ("归母净资产收益率 (ROE)", "roe_parent", "%"),
            ("销售净利率", "net_margin", "%"),
            ("总资产周转率", "asset_turnover", "次"),
            ("权益乘数", "equity_multiplier", "倍"),
        ]:
            ws3.append([label, cur_d.get(key), prev_d.get(key), unit])
            for c in range(1, 5):
                ws3.cell(ws3.max_row, c).border = _BORDER
                ws3.cell(ws3.max_row, c).font = _BODY_FONT
        ws3.append(["驱动因素归因", dupont.get("driver_summary", "")])
    _autofit(ws3, max_width=48)

    # ------------------------------------------------------------------
    # Sheet 4: 业务与关联方
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("业务与关联方")
    bp = report.business_profile or {}
    ws4.cell(1, 1, "主营业务概况").font = _SECTION_FONT
    ws4.cell(2, 1, _safe_text(bp.get("summary") or "尚未提取业务画像")).alignment = Alignment(wrap_text=True)
    ws4.merge_cells("A2:D2")
    ws4.row_dimensions[2].height = 42

    ws4.cell(4, 1, "核心产品 / 业务构成").font = _SECTION_FONT
    ws4.append(["产品 / 业务", "业务说明", "收入占比", "引用页码"])
    _style_header(ws4, 5, 4)
    for p in bp.get("products") or []:
        if not isinstance(p, dict):
            continue
        ws4.append([
            _safe_text(p.get("name", "")),
            _safe_text(p.get("description", "")),
            _safe_text(p.get("revenue_share", "—")),
            f"第{p['page']}页" if p.get("page") else "—",
        ])
        for c in range(1, 5):
            ws4.cell(ws4.max_row, c).border = _BORDER
            ws4.cell(ws4.max_row, c).font = _BODY_FONT

    r_rp = ws4.max_row + 2
    ws4.cell(r_rp, 1, "主要关联交易方").font = _SECTION_FONT
    ws4.append(["关联方名称", "关联关系", "交易内容与金额", "引用页码"])
    _style_header(ws4, r_rp + 1, 4)
    for rp in bp.get("related_parties") or []:
        if not isinstance(rp, dict):
            continue
        rel = rp.get("relationship") or rp.get("relation") or ""
        tx = rp.get("transaction_type") or rp.get("transaction") or ""
        amt = rp.get("amount") or ""
        ws4.append([
            _safe_text(rp.get("name", "")),
            _safe_text(rel),
            _safe_text(f"{tx} {amt}".strip()),
            f"第{rp['page']}页" if rp.get("page") else "—",
        ])
        for c in range(1, 5):
            ws4.cell(ws4.max_row, c).border = _BORDER
            ws4.cell(ws4.max_row, c).font = _BODY_FONT
    _autofit(ws4, max_width=50)

    # ------------------------------------------------------------------
    # Sheet 5: AI 智能研报与防幻觉核验
    # ------------------------------------------------------------------
    ws5 = wb.create_sheet("AI研报与核验")
    ws5.cell(1, 1, "AI 智能分析报告与引用一致性核验").font = _TITLE_FONT
    ws5.merge_cells("A1:D1")
    ws5.row_dimensions[1].height = 26

    ver = llm.verify_analysis_citations(
        report.analysis,
        (report.financials or {}).get("items"),
        (report.indicators or {}).get("items"),
        report.page_count,
        currency=currency,
    )
    ws5.cell(3, 1, "核验状态").font = _BOLD_FONT
    ws5.cell(3, 2, ver.get("status", "unverified")).font = _BODY_FONT
    ws5.cell(3, 3, "核验摘要").font = _BOLD_FONT
    ws5.cell(3, 4, ver.get("summary", "")).font = _BODY_FONT
    for c in range(1, 5):
        ws5.cell(3, c).border = _BORDER
        if c in (1, 3):
            ws5.cell(3, c).fill = _SUBHEADER_FILL

    ws5.cell(5, 1, "智能分析正文").font = _SECTION_FONT
    row_a = 6
    for para in (report.analysis or "尚未生成智能分析报告。").splitlines():
        if not para.strip():
            continue
        cell = ws5.cell(row_a, 1, _safe_text(para.strip()))
        cell.font = _BODY_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws5.merge_cells(start_row=row_a, start_column=1, end_row=row_a, end_column=4)
        row_a += 1
    ws5.column_dimensions["A"].width = 24
    ws5.column_dimensions["B"].width = 22
    ws5.column_dimensions["C"].width = 24
    ws5.column_dimensions["D"].width = 58

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_compare_xlsx(reports: List[Report]) -> bytes:
    """生成多公司/多年度横向对比 Excel 工作簿（含核心财务与比率对比 + 五维评分对比）。"""
    wb = Workbook()

    # Sheet 1: 核心财务数据与指标横向对比
    ws1 = wb.active
    ws1.title = "核心指标横向对比"
    ws1["A1"] = f"上市公司财报横向对比分析表（共 {len(reports)} 份）"
    ws1["A1"].font = _TITLE_FONT
    ws1.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(reports) + 1)
    ws1.row_dimensions[1].height = 28

    headers = ["指标 / 科目"] + [
        _safe_text(f"{r.company_name or r.filename} ({r.year or '—'}) [{((r.financials or {}).get('currency') or 'CNY').upper()}]")
        for r in reports
    ]
    ws1.append([])
    ws1.append(headers)
    _style_header(ws1, 3, len(headers))
    ws1.freeze_panes = "B4"

    fin_rows = [
        ("营业收入（亿原币）", "revenue"),
        ("净利润（亿原币）", "net_profit"),
        ("归母净利润（亿原币）", "parent_net_profit"),
        ("经营现金流净额（亿原币）", "operating_cash_flow"),
        ("资产总计（亿原币）", "total_assets"),
        ("所有者权益合计（亿原币）", "total_equity"),
    ]
    for label, key in fin_rows:
        row_vals = [label]
        for r in reports:
            f_items = (r.financials or {}).get("items") or {}
            v = (f_items.get(key) or {}).get("current")
            if key == "revenue" and v is None:
                v = (f_items.get("total_revenue") or {}).get("current")
            row_vals.append(round(v / 1e8, 2) if v is not None else None)
        ws1.append(row_vals)
        for c in range(1, len(headers) + 1):
            cell = ws1.cell(ws1.max_row, c)
            cell.font = _BOLD_FONT if c == 1 else _BODY_FONT
            cell.border = _BORDER
            if c > 1 and isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0.00"

    ind_rows = [
        ("毛利率 (%)", "gross_margin"),
        ("销售净利率 (%)", "net_margin"),
        ("净资产收益率 ROE (%)", "roe"),
        ("总资产收益率 ROA (%)", "roa"),
        ("资产负债率 (%)", "debt_ratio"),
        ("流动比率 (倍)", "current_ratio"),
        ("营业收入同比增速 (%)", "revenue_growth"),
        ("净利润同比增速 (%)", "net_profit_growth"),
        ("经营现金流/净利润 (倍)", "cash_to_profit"),
    ]
    ind_maps = [{x["key"]: x.get("value") for x in (r.indicators or {}).get("items", [])} for r in reports]
    for label, key in ind_rows:
        row_vals = [label] + [m.get(key) for m in ind_maps]
        ws1.append(row_vals)
        for c in range(1, len(headers) + 1):
            cell = ws1.cell(ws1.max_row, c)
            cell.font = _BOLD_FONT if c == 1 else _BODY_FONT
            cell.border = _BORDER
            if c > 1 and isinstance(cell.value, (int, float)):
                cell.number_format = "0.00"

    ws1.append(["风险信号数 (条)"] + [len(r.risks or []) for r in reports])
    for c in range(1, len(headers) + 1):
        cell = ws1.cell(ws1.max_row, c)
        cell.font = _BOLD_FONT if c == 1 else _BODY_FONT
        cell.border = _BORDER
    _autofit(ws1, max_width=32)

    # Sheet 2: 五维综合能力评分对比
    ws2 = wb.create_sheet("五维能力评分")
    ws2.append(headers)
    _style_header(ws2, 1, len(headers))
    ws2.freeze_panes = "B2"
    for key, label in [
        ("profitability", "盈利能力 (0-100)"),
        ("growth", "成长能力 (0-100)"),
        ("solvency", "偿债能力 (0-100)"),
        ("operation", "营运能力 (0-100)"),
        ("cashflow", "现金流质量 (0-100)"),
    ]:
        row_vals = [label] + [((r.indicators or {}).get("scores") or {}).get(key) for r in reports]
        ws2.append(row_vals)
        for c in range(1, len(headers) + 1):
            cell = ws2.cell(ws2.max_row, c)
            cell.font = _BOLD_FONT if c == 1 else _BODY_FONT
            cell.border = _BORDER
            if c > 1 and isinstance(cell.value, (int, float)):
                cell.number_format = "0.0"
    _autofit(ws2, max_width=32)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
