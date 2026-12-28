/**
 * 多角色自适应决策引擎（面向 小白选股 / 机构尽调 / 信贷风控 / 专业对比）：
 * 把冰冷的财务比率翻译成「可执行参考动作 + 10 万元大白话体感 + 加分/避坑清单 + 对比 PK 裁判结论」。
 * 所有输出严格基于已解析财报量化数据生成，仅作决策参考，不构成直接投资建议。
 */
import { fmtNum } from './format'

export function avgScore(scores = {}) {
  const vals = [scores.solvency, scores.profitability, scores.operation, scores.growth, scores.cashflow].filter(
    (v) => typeof v === 'number' && Number.isFinite(v)
  )
  return vals.length ? Math.round(vals.reduce((a, b) => a + b, 0) / vals.length) : 60
}

/**
 * 1. 小白选股决策评估（支持传入 Dashboard 公司摘要对象 或 ReportDetail 拆解后的指标对象）
 */
export function evaluateRetailDecision(item, valuation = null) {
  const roe = item?.roe ?? null
  const nm = item?.net_margin ?? null
  const gm = item?.gross_margin ?? null
  const dr = item?.debt_ratio ?? null
  const ctp = item?.cash_to_profit ?? null
  const revG = item?.revenue_growth ?? null
  const npG = item?.net_profit_growth ?? null
  const isFin = Boolean(item?.is_financial_company)
  const riskCount = item?.risk_count ?? 0
  const highRiskCount = item?.high_risk_count ?? 0
  const overall = avgScore(item?.scores)

  const valCode = valuation?.assessment?.rating_code || null // 'undervalued' | 'fair' | 'overvalued' | 'unknown'
  const divYield = valuation?.metrics?.dividend_yield ?? null

  // 基本面分级（green / yellow / red；高毛利低存货周转白马如白酒不应被单一周转率误判）
  let fundTier = 'yellow'
  if (highRiskCount > 0 || (roe != null && roe < 5) || (!isFin && dr != null && dr >= 78) || overall < 50) {
    fundTier = 'red'
  } else if (
    highRiskCount === 0 &&
    riskCount <= 2 &&
    (roe ?? 0) >= 14 &&
    (ctp == null || ctp >= 0.75) &&
    (overall >= 65 || ((roe ?? 0) >= 20 && (nm ?? 0) >= 15))
  ) {
    fundTier = 'green'
  }

  // 结合估值输出明确“参考动作”
  let actionTitle = '中性观察 · 加入备选对比'
  let actionHint = '基本面中规中矩，不急着下手，建议先和同行业龙头横向 PK 再决定。'
  let lightLabel = '🟡 黄灯 · 中性观察'
  let badgeClass = 'badge-medium'
  let tier = 'yellow'

  if (fundTier === 'red') {
    tier = 'red'
    lightLabel = '🔴 红灯 · 建议暂避'
    badgeClass = 'badge-high'
    actionTitle = '触发排雷红灯 · 新手建议先回避'
    actionHint =
      highRiskCount > 0
        ? `检测到 ${highRiskCount} 条高危财务风险信号，不确定性较大，新手切忌盲目抄底，先逐条核对下方避坑项。`
        : '当前盈利偏弱或负债压力偏高，安全边际不足，建议优先看绿灯标的。'
  } else if (fundTier === 'green') {
    tier = 'green'
    if (valCode === 'undervalued') {
      lightLabel = '🟢 绿灯 · 质优价廉'
      badgeClass = 'badge-done'
      actionTitle = '好公司 + 好价格 · 可重点分批关注'
      actionHint = '赚钱能力强、底子稳健，且当前估值处于历史/同行偏低区间，性价比较高（注意控制单票仓位、切忌一把梭）。'
    } else if (valCode === 'overvalued') {
      tier = 'yellow'
      lightLabel = '🟡 质优偏贵 · 等回调'
      badgeClass = 'badge-medium'
      actionTitle = '好公司但现在偏贵 · 先加自选等好价'
      actionHint = '公司本身质地很扎实，但目前股价估值偏高，追高容易买在山顶，更适合放进自选清单耐心等回调。'
    } else {
      lightLabel = '🟢 绿灯 · 优质白马'
      badgeClass = 'badge-done'
      actionTitle = '基本面扎实 · 适合放入核心观察清单'
      actionHint =
        valCode === 'fair'
          ? '公司质地优秀且估值处于合理区间，可作为稳健配置备选，建议结合个人风险偏好分批观察。'
          : '公司赚钱能力突出、现金流较稳健，点开「估值与行业对比」确认价格不贵后再作决定。'
    }
  } else if (valCode === 'undervalued') {
    lightLabel = '🟡 估值便宜 · 观察拐点'
    badgeClass = 'badge-low'
    actionTitle = '价格便宜但基本面一般 · 留意业绩拐点'
    actionHint = '估值处于偏低位置，但盈利或成长弹性偏平淡，需确认后续营收与利润没有继续下滑。'
  }

  // 「假如拿出 10 万元」大白话账本（把财务指标翻译成普通人的真实体感）
  const tenWanCards = [
    {
      title: '1. 公司帮股东赚钱能力',
      headline: roe != null ? `股东每投 100 元，一年净赚约 ${roe.toFixed(1)} 元` : '暂缺 ROE 数据',
      sub:
        roe == null
          ? '可查看利润表核实盈利情况'
          : roe >= 15
            ? '远超银行存款与绝大多数上市公司，属于印钞机级赚钱效率'
            : roe >= 8
              ? '明显跑赢银行理财，赚钱效率处于中上稳健水平'
              : '赚钱效率一般，投入产出比偏低',
      tone: roe != null && roe >= 15 ? 'good' : roe != null && roe < 6 ? 'warn' : 'neutral',
    },
    {
      title: '2. 赚的钱是不是真金白银',
      headline: ctp != null ? `账面每赚 1 元，真金白银回流 ${ctp.toFixed(2)} 元` : '现金回款待核对',
      sub:
        ctp == null
          ? '可进入财务数据核查经营现金流'
          : ctp >= 1
            ? '利润全部落袋为安，甚至先收款后发货，几乎无造假水分'
            : ctp >= 0.7
              ? '大部分利润都变成了真实回款，回款质量合格'
              : '不少利润还停留在“欠条（应收账款）”或仓库存货里，需多留个心眼',
      tone: ctp != null && ctp >= 0.9 ? 'good' : ctp != null && ctp < 0.6 ? 'warn' : 'neutral',
    },
    {
      title: '3. 家底欠债安不安全',
      headline: isFin
        ? '金融行业（靠吸储/资金周转经营）'
        : dr != null
          ? `公司每 100 元家底里，有 ${dr.toFixed(1)} 元是借来的`
          : '负债率待补充',
      sub: isFin
        ? '银行/保险天然高负债，不能用普通企业标准看，重点看盈利与风控'
        : dr == null
          ? '可查看资产负债表'
          : dr <= 45
            ? '家底很厚、几乎不怎么欠债，遇到行业寒冬也能稳稳扛过去'
            : dr <= 65
              ? '借钱比例适中，属于企业正常扩张经营范围'
              : '欠债比例偏高，如果遇到景气下行还债压力会比较大',
      tone: isFin ? 'neutral' : dr != null && dr <= 45 ? 'good' : dr != null && dr >= 70 ? 'warn' : 'neutral',
    },
    {
      title: '4. 假如投 10 万元分红/回报体感',
      headline:
        divYield != null && divYield > 0
          ? `按当前股息率，10 万元一年大约分红 ${Math.round(divYield * 1000).toLocaleString()} 元`
          : nm != null
            ? `公司每卖 100 元货物，纯赚 ${nm.toFixed(1)} 元`
            : '点开估值页可测算分红回报',
      sub:
        divYield != null && divYield > 0
          ? `当前股息率约 ${divYield.toFixed(2)}%${divYield >= 3 ? '，高于多数银行定期存款，适合吃息防身' : '，以成长增值为主、现金分红为辅'}`
          : gm != null
            ? `毛利率 ${gm.toFixed(1)}%${gm >= 40 ? '，说明产品很值钱、定价权强' : '，偏薄利多销或重投入型生意'}`
            : '点开「估值与行业对比」可查看最新股价、股息率与合理价位',
      tone: (divYield != null && divYield >= 3) || (nm != null && nm >= 18) ? 'good' : 'neutral',
    },
  ]

  // 买前必看：加分项 vs 避坑项
  const pros = []
  const cons = []
  if (roe != null && roe >= 15) pros.push(`盈利能力出众：净资产收益率达 ${roe.toFixed(1)}%，长期复利底子好`)
  if (gm != null && gm >= 40 && !isFin) pros.push(`产品护城河深：毛利率高达 ${gm.toFixed(1)}%，说明产品溢价能力强`)
  if (ctp != null && ctp >= 0.95) pros.push(`现金回款极实：净现比 ${ctp.toFixed(2)} 倍，赚到的都是真金白银`)
  if (!isFin && dr != null && dr <= 45) pros.push(`财务安全垫厚：资产负债率仅 ${dr.toFixed(1)}%，抗风险能力强`)
  if (revG != null && revG >= 10 && npG != null && npG >= 10) pros.push(`业绩双增：营收 (+${revG.toFixed(1)}%) 与净利润 (+${npG.toFixed(1)}%) 同步增长`)
  if (valCode === 'undervalued') pros.push('当前股价估值处于偏低区间，具备一定安全边际')
  if (divYield != null && divYield >= 3) pros.push(`股息回报可观：当前股息率 ${divYield.toFixed(2)}%，现金回馈大方`)

  if (highRiskCount > 0) cons.push(`存在 ${highRiskCount} 条高危财务预警信号，入场前务必逐条核对风险明细`)
  else if (riskCount >= 2) cons.push(`规则引擎检出 ${riskCount} 条中低风险提示，建议留意异常科目变动`)
  if (roe != null && roe < 8) cons.push(`盈利效率偏低：ROE 仅 ${roe.toFixed(1)}%，资金使用效率不突出`)
  if (ctp != null && ctp < 0.7) cons.push(`现金回款偏慢：净现比 ${ctp.toFixed(2)} 倍，需警惕应收账款或存货积压`)
  if (!isFin && dr != null && dr >= 68) cons.push(`负债杠杆偏重：资产负债率 ${dr.toFixed(1)}%，需重点关注偿债节奏`)
  if (npG != null && npG < -10) cons.push(`业绩承压：本期净利润同比下滑 ${Math.abs(npG).toFixed(1)}%，需确认是否为短期波动`)
  if (valCode === 'overvalued') cons.push('当前估值相对历史/同行偏贵，盲目追高短期回撤风险较大')

  if (!pros.length) pros.push('整体经营指标表现平稳，建议与同行业公司横向比较择优')
  if (!cons.length) cons.push('暂未发现突出财务硬伤，但仍需结合行业景气度与买入价格综合判断')

  return {
    tier,
    overall,
    lightLabel,
    badgeClass,
    actionTitle,
    actionHint,
    tenWanCards,
    pros: pros.slice(0, 4),
    cons: cons.slice(0, 4),
  }
}

/**
 * 2. 机构尽调立项核查评估（面向产业投资人 / 战略寻标）
 */
export function evaluateInvestorDecision(item, valuation = null, sustainability = null, businessProfile = null) {
  const s = item?.scores || {}
  const prof = s.profitability ?? 60
  const grow = s.growth ?? 60
  const cash = s.cashflow ?? 60
  const solv = s.solvency ?? 60
  const fit = Math.round(prof * 0.35 + cash * 0.25 + grow * 0.2 + solv * 0.2)
  const highRisk = item?.high_risk_count ?? 0

  let stageLabel = '纳入核心跟踪池'
  let badgeClass = 'badge-low'
  if (fit >= 76 && highRisk === 0) {
    stageLabel = '建议优先立项尽调'
    badgeClass = 'badge-done'
  } else if (fit < 58 || highRisk >= 2) {
    stageLabel = '审慎观望 · 核查隐患'
    badgeClass = 'badge-high'
  }

  const roe = item?.roe
  const gm = item?.gross_margin
  const nm = item?.net_margin
  const valRating = valuation?.assessment?.rating
  const relCnt = businessProfile?.related_parties?.length ?? null
  const prodCnt = businessProfile?.products?.length ?? null

  const checklist = [
    {
      label: '盈利护城河',
      status: (roe ?? 0) >= 15 ? 'pass' : (roe ?? 0) >= 8 ? 'warn' : 'fail',
      text: `ROE ${fmtNum(roe, '%')} · 毛利率 ${fmtNum(gm, '%')} · 净利率 ${fmtNum(nm, '%')}`,
    },
    {
      label: '多期持续造血',
      status: sustainability ? (sustainability.level === 'high' ? 'pass' : sustainability.level === 'medium' ? 'warn' : 'fail') : (cash >= 70 ? 'pass' : 'warn'),
      text: sustainability
        ? `可持续性 ${sustainability.score}/100（${sustainability.verdict}）`
        : `现金流评分 ${cash}/100 · 净现比 ${fmtNum(item?.cash_to_profit, ' 倍')}`,
    },
    {
      label: '估值安全边际',
      status: valRating === '低估' ? 'pass' : valRating === '高估' ? 'fail' : 'warn',
      text: valuation?.assessment
        ? `${valRating}（PE ${fmtNum(valuation.metrics?.pe_ttm, 'x')} · 行业中位 ${valuation.assessment.vs_industry_median_pct != null ? `${valuation.assessment.vs_industry_median_pct > 0 ? '+' : ''}${valuation.assessment.vs_industry_median_pct}%` : '—'}）`
        : '进入「估值与行业对比」核查价格安全边际与 DCF 内在价值',
    },
    {
      label: '商业模式与关联治理',
      status: businessProfile ? (relCnt != null && relCnt > 8 ? 'warn' : 'pass') : 'warn',
      text: businessProfile
        ? `已提取 ${prodCnt ?? 0} 类核心产品与 ${relCnt ?? 0} 项关联方线索，支持原文页码溯源`
        : '点击「业务与关联方」一键生成产业链、前五大客户供应商与关联方图谱',
    },
  ]

  return { fit, stageLabel, badgeClass, checklist }
}

/**
 * 3. 信贷风控与授信排雷评估（面向银行信贷 / 供应链赊销风控）
 */
export function evaluateRiskDecision(item) {
  const isFin = Boolean(item?.is_financial_company)
  const dr = item?.debt_ratio ?? null
  const cr = item?.current_ratio ?? null
  const ic = item?.interest_coverage ?? null
  const ctp = item?.cash_to_profit ?? null
  const riskCnt = item?.risk_count ?? 0
  const highRisk = item?.high_risk_count ?? 0
  const zScore = item?.altman_z_score ?? null
  const zLevel = item?.altman_z_level ?? null
  const solv = item?.scores?.solvency ?? 65

  let verdict = '审慎授信 · 核查附加条款'
  let badgeClass = 'badge-medium'
  let riskTier = 'medium'

  if (highRisk >= 2 || (!isFin && dr != null && dr >= 78) || (!isFin && ctp != null && ctp < 0.3 && (dr ?? 0) >= 65)) {
    verdict = '高危预警 · 建议从严排雷'
    badgeClass = 'badge-high'
    riskTier = 'high'
  } else if (highRisk === 0 && riskCnt <= 1 && (isFin || (dr == null || dr <= 58)) && (ctp == null || ctp >= 0.8)) {
    verdict = '信用优良 · 建议正常准入'
    badgeClass = 'badge-done'
    riskTier = 'safe'
  }

  const checklist = [
    {
      label: '资产负债率底线',
      status: isFin ? 'pass' : dr == null ? 'warn' : dr <= 55 ? 'pass' : dr <= 70 ? 'warn' : 'fail',
      text: isFin ? `金融主体（${fmtNum(dr, '%')}，适用资本充足率监管）` : `资产负债率 ${fmtNum(dr, '%')}（警戒线 70%）`,
    },
    {
      label: '短期偿债缓冲',
      status: isFin ? 'pass' : cr == null ? 'warn' : cr >= 1.5 ? 'pass' : cr >= 1.0 ? 'warn' : 'fail',
      text: isFin ? '金融业不适用流动比率' : `流动比率 ${fmtNum(cr, ' 倍')} · 利息保障 ${fmtNum(ic, ' 倍')}`,
    },
    {
      label: '现金流还本付息力',
      status: ctp == null ? 'warn' : ctp >= 0.9 ? 'pass' : ctp >= 0.5 ? 'warn' : 'fail',
      text: `净利润现金含量 ${fmtNum(ctp, ' 倍')}（${ctp != null && ctp >= 0.9 ? '造血能力强' : '需核查经营回款'}）`,
    },
    {
      label: 'Altman Z″ 破产预警',
      status: isFin ? 'pass' : zLevel === 'safe' ? 'pass' : zLevel === 'warning' ? 'warn' : zLevel === 'danger' ? 'fail' : 'warn',
      text: isFin ? '金融主体豁免 Z″ 模型' : zScore != null ? `Z″ = ${zScore}（安全阈值 > 2.60）` : '详见「指标与杜邦分解」页核查',
    },
    {
      label: '异常财务信号扫描',
      status: highRisk > 0 ? 'fail' : riskCnt > 0 ? 'warn' : 'pass',
      text: `共检出 ${riskCnt} 条（其中高危 ${highRisk} 条）`,
    },
  ]

  return { verdict, badgeClass, riskTier, solv, checklist }
}

/**
 * 4. 多公司横向对比 PK 裁判结论引擎（把冷冰冰的对比表翻译成“到底选谁”）
 */
export function evaluatePeerComparisonVerdict(items = [], viewMode = 'pro') {
  if (!items || items.length < 2) return null

  const pickBest = (fn, dir = 'max') => {
    const valid = items
      .map((it) => ({ it, val: fn(it) }))
      .filter((x) => typeof x.val === 'number' && Number.isFinite(x.val))
    if (!valid.length) return null
    valid.sort((a, b) => (dir === 'max' ? b.val - a.val : a.val - b.val))
    return valid[0]
  }

  const bestRoe = pickBest((i) => i.indicators?.roe, 'max')
  const bestCash = pickBest((i) => i.indicators?.cash_to_profit, 'max')
  const bestGrowth = pickBest((i) => i.indicators?.revenue_growth, 'max')
  const safestDebt = pickBest((i) => (i.is_financial_company ? null : i.indicators?.debt_ratio), 'min')
  const leastRisk = pickBest((i) => i.risk_count, 'min')
  const overallBest = pickBest((i) => avgScore(i.scores), 'max')

  const awards = []
  if (bestRoe) awards.push({ tag: '最会赚钱 (ROE)', winner: bestRoe.it.label, value: `${bestRoe.val.toFixed(1)}%` })
  if (bestCash) awards.push({ tag: '现金最扎实 (净现比)', winner: bestCash.it.label, value: `${bestCash.val.toFixed(2)} 倍` })
  if (safestDebt) awards.push({ tag: '负债最轻最稳', winner: safestDebt.it.label, value: `负债率 ${safestDebt.val.toFixed(1)}%` })
  if (bestGrowth && bestGrowth.val > 0) awards.push({ tag: '成长最快 (营收增速)', winner: bestGrowth.it.label, value: `+${bestGrowth.val.toFixed(1)}%` })

  let title = '横向对比综合裁判结论'
  let headline = ''
  const guides = []

  if (viewMode === 'retail') {
    title = '小白选股 PK 结论：这几家到底怎么选？'
    headline = overallBest
      ? `综合赚钱力、现金流与安全度来看，本次对比中「${overallBest.it.label}」综合质地排在首位（综合分 ${overallBest.val}/100）。`
      : '已为你提炼各家最突出的优势与风险差异，按你的风险偏好对号入座即可：'
    if (safestDebt) guides.push(`如果你求稳、怕踩雷：优先看「${safestDebt.it.label}」（负债率仅 ${safestDebt.val.toFixed(1)}%，安全垫最厚）`)
    if (bestRoe) guides.push(`如果你看重长期赚钱效率：优先看「${bestRoe.it.label}」（股东每投 100 元一年净赚 ${bestRoe.val.toFixed(1)} 元）`)
    if (bestGrowth && bestGrowth.val > 5 && bestGrowth.it.report_id !== bestRoe?.it.report_id) {
      guides.push(`如果你偏好高成长弹性：可重点跟踪「${bestGrowth.it.label}」（营收增速 +${bestGrowth.val.toFixed(1)}%）`)
    }
    const worstRisk = pickBest((i) => i.risk_count, 'max')
    if (worstRisk && worstRisk.val >= 2) {
      guides.push(`需要多留心：「${worstRisk.it.label}」触发了 ${worstRisk.val} 条风险提示，下手前记得先看它的排雷详情`)
    }
  } else if (viewMode === 'investor') {
    title = '机构尽调横向寻标结论'
    headline = overallBest
      ? `本次对比标的中，「${overallBest.it.label}」五维综合得分最高（${overallBest.val}/100），可作为行业优先对标基准。`
      : '以下为各候选标的在盈利护城河、成长动能与现金造血上的横向位次：'
    if (bestRoe) guides.push(`资本回报标杆：「${bestRoe.it.label}」（ROE ${bestRoe.val.toFixed(1)}%，净利率 ${fmtNum(bestRoe.it.indicators?.net_margin, '%')}）`)
    if (bestCash) guides.push(`自由现金造血最佳：「${bestCash.it.label}」（净现比 ${bestCash.val.toFixed(2)} 倍）`)
    if (bestGrowth) guides.push(`收入扩张领跑：「${bestGrowth.it.label}」（营收同比 ${bestGrowth.val > 0 ? '+' : ''}${bestGrowth.val.toFixed(1)}%）`)
  } else if (viewMode === 'risk') {
    title = '信贷风控横向排雷结论'
    const highestDebt = pickBest((i) => (i.is_financial_company ? null : i.indicators?.debt_ratio), 'max')
    headline = safestDebt
      ? `偿债安全度排序：「${safestDebt.it.label}」负债压力最低（${safestDebt.val.toFixed(1)}%），信用缓冲最充裕。`
      : '已按偿债安全垫与异常财务信号完成横向风险排查：'
    if (highestDebt && highestDebt.val >= 60) {
      guides.push(`重点授信核查对象：「${highestDebt.it.label}」资产负债率达 ${highestDebt.val.toFixed(1)}%，需重点复核短期偿债与利息覆盖`)
    }
    if (bestCash) guides.push(`还本付息造血最强：「${bestCash.it.label}」（净现比 ${bestCash.val.toFixed(2)} 倍）`)
    if (leastRisk) guides.push(`财务异常信号最少：「${leastRisk.it.label}」（仅 ${leastRisk.val} 条风险提示）`)
  } else {
    title = '多标的横向对比核心洞察'
    headline = overallBest
      ? `五维综合能力领跑标的：「${overallBest.it.label}」（综合均分 ${overallBest.val}/100），下表已用绿色星标标出每项指标的横向最优值。`
      : '下表已自动高亮每项财务指标的横向最优值，可结合下方多财报联合 AI 问答深挖差异原因。'
    if (bestRoe) guides.push(`盈利效率领先：${bestRoe.it.label}（ROE ${bestRoe.val.toFixed(1)}%）`)
    if (bestCash) guides.push(`盈利质量领先：${bestCash.it.label}（净现比 ${bestCash.val.toFixed(2)} 倍）`)
    if (safestDebt) guides.push(`财务结构最稳健：${safestDebt.it.label}（资产负债率 ${safestDebt.val.toFixed(1)}%）`)
  }

  return { title, headline, awards, guides }
}
