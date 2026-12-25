"""单页深度投资研究简报（自包含 HTML，可直接浏览器打印为 PDF 或用 Microsoft Word 打开）。"""
import html
import re
from datetime import datetime
from typing import Any, Dict, List

from ..llm import service as llm
from ..models import Report


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val))


def _md_to_simple_html(md: str) -> str:
    """轻量无外部依赖 Markdown -> 干净语义 HTML 渲染器（标题、加粗、无序列表、段落）。"""
    out: List[str] = []
    in_list = False
    for raw in (md or "").splitlines():
        line = raw.strip()
        if not line:
            if in_list:
                out.append("</ul>")
                in_list = False
            continue
        safe = _esc(line)
        safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
        if safe.startswith("### "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<h4>{safe[4:]}</h4>")
        elif safe.startswith("## "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<h3>{safe[3:]}</h3>")
        elif safe.startswith("# "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<h2>{safe[2:]}</h2>")
        elif safe.startswith("- ") or safe.startswith("* "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{safe[2:]}</li>")
        elif safe.startswith("&gt; "):
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<blockquote>{safe[5:]}</blockquote>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append(f"<p>{safe}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def build_report_html_brief(report: Report) -> bytes:
    """生成可直接打印/归档/用 Word 编辑的机构风格深度财务研究简报（.html）。"""
    fin = (report.financials or {}).get("items") or {}
    currency = ((report.financials or {}).get("currency") or "CNY").upper()
    ind_block = report.indicators or {}
    ind_items = ind_block.get("items") or []
    ind_map = {x["key"]: x for x in ind_items}
    scores = ind_block.get("scores") or {}
    dupont = (ind_block.get("dupont") or {}).get("current") or {}
    altman = ind_block.get("altman_z") or {}
    bp = report.business_profile or {}
    risks = report.risks or []
    checks = (report.financials or {}).get("checks") or []
    ver = llm.verify_analysis_citations(report.analysis, fin, ind_items, report.page_count, currency=currency)

    def fmt_amt(key: str) -> str:
        return llm.fmt_amount((fin.get(key) or {}).get("current"), currency)

    def fmt_ind(key: str) -> str:
        row = ind_map.get(key)
        if not row or row.get("value") is None:
            return "—"
        return f"{row['value']:.2f}{row.get('unit', '')}"

    score_bars = []
    for k, label in [
        ("profitability", "盈利能力"),
        ("growth", "成长能力"),
        ("solvency", "偿债能力"),
        ("operation", "营运能力"),
        ("cashflow", "现金流质量"),
    ]:
        sc = scores.get(k)
        pct = max(0, min(100, float(sc))) if sc is not None else 0
        sc_txt = f"{sc:.1f}" if sc is not None else "—"
        score_bars.append(
            f'<div class="bar-row"><span class="bar-lbl">{label}</span>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{pct}%"></div></div>'
            f'<span class="bar-val">{sc_txt}</span></div>'
        )

    fin_rows_html = []
    st_names = {"balance": "资产负债表", "income": "利润表", "cashflow": "现金流量表"}
    for key in [
        "revenue", "operating_cost", "operating_profit", "net_profit", "parent_net_profit",
        "operating_cash_flow", "investing_cash_flow", "financing_cash_flow",
        "cash", "total_assets", "total_liabilities", "total_equity",
    ]:
        item = fin.get(key)
        if not item:
            continue
        cur_s = llm.fmt_amount(item.get("current"), currency)
        prev_s = llm.fmt_amount(item.get("previous"), currency)
        pg = f"第{item['page']}页" if item.get("page") else "—"
        fin_rows_html.append(
            f"<tr><td>{st_names.get(item.get('statement'), '')}</td><td><strong>{_esc(item.get('name'))}</strong></td>"
            f"<td class='num'>{_esc(cur_s)}</td><td class='num'>{_esc(prev_s)}</td><td class='muted'>{_esc(pg)}</td></tr>"
        )

    ind_rows_html = []
    for r in ind_items:
        val_s = r.get("na_reason") or "不适用" if r.get("applicable") is False else (f"{r['value']:.2f}{r.get('unit', '')}" if r.get("value") is not None else "—")
        prev_s = "—" if r.get("applicable") is False else (f"{r['previous']:.2f}{r.get('unit', '')}" if r.get("previous") is not None else "—")
        ind_rows_html.append(
            f"<tr><td>{_esc(r.get('category_name'))}</td><td><strong>{_esc(r.get('name'))}</strong></td>"
            f"<td class='num'>{_esc(val_s)}</td><td class='num'>{_esc(prev_s)}</td><td class='muted'>{_esc(r.get('formula'))}</td></tr>"
        )

    risk_html = "".join(
        f"<div class='risk-item risk-{_esc(r.get('level', 'low'))}'><strong>[{_esc(r.get('category'))}] {_esc(r.get('title'))}</strong>：{_esc(r.get('detail'))}</div>"
        for r in risks
    ) or "<p class='muted'>规则引擎未识别出明显财务风险信号。</p>"

    prod_html = "".join(
        f"<tr><td><strong>{_esc(p.get('name'))}</strong></td><td>{_esc(p.get('revenue_share') or '未披露')}</td><td>{_esc(p.get('description'))}</td></tr>"
        for p in (bp.get("products") or [])[:8]
    )

    chk_html = " · ".join(
        f"{'✔' if c.get('passed') is True else ('✘' if c.get('passed') is False else '—')} {_esc(c.get('name'))}"
        for c in checks
    )

    title = f"{report.company_name or report.filename} ({report.stock_code or '—'}) {report.year or ''} 年度智能财务研究简报"
    gen_time = datetime.now().strftime("%Y-%m-%d %H:%M")

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>{_esc(title)}</title>
<style>
  body {{ font-family: "Microsoft YaHei", "PingFang SC", -apple-system, sans-serif; color: #1e293b; background: #f8fafc; margin: 0; padding: 24px; line-height: 1.65; }}
  .sheet {{ max-width: 960px; margin: 0 auto; background: #fff; padding: 32px 36px; border-radius: 12px; box-shadow: 0 4px 20px rgba(15,23,42,.08); }}
  .head {{ border-bottom: 2px solid #1e3a8a; padding-bottom: 14px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; }}
  .head h1 {{ margin: 0; font-size: 22px; color: #0f172a; }}
  .meta {{ color: #64748b; font-size: 12.5px; margin-top: 4px; }}
  .tag {{ display: inline-block; background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 22px; }}
  .kpi {{ background: #f8fafc; border: 1px solid #e2e8f0; border-top: 3px solid #2563eb; border-radius: 8px; padding: 10px 12px; }}
  .kpi .lbl {{ font-size: 12px; color: #64748b; }}
  .kpi .val {{ font-size: 18px; font-weight: 700; color: #0f172a; margin-top: 2px; }}
  h2.sec {{ font-size: 15px; color: #1e3a8a; border-left: 4px solid #2563eb; padding-left: 10px; margin: 22px 0 10px; }}
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
  .box {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; font-size: 13px; }}
  .bar-row {{ display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: 12.5px; }}
  .bar-lbl {{ width: 72px; color: #475569; }}
  .bar-track {{ flex: 1; height: 8px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, #3b82f6, #1d4ed8); }}
  .bar-val {{ width: 38px; text-align: right; font-weight: 600; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 6px; }}
  th, td {{ border: 1px solid #e2e8f0; padding: 7px 9px; text-align: left; }}
  th {{ background: #f1f5f9; color: #334155; font-weight: 600; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .muted {{ color: #64748b; }}
  .risk-item {{ padding: 8px 10px; border-radius: 6px; margin-bottom: 6px; font-size: 13px; }}
  .risk-high {{ background: #fef2f2; border-left: 3px solid #dc2626; }}
  .risk-medium {{ background: #fffbeb; border-left: 3px solid #d97706; }}
  .risk-low {{ background: #eff6ff; border-left: 3px solid #2563eb; }}
  .verify {{ background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; padding: 8px 12px; border-radius: 8px; font-size: 12.5px; margin-bottom: 12px; }}
  .ai-body {{ font-size: 13.5px; }}
  .ai-body h2, .ai-body h3, .ai-body h4 {{ color: #0f172a; margin: 14px 0 6px; }}
  .ai-body blockquote {{ margin: 8px 0; padding: 8px 12px; background: #f1f5f9; border-left: 3px solid #64748b; color: #475569; }}
  .foot {{ margin-top: 26px; padding-top: 12px; border-top: 1px solid #e2e8f0; font-size: 11.5px; color: #94a3b8; display: flex; justify-content: space-between; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ box-shadow: none; padding: 12px; }} }}
</style>
</head>
<body>
<div class="sheet">
  <div class="head">
    <div>
      <h1>{_esc(title)}</h1>
      <div class="meta">公司全称：{_esc(report.full_name or report.company_name)} · 报告币种：{_esc(currency)} · 页数：{_esc(report.page_count or '—')} · 校验：{chk_html}</div>
    </div>
    <span class="tag">智能财报分析系统 · 研究简报</span>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="lbl">营业收入</div><div class="val">{_esc(fmt_amt('revenue'))}</div></div>
    <div class="kpi"><div class="lbl">归母净利润</div><div class="val">{_esc(fmt_amt('parent_net_profit') if (fin.get('parent_net_profit') or {}).get('current') is not None else fmt_amt('net_profit'))}</div></div>
    <div class="kpi"><div class="lbl">经营现金流净额</div><div class="val">{_esc(fmt_amt('operating_cash_flow'))}</div></div>
    <div class="kpi"><div class="lbl">ROE / 资产负债率</div><div class="val">{_esc(fmt_ind('roe'))} / {_esc(fmt_ind('debt_ratio'))}</div></div>
  </div>

  <div class="grid2">
    <div class="box">
      <strong>五维综合能力评分（0~100）</strong>
      <div style="margin-top:8px">{''.join(score_bars)}</div>
    </div>
    <div class="box">
      <strong>杜邦分解与 Altman Z″ 安全评级</strong>
      <p style="margin:8px 0 4px">ROE ({_esc(dupont.get('roe'))}%) = 销售净利率 ({_esc(dupont.get('net_margin'))}%) × 总资产周转率 ({_esc(dupont.get('asset_turnover'))}次) × 权益乘数 ({_esc(dupont.get('equity_multiplier'))}倍)</p>
      <p class="muted" style="margin:4px 0">{_esc((ind_block.get('dupont') or {}).get('driver_summary') or '')}</p>
      <p style="margin:8px 0 0"><strong>Altman Z″：</strong>{_esc(altman.get('zone', '—'))}（{_esc(altman.get('score') if altman.get('applicable') else altman.get('reason'))}）</p>
    </div>
  </div>

  <h2 class="sec">一、主营业务与核心产品画像</h2>
  <div class="box">{_esc(bp.get('summary') or '暂未提取业务画像。')}</div>
  {f"<table><thead><tr><th>核心产品 / 服务</th><th>营收规模 / 占比</th><th>业务说明</th></tr></thead><tbody>{prod_html}</tbody></table>" if prod_html else ""}

  <h2 class="sec">二、三大财务报表核心科目摘要（原币种：{_esc(currency)}）</h2>
  <table>
    <thead><tr><th>报表</th><th>科目名称</th><th class="num">本期金额</th><th class="num">上期金额</th><th>来源页码</th></tr></thead>
    <tbody>{''.join(fin_rows_html)}</tbody>
  </table>

  <h2 class="sec">三、30 项财务指标体系明细</h2>
  <table>
    <thead><tr><th>分类</th><th>指标名称</th><th class="num">本期</th><th class="num">上期</th><th>计算公式</th></tr></thead>
    <tbody>{''.join(ind_rows_html)}</tbody>
  </table>

  <h2 class="sec">四、规则引擎识别的风险提示（{len(risks)} 条）</h2>
  {risk_html}

  <h2 class="sec">五、AI 智能深度分析报告</h2>
  <div class="verify"><strong>防幻觉一致性核验：</strong>{_esc(ver.get('summary'))}</div>
  <div class="ai-body">{_md_to_simple_html(report.analysis or '尚未生成智能分析报告。')}</div>

  <div class="foot">
    <span>生成时间：{gen_time} · 智能财报分析系统（上海大学通信工程毕业设计）</span>
    <span>仅供学习研究，不构成任何投资建议</span>
  </div>
</div>
</body>
</html>"""
    return doc.encode("utf-8")
