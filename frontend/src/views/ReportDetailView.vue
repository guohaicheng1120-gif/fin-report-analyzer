<template>
  <div>
    <div style="margin-bottom:14px" class="no-print">
      <router-link to="/">← 返回财报列表</router-link>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="reportLoading && !report" class="card muted">加载中…</div>
    <div v-else-if="!report" class="card muted">未能加载财报详情，请返回财报列表重试。</div>

    <template v-else>
      <!-- 头部摘要 -->
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap">
          <div>
            <h1 style="margin:0;font-size:22px">
              {{ report.company_name || report.filename }}
              <span v-if="report.stock_code" class="muted" style="font-weight:400">({{ report.stock_code }})</span>
              <span v-if="report.year" class="badge badge-done" style="margin-left:8px;vertical-align:middle">{{ report.year }} 财报</span>
            </h1>
            <div class="muted" style="margin-top:6px">
              {{ report.full_name || report.filename }}
              <span v-if="report.page_count"> · {{ report.page_count }} 页</span>
              <span v-if="report.unit"> · 原文单位：{{ report.unit }}</span>
              <span v-if="report.parse_seconds != null"> · PDF 解析 {{ report.parse_seconds }}s</span>
              <span v-if="report.total_seconds != null"> · 含 AI 总耗时 {{ report.total_seconds }}s</span>
            </div>
            <!-- 同公司历年财报一键切换条 -->
            <div v-if="siblingReports.length > 1" class="year-switch-bar no-print">
              <span class="muted" style="font-size:12px">切换年度：</span>
              <router-link
                v-for="sr in siblingReports"
                :key="sr.id"
                :to="`/reports/${sr.id}`"
                class="year-switch-pill"
                :class="{ active: String(sr.id) === String(report.id) }"
              >
                {{ sr.year || '—' }}年
              </router-link>
            </div>
          </div>
          <div class="detail-actions mobile-scroll-row no-print">
            <button v-if="report.status === 'done'" class="btn" @click="toggleFullSearch">
              {{ showFullSearch ? '收起全文检索' : '全文检索' }}
            </button>
            <button class="btn btn-primary" :disabled="report.status !== 'done' || reanalyzing" @click="onStartStreamReanalyze">
              {{ reanalyzing ? 'AI 流式生成中…' : '流式生成分析报告' }}
            </button>
            <button v-if="report.status === 'done'" class="btn" @click="onExportXlsx">导出 Excel(.xlsx)</button>
            <button v-if="report.status === 'done'" class="btn" @click="onExportHtml">研究简报(.html)</button>
            <a
              v-if="report.status === 'done' && report.financials?.sec_url"
              :href="report.financials.sec_url"
              target="_blank"
              rel="noopener noreferrer"
              class="btn"
            >
              SEC 官网原文 ↗
            </a>
            <button v-else-if="report.status === 'done'" class="btn" @click="onOpenPdf">原 PDF</button>
            <router-link v-if="report.stock_code" :to="{ path: '/compare', query: { code: report.stock_code } }" class="btn">
              趋势与同业对比
            </router-link>
            <button v-if="report.status === 'done'" class="btn" @click="onExportMd">导出报告(.md)</button>
            <button v-if="report.status === 'done'" class="btn m-hide" @click="onPrint">打印 / PDF</button>
          </div>
        </div>
        <!-- 财报全文关键词检索折叠面板 -->
        <Transition name="soft-fade">
        <div v-if="showFullSearch && report.status === 'done'" class="full-search-panel no-print">
          <form @submit.prevent="runFullSearch" style="display:flex;gap:8px;flex-wrap:wrap">
            <input
              v-model.trim="fullSearchQuery"
              type="text"
              class="search-input"
              style="flex:1;min-width:220px"
              placeholder="全文检索任意关键词（支持中文搜英文 10-K，如：分红、研发、关联交易、litigation）…"
            />
            <button type="submit" class="btn btn-primary btn-sm" :disabled="fullSearching || !fullSearchQuery">
              {{ fullSearching ? '检索中…' : '搜索全书' }}
            </button>
          </form>
          <div v-if="fullSearchRes" style="margin-top:10px">
            <div class="muted" style="font-size:12px;margin-bottom:6px">
              共命中 <strong>{{ fullSearchRes.total }}</strong> 页
              <span v-if="fullSearchRes.mode === 'bilingual_bm25'" class="badge badge-low" style="margin-left:6px">双语语义扩展检索</span>
              （点击任意页码直接滑出原件并荧光高亮定位）
            </div>
            <div v-if="!fullSearchRes.hits.length" class="muted" style="font-size:13px">未在全文中找到与“{{ fullSearchRes.query }}”匹配的内容。</div>
            <div v-else class="full-search-list">
              <div
                v-for="h in fullSearchRes.hits"
                :key="h.page"
                class="full-search-item"
                @click="openPage(h.page, fullSearchRes.query)"
              >
                <span class="cite-link-btn" style="flex-shrink:0">📄 第 {{ h.page }} 页</span>
                <span class="full-search-snippet">{{ h.snippet }}</span>
              </div>
            </div>
          </div>
        </div>
        </Transition>
      </div>

      <div v-if="report.status !== 'done'" class="alert alert-info">
        当前状态：<strong>{{ report.progress }}</strong>（{{ report.status }}），页面将自动刷新…
      </div>

      <template v-else>
        <!-- 非专业模式下的角色专属决策卡（专业模式默认纯净原样呈现） -->
        <Transition name="soft-fade" mode="out-in">
          <!-- 1. 小白选股决策模式：明确参考动作 + 10 万元大白话账本 + 买前加分/避坑清单 -->
          <div v-if="isRetail" key="rd-retail" class="card persona-brief-card retail-decision-card no-print">
            <div class="card-title" style="flex-wrap:wrap;margin-bottom:10px">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                <span>小白一页决策指南 · {{ report.company_name }}</span>
                <span class="badge" :class="retailDecision.badgeClass">{{ retailDecision.lightLabel }}</span>
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap">
                <button
                  type="button"
                  class="btn btn-primary btn-sm"
                  :disabled="reanalyzing"
                  @click="onStartPlainAi"
                >
                  {{ reanalyzing ? 'AI 解读生成中…' : '一键生成小白大白话 AI 解读' }}
                </button>
                <router-link :to="{ path: '/compare', query: { ids: String(report.id) } }" class="btn btn-sm">和同行 PK →</router-link>
              </div>
            </div>

            <div class="retail-action-banner" :class="`ra-${retailDecision.tier}`">
              <div class="ra-title">决策参考：{{ retailDecision.actionTitle }}</div>
              <div class="ra-desc">{{ retailDecision.actionHint }}</div>
            </div>

            <div class="muted" style="font-size:12px;font-weight:600;margin:12px 0 8px;color:var(--text-secondary)">
              假如把这家公司当成自家生意（或拿出 10 万元投资）的大白话账本：
            </div>
            <div class="persona-brief-grid">
              <div v-for="card in retailDecision.tenWanCards" :key="card.title" class="persona-brief-box" :class="`pb-${card.tone}`">
                <div class="muted" style="font-size:11.5px">{{ card.title }}</div>
                <div class="pb-headline">{{ card.headline }}</div>
                <div class="persona-brief-text">{{ card.sub }}</div>
              </div>
            </div>

            <div class="procon-grid">
              <div class="procon-box pro-box">
                <div class="procon-title">✅ 买前加分项（值得看重的亮点）</div>
                <ul>
                  <li v-for="(p, i) in retailDecision.pros" :key="i">{{ p }}</li>
                </ul>
              </div>
              <div class="procon-box con-box">
                <div class="procon-title">⚠️ 买前避坑 / 需留意的点</div>
                <ul>
                  <li v-for="(c, i) in retailDecision.cons" :key="i">{{ c }}</li>
                </ul>
              </div>
            </div>

            <div class="muted" style="font-size:11.5px;margin-top:10px">
              已优先保留通俗解读、估值与问答页签；原始三大表与公式明细可点顶部「返回专业全量模式」查看。本结论基于公开财报量化规则推理，仅供学习与决策参考，不构成投资建议。
            </div>
          </div>

          <!-- 2. 机构尽调模式：立项建议 + 四维尽调核查清单 -->
          <div v-else-if="isInvestor" key="rd-investor" class="card persona-brief-card no-print">
            <div class="card-title" style="flex-wrap:wrap;margin-bottom:10px">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                <span>机构立项尽调核查卡 · {{ report.company_name }}</span>
                <span class="badge" :class="investorDecision.badgeClass">{{ investorDecision.stageLabel }}（匹配度 {{ investorDecision.fit }}/100）</span>
              </div>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                <router-link :to="{ path: '/compare', query: { ids: String(report.id) } }" class="btn btn-sm">去同业横向对比 →</router-link>
                <button type="button" class="btn btn-primary btn-sm" @click="switchTab('business')">看产业链与关联方</button>
              </div>
            </div>
            <p class="persona-brief-lead">{{ investorBrief.moatSummary }}</p>
            <div class="persona-brief-grid">
              <div v-for="chk in investorDecision.checklist" :key="chk.label" class="persona-brief-box">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                  <span class="muted" style="font-size:12px">{{ chk.label }}</span>
                  <span class="chk-dot" :class="`chk-${chk.status}`">{{ chk.status === 'pass' ? '达标' : chk.status === 'warn' ? '关注' : '偏弱' }}</span>
                </div>
                <div class="persona-brief-text">{{ chk.text }}</div>
              </div>
            </div>
          </div>

          <!-- 3. 风控信贷模式：授信准入结论 + 五道偿债安全底线核查 -->
          <div v-else-if="isRisk" key="rd-risk" class="card persona-brief-card no-print">
            <div class="card-title" style="flex-wrap:wrap;margin-bottom:10px">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
                <span>信贷授信与排雷底线审查卡</span>
                <span class="badge" :class="riskDecision.badgeClass">{{ riskDecision.verdict }}</span>
              </div>
              <span class="badge" :class="altmanBadgeClass">
                {{ altmanZ?.applicable ? `Altman Z″ = ${altmanZ.score} · ${altmanZ.zone}` : (isFinancialCompany ? '金融业适用资本监管框架' : '偿债核查') }}
              </span>
            </div>
            <div class="risk-check-grid">
              <div v-for="chk in riskDecision.checklist" :key="chk.label" class="persona-brief-box">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px">
                  <span class="muted" style="font-size:12px">{{ chk.label }}</span>
                  <span class="chk-dot" :class="`chk-${chk.status}`">{{ chk.status === 'pass' ? '安全' : chk.status === 'warn' ? '警惕' : '红线' }}</span>
                </div>
                <div class="persona-brief-text">{{ chk.text }}</div>
              </div>
            </div>
          </div>
        </Transition>

        <!-- 标签栏（移动端吸顶横向滑动） -->
        <div class="tabs sticky-tabs no-print">
          <button
            v-for="t in visibleTabs"
            :key="t.key"
            class="tab-btn"
            :class="{ active: activeTab === t.key }"
            @click="switchTab(t.key)"
          >
            {{ t.label }}
          </button>
        </div>

        <Transition name="tab-soft" mode="out-in">
        <!-- Tab 1: 概览与风险 -->
        <div v-if="activeTab === 'overview'" key="overview">
          <!-- 核心投资决策红绿灯速览卡（直击任务书核心：能否持续赚钱？股价是否偏贵？财务是否安全？） -->
          <div class="decision-strip" v-if="report.stock_code">
            <div class="decision-card" @click="goTabOrFallback('sustainability', 'analysis')">
              <div class="decision-head">
                <span class="decision-q">① 能否持续赚钱？</span>
                <span
                  class="badge"
                  :class="sustainability ? (sustainability.level === 'high' ? 'badge-done' : sustainability.level === 'medium' ? 'badge-medium' : 'badge-high') : 'badge-low'"
                >
                  {{ sustainability ? `${sustainability.score}/100` : (susLoading ? '评估中…' : '点击评估') }}
                </span>
              </div>
              <div class="decision-verdict">
                {{ sustainability ? sustainability.verdict : '汇总近 3~5 年盈利与现金流匹配度' }}
              </div>
              <div class="decision-sub">
                <template v-if="sustainability">
                  {{ sustainability.years.length }} 年样本 · 营收复合增速 {{ fmtNum(sustainability.revenue_cagr, '%') }} · 累计净现比 {{ fmtNum(sustainability.cumulative_cash_to_profit, '倍') }}
                </template>
                <template v-else>查看盈利可持续性四维核查 →</template>
              </div>
            </div>

            <div v-if="!isRisk" class="decision-card" @click="goTabOrFallback('valuation', 'overview')">
              <div class="decision-head">
                <span class="decision-q">② 股价是否偏贵？</span>
                <span
                  class="badge"
                  :class="valuation ? (valuation.assessment.rating_code === 'undervalued' ? 'badge-done' : valuation.assessment.rating_code === 'fair' ? 'badge-low' : valuation.assessment.rating_code === 'overvalued' ? 'badge-high' : 'badge-medium') : 'badge-low'"
                >
                  {{ valuation ? valuation.assessment.rating : (valLoading ? '拉取中…' : '点击估值') }}
                </span>
              </div>
              <div class="decision-verdict">
                <template v-if="valuation && valuation.quote?.price != null">
                  现价 {{ fmtNum(valuation.quote.price, ` ${valBaseUnit}`) }} · PE {{ fmtNum(valuation.metrics.pe_ttm, 'x') }}
                </template>
                <template v-else>实时行情、近5年分位、同业与 DCF 估值</template>
              </div>
              <div class="decision-sub">
                <template v-if="valuation">
                  近5年 {{ fmtNum(valuation.assessment.hist_percentile, '%') }} 分位
                  <span v-if="valuation.fair_value?.fair_mid_price"> · 合理中枢 {{ fmtNum(valuation.fair_value.fair_mid_price, ` ${valBaseUnit}`) }}</span>
                </template>
                <template v-else>查看相对估值区间与两阶段 DCF →</template>
              </div>
            </div>
            <div v-else class="decision-card" @click="goTabOrFallback('indicators', 'financials')">
              <div class="decision-head">
                <span class="decision-q">② 现金流造血质量？</span>
                <span class="badge" :class="(indVal('cash_to_profit') ?? 0) >= 0.8 ? 'badge-done' : 'badge-medium'">
                  净现比 {{ fmtNum(indVal('cash_to_profit'), ' 倍') }}
                </span>
              </div>
              <div class="decision-verdict">
                {{ riskBrief.ocfLine }}
              </div>
              <div class="decision-sub">
                资产负债率 {{ fmtNum(indVal('debt_ratio'), '%') }} · 查看偿债与现金流指标 →
              </div>
            </div>

            <div class="decision-card" @click="goTabOrFallback('indicators', 'analysis')">
              <div class="decision-head">
                <span class="decision-q">③ 财务是否安全？</span>
                <span class="badge" :class="altmanBadgeClass">
                  {{ altmanZ?.applicable ? `Z″ = ${altmanZ.score}` : (isFinancialCompany ? '金融业豁免' : '核验完成') }}
                </span>
              </div>
              <div class="decision-verdict">
                {{ altmanZ?.applicable ? altmanZ.zone : (risks.filter(r => r.level === 'high').length ? `发现 ${risks.filter(r => r.level === 'high').length} 条高风险` : '整体财务稳健') }}
              </div>
              <div class="decision-sub">
                恒等式通过 {{ checks.filter(c => c.passed === true).length }}/{{ checks.filter(c => c.passed !== null).length }} · 风险提示 {{ risks.length }} 条
              </div>
            </div>
          </div>

          <div class="grid-4" style="margin-bottom:20px">
            <div class="kpi-card" v-for="k in kpis" :key="k.label">
              <div class="kpi-label">{{ k.label }}</div>
              <div class="kpi-value">{{ k.value }}</div>
              <div class="kpi-sub">{{ k.sub }}</div>
            </div>
          </div>

          <div class="grid-2">
            <div class="card">
              <div class="card-title">五维综合能力雷达图</div>
              <EChartBox :option="radarOption" height="320px" />
            </div>

            <div class="card">
              <div class="card-title">风险信号与数据校验</div>
              <div style="margin-bottom:14px">
                <div class="muted" style="margin-bottom:6px">会计恒等式校验</div>
                <div v-for="c in checks" :key="c.name" style="margin-bottom:4px;font-size:13px">
                  <span v-if="c.passed === true" style="color:var(--success)">✔</span>
                  <span v-else-if="c.passed === false" style="color:var(--danger)">✘</span>
                  <span v-else class="muted">—</span>
                  {{ c.name }}
                </div>
              </div>
              <div class="muted" style="margin-bottom:8px">风险提示（{{ risks.length }}）</div>
              <div v-if="!risks.length" class="muted">未识别出明显财务风险信号。</div>
              <div v-for="(r, idx) in risks" :key="idx" style="padding:8px 0;border-top:1px solid var(--border)">
                <span class="badge" :class="`badge-${r.level}`" style="margin-right:6px">
                  {{ levelMap[r.level] || r.level }}
                </span>
                <strong>{{ r.title }}</strong>
                <div class="muted" style="margin-top:2px">{{ r.detail }}</div>
              </div>
            </div>
          </div>
          <div class="card" v-if="waterfallOption" style="margin-top:20px">
            <div class="card-title">
              <span>利润结构瀑布图（营业收入 → 成本 → 期间费用/其他 → 净利润，{{ yiUnit }}）</span>
              <span class="muted">直观呈现收入到净利润的逐级留存</span>
            </div>
            <EChartBox :option="waterfallOption" height="300px" />
          </div>
        </div>

        <!-- Tab 2: 公司业务、主营产品与关联交易方 -->
        <div v-else-if="activeTab === 'business'" key="business">
          <div v-if="bizLoading" class="card muted">
            正在从年报原文检索并提炼主营业务、核心产品与关联交易方信息（约 5～10 秒）…
          </div>
          <template v-else-if="businessProfile">
            <div class="card">
              <div class="card-title" style="flex-wrap:wrap">
                <span>主营业务与商业模式</span>
                <div style="display:flex;gap:8px;align-items:center">
                  <span class="badge" :class="businessProfile.mode === 'llm' ? 'badge-done' : 'badge-medium'">
                    {{ businessProfile.mode === 'llm' ? '大模型结构化提炼' : '原文规则摘录' }}
                  </span>
                  <button class="btn btn-sm" :disabled="bizLoading" @click="loadBusinessProfile(true)">重新提取</button>
                </div>
              </div>
              <div v-if="businessProfile.summary" class="biz-summary">
                {{ businessProfile.summary }}
              </div>
              <div class="grid-2" style="margin-top:14px">
                <div class="biz-box">
                  <div class="kpi-label" style="margin-bottom:6px">商业模式与收入来源</div>
                  <div style="font-size:14px">{{ businessProfile.business_model || '年报摘录未明确提及' }}</div>
                </div>
                <div class="biz-box">
                  <div class="kpi-label" style="margin-bottom:6px">行业地位与核心竞争力</div>
                  <div style="font-size:14px">{{ businessProfile.industry_position || '年报摘录未明确提及' }}</div>
                </div>
              </div>
            </div>

            <!-- 销售的主要货物 / 产品与服务 -->
            <div class="card">
              <div class="card-title">
                <span>主要销售的货物 / 产品与服务（{{ businessProfile.products?.length || 0 }}）</span>
              </div>
              <div v-if="!businessProfile.products?.length" class="muted">未从年报摘录中提取到细分产品清单。</div>
              <div v-else class="product-grid">
                <div v-for="(p, idx) in businessProfile.products" :key="idx" class="product-card">
                  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:6px">
                    <strong style="font-size:15px">{{ p.name }}</strong>
                    <span v-if="p.category" class="badge badge-low" style="flex-shrink:0">{{ p.category }}</span>
                  </div>
                  <div class="product-share">
                    营收规模 / 占比：<strong>{{ p.revenue_share || '未披露' }}</strong>
                  </div>
                  <div class="muted" style="margin-top:6px;line-height:1.55">{{ p.description }}</div>
                  <div v-if="p.page" style="margin-top:8px">
                    <button type="button" class="cite-link-btn" @click="openPage(p.page, p.name)">
                      📄 查看原文第 {{ p.page }} 页
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- 上下游客户与供应商 -->
            <div class="card" v-if="businessProfile.customers_suppliers">
              <div class="card-title">上下游客户与供应商集中度</div>
              <div class="grid-2" style="margin-bottom:12px">
                <div class="kpi-card">
                  <div class="kpi-label">前五名客户销售占比</div>
                  <div class="kpi-value">{{ businessProfile.customers_suppliers.top5_customers_ratio || '未披露' }}</div>
                </div>
                <div class="kpi-card">
                  <div class="kpi-label">前五名供应商采购占比</div>
                  <div class="kpi-value">{{ businessProfile.customers_suppliers.top5_suppliers_ratio || '未披露' }}</div>
                </div>
              </div>
              <div v-if="businessProfile.customers_suppliers.summary" class="muted" style="font-size:13px">
                {{ businessProfile.customers_suppliers.summary }}
              </div>
            </div>

            <!-- 关联方与关联交易 -->
            <div class="card">
              <div class="card-title">
                <span>主要关联方与关联交易（{{ businessProfile.related_parties?.length || 0 }}）</span>
                <span class="muted" v-if="businessProfile.source_pages?.length">
                  检索参考页码：第 {{ businessProfile.source_pages.slice(0, 8).join(', ') }} 页
                </span>
              </div>
              <div v-if="!businessProfile.related_parties?.length" class="muted">
                当前年报摘录中未发现重大关联交易方记录（可点击“重新提取”或去“财报问答”直接提问“关联交易”）。
              </div>
              <div v-else class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>关联交易方</th>
                      <th>与本公司关系</th>
                      <th>交易内容 / 货物与服务</th>
                      <th class="num">交易金额</th>
                      <th>原文引用</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(rp, idx) in businessProfile.related_parties" :key="idx">
                      <td><strong>{{ rp.name }}</strong></td>
                      <td><span class="badge badge-medium">{{ rp.relationship || '关联方' }}</span></td>
                      <td>{{ rp.transaction_type || '—' }}</td>
                      <td class="num" style="white-space:nowrap">{{ rp.amount || '未披露' }}</td>
                      <td style="white-space:nowrap">
                        <button v-if="rp.page" type="button" class="cite-link-btn" @click="openPage(rp.page, rp.name)">
                          📄 第 {{ rp.page }} 页
                        </button>
                        <span v-else class="muted">—</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </div>

        <!-- Tab 3: 财务数据（含原文页码引用） -->
        <div v-else-if="activeTab === 'financials'" key="financials">
          <div class="card extract-quality-bar">
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
              <span class="badge badge-done">核心科目完整度 {{ extractStats.pct }}%</span>
              <span class="muted" style="font-size:13px">
                已抽取核心科目 <strong>{{ extractStats.filled }}/{{ extractStats.total }}</strong> 项 ·
                会计恒等式校验通过 <strong>{{ extractStats.checksPassed }}/{{ extractStats.checksTotal }}</strong> 项 ·
                原文单位：{{ report.unit || '元' }}（{{ reportCurrency }}）
              </span>
            </div>
            <span class="muted" style="font-size:12px">点击右侧「📄 P页码」可直接滑出原始 PDF 扫描页核验数字真伪</span>
          </div>
          <div class="card" v-for="st in statements" :key="st.key">
            <div class="card-title">
              <span>{{ st.label }}</span>
              <div v-if="sections[st.key]?.length" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                <span class="muted" style="font-weight:400;font-size:12px">原文页码：</span>
                <button
                  v-for="pg in sections[st.key]"
                  :key="pg"
                  type="button"
                  class="cite-link-btn"
                  @click="openPage(pg, st.label)"
                >
                  第 {{ pg }} 页
                </button>
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>科目名称</th>
                    <th class="num">本期金额</th>
                    <th class="num m-hide">上期金额</th>
                    <th class="num">同比</th>
                    <th>溯源</th>
                    <th class="m-hide">提取来源</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in st.items" :key="item.key">
                    <td>{{ item.name }}</td>
                    <td class="num">
                      <div>{{ fmtAmount(item.current, reportCurrency) }}</div>
                      <div v-if="item.previous != null" class="m-sub-prev">上期 {{ fmtAmount(item.previous, reportCurrency) }}</div>
                    </td>
                    <td class="num m-hide">{{ fmtAmount(item.previous, reportCurrency) }}</td>
                    <td class="num" :class="yoyClass(item.current, item.previous)">{{ fmtYoY(item.current, item.previous) }}</td>
                    <td>
                      <button
                        v-if="item.page"
                        type="button"
                        class="cite-link-btn"
                        @click="openPage(item.page, item.name)"
                      >
                        📄 P{{ item.page }}
                      </button>
                      <span v-else class="muted">—</span>
                    </td>
                    <td class="muted m-hide">{{ sourceMap[item.source] || item.source || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- Tab 3: 财务指标与杜邦分解 -->
        <div v-else-if="activeTab === 'indicators'" key="indicators">
          <!-- 杜邦分析分解 -->
          <div class="card" v-if="dupont">
            <div class="card-title">
              <span>杜邦分析分解（DuPont Analysis）</span>
              <span class="muted">{{ dupont.formula }}</span>
            </div>
            <div class="dupont-flow">
              <div class="dupont-node dupont-root">
                <div class="kpi-label">净资产收益率 (ROE)</div>
                <div class="kpi-value">{{ fmtNum(dupont.current.roe, '%') }}</div>
                <div class="kpi-sub">上期 {{ fmtNum(dupont.previous.roe, '%') }} · 归母 ROE {{ fmtNum(dupont.current.roe_parent, '%') }}</div>
              </div>
              <div class="dupont-op">=</div>
              <div class="dupont-node">
                <div class="kpi-label">销售净利率</div>
                <div class="kpi-value">{{ fmtNum(dupont.current.net_margin, '%') }}</div>
                <div class="kpi-sub">上期 {{ fmtNum(dupont.previous.net_margin, '%') }}</div>
              </div>
              <div class="dupont-op">×</div>
              <div class="dupont-node">
                <div class="kpi-label">总资产周转率</div>
                <div class="kpi-value">{{ fmtNum(dupont.current.asset_turnover, ' 次') }}</div>
                <div class="kpi-sub">上期 {{ fmtNum(dupont.previous.asset_turnover, ' 次') }}</div>
              </div>
              <div class="dupont-op">×</div>
              <div class="dupont-node">
                <div class="kpi-label">权益乘数</div>
                <div class="kpi-value">{{ fmtNum(dupont.current.equity_multiplier, ' 倍') }}</div>
                <div class="kpi-sub">上期 {{ fmtNum(dupont.previous.equity_multiplier, ' 倍') }}</div>
              </div>
            </div>
            <div class="alert alert-info" style="margin:14px 0 0">
              <strong>驱动归因：</strong>{{ dupont.driver_summary }}
              <span v-if="dupont.current.check_product != null" class="muted" style="margin-left:8px">
                （三因子乘积核验：{{ dupont.current.check_product }}%）
              </span>
            </div>
            <div v-if="dupontTreeOption" class="m-hide" style="margin-top:14px">
              <EChartBox :option="dupontTreeOption" height="280px" />
            </div>
          </div>

          <!-- Altman Z″-Score 财务困境预警模型 -->
          <div class="card" v-if="altmanZ">
            <div class="card-title">
              <span>Altman <span class="math-var">Z″</span>-Score 财务安全预警模型</span>
              <span class="badge" :class="altmanBadgeClass">{{ altmanZ.zone }}</span>
            </div>
            <div v-if="altmanZ.applicable" class="altman-layout">
              <div class="altman-main">
                <div class="altman-verdict">
                  <template v-if="altmanZ.level === 'safe'">财务状况处于安全区，偿债缓冲充足、财务困境风险较低。</template>
                  <template v-else-if="altmanZ.level === 'warning'">财务状况处于灰色预警区，建议持续关注营运资本与杠杆变动。</template>
                  <template v-else>财务状况处于困境高风险区，建议重点核查短期偿债与现金流压力。</template>
                </div>

                <div class="math-eq-bar">
                  <span class="math-eq">
                    <var>Z″</var> = 6.56<var>X</var><sub>1</sub> + 3.26<var>X</var><sub>2</sub> + 6.72<var>X</var><sub>3</sub> + 1.05<var>X</var><sub>4</sub>
                  </span>
                </div>

                <div v-if="altmanZ.components" class="altman-factors">
                  <div class="af-item">
                    <div class="af-head">
                      <span class="math-eq"><var>X</var><sub>1</sub></span>
                      <span class="af-weight">× 6.56</span>
                    </div>
                    <div class="af-val">{{ altmanZ.components.x1_wc_ta }}</div>
                    <div class="af-desc">营运资本 / 总资产</div>
                  </div>
                  <div class="af-item">
                    <div class="af-head">
                      <span class="math-eq"><var>X</var><sub>2</sub></span>
                      <span class="af-weight">× 3.26</span>
                    </div>
                    <div class="af-val">{{ altmanZ.components.x2_re_ta }}</div>
                    <div class="af-desc">留存收益 / 总资产</div>
                  </div>
                  <div class="af-item">
                    <div class="af-head">
                      <span class="math-eq"><var>X</var><sub>3</sub></span>
                      <span class="af-weight">× 6.72</span>
                    </div>
                    <div class="af-val">{{ altmanZ.components.x3_ebit_ta }}</div>
                    <div class="af-desc">EBIT / 总资产</div>
                  </div>
                  <div class="af-item">
                    <div class="af-head">
                      <span class="math-eq"><var>X</var><sub>4</sub></span>
                      <span class="af-weight">× 1.05</span>
                    </div>
                    <div class="af-val">{{ altmanZ.components.x4_eq_tl }}</div>
                    <div class="af-desc">净资产 / 总负债</div>
                  </div>
                </div>

                <div v-if="altmanZ.note" class="altman-note">
                  注：<span class="math-eq"><var>X</var><sub>2</sub></span> 采用净资产留存代理估算，仅供参考。
                </div>
                <div v-if="altmanZ.wc_caveat" class="alert alert-info" style="margin:10px 0 0;font-size:12.5px">
                  {{ altmanZ.wc_caveat }}
                </div>
              </div>

              <div class="altman-score-box" :class="`altman-${altmanZ.level}`">
                <div class="as-label"><span class="math-var">Z″</span> 综合得分</div>
                <div class="as-val">{{ altmanZ.score }}</div>
                <div class="as-sub">安全阈值 &gt; 2.60</div>
              </div>
            </div>
            <div v-else class="muted">{{ altmanZ.reason }}</div>
          </div>

          <div v-if="isFinancialCompany" class="alert alert-info">
            检测到本公司为<strong>银行/保险/证券等金融类企业</strong>（不划分流动资产与存货），系统已自动对不适用的非金融指标标注「金融业不适用」。
          </div>

          <div class="card">
            <div class="card-title">核心盈利与偿债指标对比（本期 vs 上期）</div>
            <EChartBox :option="indicatorBarOption" height="300px" />
          </div>

          <div class="card">
            <div class="card-title" style="flex-wrap:wrap">
              <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
                <span>全部财务指标（{{ filteredIndicators.length }} / {{ indicatorRows.length }} 项）</span>
                <input
                  v-model.trim="indSearch"
                  type="text"
                  class="search-input"
                  style="height:30px;width:190px;font-size:12.5px"
                  placeholder="筛选指标名 / 公式…"
                />
              </div>
              <div class="pill-group">
                <button
                  v-for="c in categoryFilters"
                  :key="c.key"
                  class="pill-btn"
                  :class="{ active: categoryFilter === c.key }"
                  @click="categoryFilter = c.key"
                >
                  {{ c.label }}
                </button>
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th class="m-hide">类别</th>
                    <th>指标名称</th>
                    <th class="num">本期</th>
                    <th class="num">上期</th>
                    <th class="m-hide">计算公式与代入实算核验</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in filteredIndicators" :key="row.key">
                    <td class="m-hide"><span class="badge badge-low">{{ row.category_name }}</span></td>
                    <td>
                      <strong>{{ row.name }}</strong>
                      <div class="m-ind-formula" v-html="formatFormulaHtml(row.formula)"></div>
                      <div v-if="row.calc_detail" class="m-ind-formula" style="color:var(--text-secondary)">实算：{{ row.calc_detail }}</div>
                    </td>
                    <td class="num">
                      <span v-if="row.applicable === false" class="badge badge-medium">{{ row.na_reason || '不适用' }}</span>
                      <span v-else>{{ fmtNum(row.value, row.unit) }}</span>
                    </td>
                    <td class="num">
                      <span v-if="row.applicable === false" class="muted">—</span>
                      <span v-else>{{ fmtNum(row.previous, row.unit) }}</span>
                    </td>
                    <td class="muted m-hide">
                      <div v-html="formatFormulaHtml(row.formula)"></div>
                      <div v-if="row.calc_detail || row.source_pages?.length" class="ind-calc-proof">
                        <span v-if="row.calc_detail" class="ind-calc-text">实算：{{ row.calc_detail }}</span>
                        <button
                          v-for="pg in (row.source_pages || [])"
                          :key="pg"
                          type="button"
                          class="cite-mini-btn"
                          @click="openPage(pg, row.name)"
                        >
                          P{{ pg }}
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <!-- Tab 4: 估值分析（近5年分位 + 同业对比 + 合理价格区间 + 两阶段 DCF） -->
        <div v-else-if="activeTab === 'valuation'" key="valuation">
          <div v-if="!report.stock_code" class="card muted">该财报未识别到股票代码，无法自动拉取估值行情。</div>
          <div v-else-if="valLoading" class="card muted">正在拉取实时行情、近 5 年历史估值分位、同业对照及 DCF 折现数据…</div>
          <template v-else-if="valuation">
            <div v-if="valuation.market_error" class="alert alert-error">{{ valuation.market_error }}（可在下方手动输入股价与总股本进行测算）</div>

            <!-- 综合估值结论横幅 -->
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap">
                <div style="flex:1;min-width:260px">
                  <div class="muted" style="margin-bottom:4px">
                    {{ valuation.market === 'US' ? '所属美股同业篮子' : '所属申万二级行业' }}：<strong>{{ valuation.industry_name }}</strong>（样本 {{ valuation.industry_peer_count }} 家）
                    <span v-if="valuation.trade_date"> · 行情截止：{{ valuation.trade_date }}</span>
                    <span class="badge badge-low" style="margin-left:6px">{{ valuation.quote_currency || 'CNY' }}</span>
                  </div>
                  <div style="font-size:15px">{{ valuation.assessment.summary }}</div>
                  <div class="val-rel-pills">
                    <span class="badge badge-low">估值锚：{{ valuation.assessment.anchor }}</span>
                    <span
                      v-if="valuation.assessment.vs_hist_median_pct != null"
                      class="badge"
                      :class="valuation.assessment.vs_hist_median_pct <= -10 ? 'badge-done' : valuation.assessment.vs_hist_median_pct >= 15 ? 'badge-high' : 'badge-low'"
                    >
                      相对近5年中位：{{ valuation.assessment.vs_hist_median_pct > 0 ? '+' : '' }}{{ valuation.assessment.vs_hist_median_pct }}%
                    </span>
                    <span
                      v-if="valuation.assessment.vs_industry_median_pct != null"
                      class="badge"
                      :class="valuation.assessment.vs_industry_median_pct <= -10 ? 'badge-done' : valuation.assessment.vs_industry_median_pct >= 15 ? 'badge-high' : 'badge-low'"
                    >
                      相对行业中位：{{ valuation.assessment.vs_industry_median_pct > 0 ? '+' : '' }}{{ valuation.assessment.vs_industry_median_pct }}%
                    </span>
                    <span
                      v-if="valuation.assessment.vs_industry_mean_pct != null"
                      class="badge badge-low"
                    >
                      相对行业均值：{{ valuation.assessment.vs_industry_mean_pct > 0 ? '+' : '' }}{{ valuation.assessment.vs_industry_mean_pct }}%
                    </span>
                  </div>
                </div>
                <div class="val-rating" :class="`rating-${valuation.assessment.rating_code}`">
                  <div style="font-size:12px;opacity:.8">综合估值分档</div>
                  <div style="font-size:24px;font-weight:700">{{ valuation.assessment.rating }}</div>
                </div>
              </div>
              <div v-if="valuation.sources?.length" class="val-sources-foot">
                <span style="font-weight:500;color:var(--text-secondary)">数据引用依据：</span>
                <span>{{ valuation.sources.join(' · ') }}</span>
              </div>
            </div>

            <!-- 6 项核心估值指标 -->
            <div class="grid-3" style="margin-bottom:20px">
              <div class="kpi-card">
                <div class="kpi-label">总市值 / 股价</div>
                <div class="kpi-value">{{ fmtNum(valuation.quote.market_cap_yi, ` ${valYiUnit}`) }}</div>
                <div class="kpi-sub">股价 {{ fmtNum(valuation.quote.price, ` ${valBaseUnit}`) }} × 总股本 {{ fmtNum(valuation.quote.total_shares_yi, ' 亿股') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">市盈率 PE (TTM)</div>
                <div class="kpi-value">{{ fmtNum(valuation.metrics.pe_ttm, ' 倍') }}</div>
                <div class="kpi-sub">近5年分位 {{ fmtNum(valuation.history_5y.pe.percentile, '%') }} · 年报静态 {{ fmtNum(valuation.metrics.pe_report, ' 倍') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">市净率 PB (MRQ)</div>
                <div class="kpi-value">{{ fmtNum(valuation.metrics.pb, ' 倍') }}</div>
                <div class="kpi-sub">近5年分位 {{ fmtNum(valuation.history_5y.pb.percentile, '%') }} · 年报核算 {{ fmtNum(valuation.metrics.pb_report, ' 倍') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">市销率 PS (TTM)</div>
                <div class="kpi-value">{{ fmtNum(valuation.metrics.ps, ' 倍') }}</div>
                <div class="kpi-sub">近5年分位 {{ fmtNum(valuation.history_5y.ps.percentile, '%') }} · 年报核算 {{ fmtNum(valuation.metrics.ps_report, ' 倍') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">股息率</div>
                <div class="kpi-value">{{ fmtNum(valuation.metrics.dividend_yield, '%') }}</div>
                <div class="kpi-sub">{{ valuation.metrics.dividend_note }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">PEG</div>
                <div class="kpi-value">{{ fmtNum(valuation.metrics.peg, '') }}</div>
                <div class="kpi-sub">{{ valuation.metrics.peg_source }}</div>
              </div>
            </div>

            <!-- 相对估值合理价格区间（安全边际） + 两阶段 DCF 自由现金流折现 -->
            <div class="grid-2" style="margin-bottom:20px" v-if="valuation.fair_value?.available || valuation.dcf">
              <div class="card" v-if="valuation.fair_value?.available" style="margin-bottom:0">
                <div class="card-title">
                  <span>相对估值合理价格区间（{{ valuation.fair_value.anchor }} 锚定）</span>
                  <span
                    v-if="valuation.fair_value.margin_of_safety_pct != null"
                    class="badge"
                    :class="valuation.fair_value.margin_of_safety_pct >= 10 ? 'badge-done' : valuation.fair_value.margin_of_safety_pct >= -10 ? 'badge-low' : 'badge-high'"
                  >
                    安全边际 {{ valuation.fair_value.margin_of_safety_pct > 0 ? '+' : '' }}{{ valuation.fair_value.margin_of_safety_pct }}%
                  </span>
                </div>
                <div class="fv-grid">
                  <div class="fv-cell">
                    <div class="muted" style="font-size:12px">近5年 20% 低估线</div>
                    <strong style="color:#3b6e5c">{{ fmtNum(valuation.fair_value.hist_p20_price, ` ${valBaseUnit}`) }}</strong>
                  </div>
                  <div class="fv-cell fv-mid">
                    <div class="muted" style="font-size:12px">历史/行业合理中枢</div>
                    <strong style="color:#1e293b">{{ fmtNum(valuation.fair_value.fair_mid_price, ` ${valBaseUnit}`) }}</strong>
                  </div>
                  <div class="fv-cell">
                    <div class="muted" style="font-size:12px">近5年 80% 高估线</div>
                    <strong style="color:#9c4b55">{{ fmtNum(valuation.fair_value.hist_p80_price, ` ${valBaseUnit}`) }}</strong>
                  </div>
                </div>
                <div v-if="fairPricePinPct != null" class="fv-bar-wrap">
                  <div class="fv-bar">
                    <div class="fv-zone-low"></div>
                    <div class="fv-zone-fair"></div>
                    <div class="fv-zone-high"></div>
                    <div class="fv-pin" :style="{ left: `${fairPricePinPct}%` }" :title="`现价 ${valuation.quote.price}`">
                      <span class="fv-pin-tag">现价 {{ valuation.quote.price }}</span>
                    </div>
                  </div>
                  <div style="display:flex;justify-content:space-between;font-size:11px" class="muted">
                    <span>低估区</span>
                    <span>合理中枢 {{ valuation.fair_value.fair_mid_price }}</span>
                    <span>高估区</span>
                  </div>
                </div>
                <div class="muted" style="font-size:12px;margin-top:8px">
                  历史中位数对应价 {{ fmtNum(valuation.fair_value.hist_median_price, ` ${valBaseUnit}`) }} · 同业中位数对应价 {{ fmtNum(valuation.fair_value.industry_median_price, ` ${valBaseUnit}`) }}
                </div>
              </div>

              <div class="card" v-if="valuation.dcf" style="margin-bottom:0">
                <div class="card-title">
                  <span>两阶段自由现金流折现模型（DCF）</span>
                  <span
                    v-if="valuation.dcf.applicable && valuation.dcf.margin_of_safety_pct != null"
                    class="badge"
                    :class="valuation.dcf.margin_of_safety_pct >= 10 ? 'badge-done' : valuation.dcf.margin_of_safety_pct >= -15 ? 'badge-low' : 'badge-high'"
                  >
                    DCF 空间 {{ valuation.dcf.margin_of_safety_pct > 0 ? '+' : '' }}{{ valuation.dcf.margin_of_safety_pct }}%
                  </span>
                </div>
                <template v-if="valuation.dcf.applicable">
                  <div class="fv-grid" style="margin-bottom:10px">
                    <div class="fv-cell fv-mid">
                      <div class="muted" style="font-size:12px">DCF 每股内在价值</div>
                      <strong style="color:#1e293b;font-size:18px">{{ fmtNum(valuation.dcf.intrinsic_price, ` ${valBaseUnit}`) }}</strong>
                    </div>
                    <div class="fv-cell">
                      <div class="muted" style="font-size:12px">内在股权总价值</div>
                      <strong>{{ fmtNum(valuation.dcf.intrinsic_equity_yi, ` ${valYiUnit}`) }}</strong>
                    </div>
                    <div class="fv-cell">
                      <div class="muted" style="font-size:12px">基期自由现金流</div>
                      <strong>{{ fmtNum(valuation.dcf.fcf_yi, ` ${valYiUnit}`) }}</strong>
                    </div>
                  </div>
                  <div class="muted" style="font-size:11.5px;margin-bottom:8px;line-height:1.5">
                    显性 5 年现值 <strong>{{ fmtNum(valuation.dcf.pv_stage1_yi, ` ${valYiUnit}`) }}</strong> +
                    永续终值现值 <strong>{{ fmtNum(valuation.dcf.pv_terminal_yi, ` ${valYiUnit}`) }}</strong> ·
                    假设：WACC = {{ valuation.dcf.wacc_pct }}%、前 5 年 FCF 增速 = {{ valuation.dcf.growth_5y_pct }}%（{{ valuation.dcf.growth_source }}）、永续增速 = {{ valuation.dcf.terminal_growth_pct }}%。
                  </div>
                </template>
                <div v-else class="muted" style="padding:10px 0 8px">{{ valuation.dcf.reason }}</div>
                <div v-if="valuation.dcf.applicable || (valuation.dcf.reason && valuation.dcf.reason.includes('WACC'))" class="dcf-params no-print">
                  <label>
                    <span>WACC(%)</span>
                    <input v-model.number="dcfParams.wacc" type="number" step="0.5" min="4" max="20" class="dcf-input" />
                  </label>
                  <label>
                    <span>5年增速(%)</span>
                    <input v-model.number="dcfParams.growth_5y" type="number" step="0.5" min="-10" max="30" class="dcf-input" :placeholder="valuation.dcf.growth_5y_pct != null ? String(valuation.dcf.growth_5y_pct) : '自动'" />
                  </label>
                  <label>
                    <span>永续增速(%)</span>
                    <input v-model.number="dcfParams.terminal_growth" type="number" step="0.2" min="0" max="6" class="dcf-input" />
                  </label>
                  <button type="button" class="btn btn-primary btn-sm" @click="loadValuation(true)">重新折现</button>
                  <button v-if="!valuation.dcf.applicable" type="button" class="btn btn-sm" @click="resetManualValuation">恢复默认</button>
                </div>
              </div>
            </div>

            <!-- 近 5 年历史估值走势图 + 申万二级行业对比 -->
            <div class="grid-2">
              <div class="card">
                <div class="card-title">
                  <span>近 5 年历史估值走势与分位线</span>
                  <div class="pill-group">
                    <button v-for="m in ['pe','pb','ps']" :key="m" class="pill-btn" :class="{ active: valChartMetric === m }" @click="valChartMetric = m">
                      {{ m.toUpperCase() }}
                    </button>
                  </div>
                </div>
                <EChartBox v-if="valuation.history_5y.series.length" :option="valHistoryOption" height="320px" />
                <div v-else class="muted" style="padding:40px 0;text-align:center">暂无近 5 年历史序列数据</div>
              </div>

              <div class="card">
                <div class="card-title">{{ valuation.market === 'US' ? '美股同业对比' : '申万二级行业对比' }}（{{ valuation.industry_name }}）</div>
                <EChartBox :option="valIndustryOption" height="320px" />
              </div>
            </div>

            <!-- 行业估值统计与头部同业表 -->
            <div class="card">
              <div class="card-title">
                <span>{{ valuation.market === 'US' ? '与历史参考及美股同业篮子均值/中位数明细对照' : '与历史分位及申万二级行业均值/中位数明细对照' }}</span>
                <span v-if="valuation.history_5y?.is_price_proxy" class="badge badge-medium">美股历史列按现期 EPS 价格反推参考</span>
              </div>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>估值指标</th>
                      <th class="num">当前值</th>
                      <th class="num">近5年分位</th>
                      <th class="num">近5年中位数</th>
                      <th class="num">相对历史中位</th>
                      <th class="num">行业均值</th>
                      <th class="num">行业中位数</th>
                      <th class="num">相对行业中位</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="r in valCompareRows" :key="r.name">
                      <td><strong>{{ r.name }}</strong></td>
                      <td class="num">{{ fmtNum(r.cur) }}</td>
                      <td class="num">{{ fmtNum(r.hist.percentile, '%') }}</td>
                      <td class="num">{{ fmtNum(r.hist.median) }}</td>
                      <td class="num">{{ r.hist.vs_median_pct != null ? `${r.hist.vs_median_pct > 0 ? '+' : ''}${r.hist.vs_median_pct}%` : '—' }}</td>
                      <td class="num">{{ fmtNum(r.ind.mean) }}</td>
                      <td class="num">{{ fmtNum(r.ind.median) }}</td>
                      <td class="num">{{ r.ind.vs_median_pct != null ? `${r.ind.vs_median_pct > 0 ? '+' : ''}${r.ind.vs_median_pct}%` : '—' }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <!-- 同业头部公司对照表 -->
            <div class="card" v-if="valuation.industry.top_peers?.length">
              <div class="card-title">
                <span>{{ valuation.market === 'US' ? '美股同业篮子' : '所属申万二级行业' }}「{{ valuation.industry_name }}」代表公司估值对照</span>
                <span class="muted">按总市值降序前 {{ valuation.industry.top_peers.length }} 家</span>
              </div>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>股票代码</th>
                      <th>公司简称</th>
                      <th class="num">总市值（{{ valYiUnit }}）</th>
                      <th class="num">PE (TTM)</th>
                      <th class="num">PB</th>
                      <th class="num">PS</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="p in valuation.industry.top_peers"
                      :key="p.code"
                      :style="p.code === report.stock_code ? 'background:var(--primary-soft);font-weight:600' : ''"
                    >
                      <td><code>{{ p.code }}</code></td>
                      <td>{{ p.name }}<span v-if="p.code === report.stock_code" class="badge badge-done" style="margin-left:6px">本公司</span></td>
                      <td class="num">{{ fmtNum(p.market_cap_yi) }}</td>
                      <td class="num">{{ fmtNum(p.pe_ttm) }}</td>
                      <td class="num">{{ fmtNum(p.pb) }}</td>
                      <td class="num">{{ fmtNum(p.ps) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <!-- 手工情景测算 / 离线兜底 -->
            <div class="card no-print">
              <div class="card-title">
                <span>自定义股价 / 股本情景测算（离线兜底）</span>
                <button class="btn btn-sm" @click="resetManualValuation">恢复实时行情</button>
              </div>
              <form @submit.prevent="loadValuation(true)" style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end">
                <div>
                  <div class="muted" style="margin-bottom:4px">测算股价（{{ valBaseUnit }}）</div>
                  <input v-model.number="manualVal.price" type="number" step="0.01" class="search-input" style="width:140px" placeholder="如 1500" />
                </div>
                <div>
                  <div class="muted" style="margin-bottom:4px">总股本（亿股，可选）</div>
                  <input v-model.number="manualVal.total_shares_yi" type="number" step="0.0001" class="search-input" style="width:160px" placeholder="留空用行情股本" />
                </div>
                <div>
                  <div class="muted" style="margin-bottom:4px">每股股息（{{ valBaseUnit }}，可选）</div>
                  <input v-model.number="manualVal.dividend" type="number" step="0.01" class="search-input" style="width:150px" placeholder="留空用历史分红" />
                </div>
                <button type="submit" class="btn btn-primary">重新测算估值</button>
              </form>
            </div>
          </template>
        </div>

        <!-- Tab 5: 近三年盈利可持续性判定 -->
        <div v-else-if="activeTab === 'sustainability'" key="sustainability">
          <div v-if="!report.stock_code" class="card muted">该财报未识别到股票代码，无法汇总多年度数据进行盈利可持续性判定。</div>
          <div v-else-if="susLoading" class="card muted">正在汇总近三年及以上财报数据并计算盈利可持续性…</div>
          <template v-else-if="sustainability">
            <div class="card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap">
                <div>
                  <div class="muted" style="margin-bottom:4px">
                    评估区间：{{ sustainability.years.join(' / ') }}（共 {{ sustainability.years.length }} 年）
                  </div>
                  <div style="font-size:15px">{{ sustainability.summary }}</div>
                  <div v-if="!sustainability.enough_years && report.stock_code" style="margin-top:10px" class="no-print">
                    <router-link :to="{ path: '/', query: { fetch: report.stock_code } }" class="btn btn-primary btn-sm">
                      一键去补齐 {{ report.company_name || report.stock_code }} 近 3～5 年年报 →
                    </router-link>
                  </div>
                </div>
                <div class="val-rating" :class="`sus-${sustainability.level}`">
                  <div style="font-size:12px;opacity:.8">可持续性得分</div>
                  <div style="font-size:24px;font-weight:700">{{ sustainability.score }} / 100</div>
                </div>
              </div>
            </div>

            <div class="grid-4" style="margin-bottom:20px">
              <div class="kpi-card">
                <div class="kpi-label">营收 {{ sustainability.cagr_span_years }} 年复合增速</div>
                <div class="kpi-value">{{ fmtNum(sustainability.revenue_cagr, '%') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">净利润 {{ sustainability.cagr_span_years }} 年复合增速</div>
                <div class="kpi-value">{{ fmtNum(sustainability.net_profit_cagr, '%') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">经营现金流复合增速</div>
                <div class="kpi-value">{{ fmtNum(sustainability.ocf_cagr, '%') }}</div>
              </div>
              <div class="kpi-card">
                <div class="kpi-label">近 {{ Math.min(3, sustainability.years.length) }} 年累计净现比</div>
                <div class="kpi-value">{{ fmtNum(sustainability.cumulative_cash_to_profit, ' 倍') }}</div>
              </div>
            </div>

            <div class="grid-2">
              <div class="card">
                <div class="card-title">营收、净利润与经营现金流匹配趋势（{{ susYiUnit }}）</div>
                <EChartBox :option="susChartOption" height="320px" />
              </div>
              <div class="card">
                <div class="card-title">四维度可核查判定依据</div>
                <div v-for="c in sustainability.checks" :key="c.dimension" style="padding:10px 0;border-bottom:1px solid var(--border)">
                  <div style="display:flex;justify-content:space-between;margin-bottom:4px">
                    <strong>{{ c.dimension }}</strong>
                    <span class="badge" :class="c.status === 'pass' ? 'badge-done' : c.status === 'warn' ? 'badge-medium' : 'badge-high'">
                      {{ c.score }} / {{ c.max_score }} 分
                    </span>
                  </div>
                  <div class="muted">{{ c.detail }}</div>
                </div>
              </div>
            </div>

            <div class="card">
              <div class="card-title">逐年关键盈利与现金流核查明细（含引用依据）</div>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>年度</th>
                      <th class="num">营业收入</th>
                      <th class="num">净利润</th>
                      <th class="num">经营现金流</th>
                      <th class="num">净现比</th>
                      <th class="num">毛利率</th>
                      <th class="num">ROE</th>
                      <th>数据来源引用</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in sustainability.series" :key="row.year">
                      <td><strong>{{ row.year }}</strong></td>
                      <td class="num">
                        <div>{{ fmtAmount(row.revenue, susCurrency) }}</div>
                        <div v-if="row.revenue_yoy != null" class="sus-yoy" :class="row.revenue_yoy >= 0 ? 'trend-up' : 'trend-down'">
                          {{ row.revenue_yoy >= 0 ? '+' : '' }}{{ row.revenue_yoy }}%
                        </div>
                      </td>
                      <td class="num">
                        <div>{{ fmtAmount(row.net_profit, susCurrency) }}</div>
                        <div v-if="row.net_profit_yoy != null" class="sus-yoy" :class="row.net_profit_yoy >= 0 ? 'trend-up' : 'trend-down'">
                          {{ row.net_profit_yoy >= 0 ? '+' : '' }}{{ row.net_profit_yoy }}%
                        </div>
                      </td>
                      <td class="num">
                        <div>{{ fmtAmount(row.operating_cash_flow, susCurrency) }}</div>
                        <div v-if="row.ocf_yoy != null" class="sus-yoy" :class="row.ocf_yoy >= 0 ? 'trend-up' : 'trend-down'">
                          {{ row.ocf_yoy >= 0 ? '+' : '' }}{{ row.ocf_yoy }}%
                        </div>
                      </td>
                      <td class="num">{{ fmtNum(row.cash_to_profit, ' 倍') }}</td>
                      <td class="num">{{ fmtNum(row.gross_margin, '%') }}</td>
                      <td class="num">{{ fmtNum(row.roe, '%') }}</td>
                      <td class="muted">
                        <router-link v-if="row.report_id" :to="`/reports/${row.report_id}`">{{ row.citation }}</router-link>
                        <span v-else>{{ row.citation }}</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </div>

        <!-- Tab 6: 智能分析报告（多视角 + 流式生成 + 防幻觉核验 + 可点击页码溯源） -->
        <div v-else-if="activeTab === 'analysis'" key="analysis" class="card">
          <div class="analysis-toolbar no-print">
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
              <span class="muted" style="font-size:13px">分析视角：</span>
              <div class="pill-group">
                <button
                  v-for="p in perspectives"
                  :key="p.key"
                  type="button"
                  class="pill-btn"
                  :class="{ active: perspective === p.key }"
                  :disabled="reanalyzing"
                  @click="perspective = p.key"
                >
                  {{ p.label }}
                </button>
              </div>
            </div>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
              <span v-if="streamStats" class="muted" style="font-size:12px">
                首字 {{ streamStats.ttft }}s · 总耗时 {{ streamStats.elapsed }}s
              </span>
              <button
                type="button"
                class="btn btn-primary btn-sm"
                :disabled="reanalyzing"
                @click="onStartStreamReanalyze"
              >
                {{ reanalyzing ? '流式生成中…' : '按所选视角流式生成' }}
              </button>
            </div>
          </div>

          <!-- 防幻觉页码与核心指标核验徽章 -->
          <div v-if="verification && !reanalyzing" class="verify-banner" :class="`verify-${verification.status}`">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
              <div>
                <strong>
                  {{ verification.status === 'verified' ? '✅ 防幻觉一致性核验通过' : verification.status === 'warning' ? '⚠️ 部分引用待人工复核' : 'ℹ️ 引用核验提示' }}
                </strong>
                <span style="margin-left:8px">{{ verification.summary }}</span>
              </div>
              <span v-if="verification.pass_rate != null" class="badge badge-done">
                核验一致率 {{ verification.pass_rate }}%
              </span>
            </div>
            <details v-if="verification.details?.length" style="margin-top:6px;font-size:12px">
              <summary style="cursor:pointer">查看核心财务数值核验明细（{{ verification.details.length }} 项）</summary>
              <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px">
                <span
                  v-for="d in verification.details"
                  :key="d.metric"
                  class="badge"
                  :class="d.matched ? 'badge-done' : 'badge-high'"
                >
                  {{ d.metric }}：报告 {{ d.cited }} / 实测 {{ d.expected }} {{ d.matched ? '✔' : '✘' }}
                </span>
              </div>
            </details>
          </div>

          <div class="muted no-print" style="font-size:12px;margin-bottom:10px">
            提示：报告中带下划线的 <strong>第 X 页</strong> 均可直接点击，右侧滑出原始 PDF 扫描页核验真伪。
          </div>

          <div class="markdown-body" v-html="analysisHtml" @click="onMarkdownClick"></div>
        </div>

        <!-- Tab 7: 财报问答 (Hybrid RAG 混合检索 + 历史持久化 + 流式输出) -->
        <div v-else-if="activeTab === 'chat'" key="chat" class="card">
          <div class="card-title" style="flex-wrap:wrap">
            <span>财报智能问答（BM25 + 语义向量混合检索 · 历史自动保存）</span>
            <div style="display:flex;gap:8px;align-items:center">
              <button v-if="messages.length" class="btn btn-sm" @click="exportChatMd">导出问答(.md)</button>
              <button v-if="messages.length" class="btn btn-sm" @click="onClearChat">清空历史</button>
            </div>
          </div>
          <div class="mobile-scroll-row" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">
            <button
              v-for="q in presetQuestions"
              :key="q"
              class="btn btn-sm"
              @click="askQuestion(q)"
              :disabled="chatLoading || historyLoading"
            >
              {{ q }}
            </button>
          </div>
          <div ref="chatBoxEl" class="chat-box">
            <div v-if="historyLoading" class="muted" style="text-align:center;padding:36px 0">正在加载历史问答记录…</div>
            <div v-else-if="!messages.length" class="muted" style="text-align:center;padding:36px 0">
              可以针对年报中的主营业务、研发投入、风险因素、现金流变化等进行提问，对话记录会自动保存。
            </div>
            <div v-for="(m, idx) in messages" :key="idx" class="chat-msg" :class="m.role">
              <div class="chat-bubble">
                <div v-if="m.role === 'user'" class="chat-user-text">{{ m.content }}</div>
                <div v-else-if="m.content" class="markdown-body" v-html="renderMdWithCitations(m.content)" @click="onMarkdownClick"></div>
                <div v-else-if="m.streaming" class="muted">正在执行混合检索并生成回答…</div>
                <div v-if="m.role === 'assistant' && m.retrieval_mode" style="margin-top:6px">
                  <span class="badge" :class="m.retrieval_mode === 'hybrid_rrf' ? 'badge-done' : 'badge-low'" style="font-size:11px">
                    {{ m.retrieval_mode === 'hybrid_rrf' ? 'Hybrid RAG (BM25 + 向量 RRF)' : 'BM25 关键词检索' }}
                  </span>
                </div>
                <details v-if="m.sources && m.sources.length" style="margin-top:8px;font-size:12px">
                  <summary class="muted" style="cursor:pointer">查看引用原文（{{ m.sources.length }} 条，点击页码可预览原 PDF）</summary>
                  <div v-for="(s, si) in m.sources" :key="si" class="source-item">
                    <button type="button" class="cite-link-btn" style="margin-right:6px" @click="openPage(s.page, m.query || lastAskedQuery)">
                      📄 第 {{ s.page }} 页
                    </button>
                    <span class="muted">（相关度 {{ s.score }}）</span>：{{ s.content }}
                  </div>
                </details>
              </div>
            </div>
          </div>
          <form @submit.prevent="askQuestion(question)" style="display:flex;gap:10px;margin-top:12px">
            <input
              v-model="question"
              type="text"
              placeholder="输入关于该财报的问题，按回车发送…"
              class="chat-input"
              :disabled="chatLoading || historyLoading"
            />
            <button type="submit" class="btn btn-primary" :disabled="chatLoading || historyLoading || !question.trim()">
              {{ chatLoading ? '生成中…' : '发送' }}
            </button>
          </form>
        </div>
        </Transition>
      </template>
    </template>

    <PdfCitationDrawer
      :visible="pdfDrawer.visible"
      :report-id="route.params.id"
      :page="pdfDrawer.page"
      :query="pdfDrawer.query"
      :title="`${report?.company_name || ''} ${report?.year || ''}年报`.trim()"
      @close="pdfDrawer.visible = false"
    />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  clearChatHistory,
  downloadExport,
  getChatHistory,
  getCompanySustainability,
  getCompanyValuation,
  getReport,
  listReports,
  openReportPdf,
  refreshBusinessProfile,
  searchReportText,
  streamChatWithReport,
  streamReanalyzeReport,
} from '../api/client'
import EChartBox from '../components/EChartBox.vue'
import PdfCitationDrawer from '../components/PdfCitationDrawer.vue'
import { currencyBaseUnit, currencyYiUnit, fmtAmount, fmtNum, fmtYoY } from '../utils/format'
import { escapeHtml, renderSafeMarkdown } from '../utils/sanitize'
import { useViewMode } from '../composables/useViewMode'
import { evaluateInvestorDecision, evaluateRetailDecision, evaluateRiskDecision } from '../utils/decisionEngine'

const route = useRoute()
const { viewMode, modeInfo, isRetail, isInvestor, isRisk } = useViewMode()
const report = ref(null)
const reportLoading = ref(true)
const error = ref('')
const activeTab = ref(modeInfo.value.defaultTab || 'overview')
const categoryFilter = ref('all')
const indSearch = ref('')
const chatBoxEl = ref(null)
let timer = null
let alive = true
let loadSeq = 0
let valSeq = 0
let susSeq = 0
let chatAbort = null
let reanalyzeAbort = null

// 估值与可持续性状态
const valuation = ref(null)
const valLoading = ref(false)
const valChartMetric = ref('pe')
const manualVal = ref({ price: null, total_shares_yi: null, dividend: null })
const dcfParams = ref({ wacc: 9.0, growth_5y: null, terminal_growth: 2.5 })

const sustainability = ref(null)
const susLoading = ref(false)
const siblingReports = ref([])

// 财报全文检索状态
const showFullSearch = ref(false)
const fullSearchQuery = ref('')
const fullSearching = ref(false)
const fullSearchRes = ref(null)

function toggleFullSearch() {
  showFullSearch.value = !showFullSearch.value
}

async function runFullSearch() {
  const q = fullSearchQuery.value.trim()
  if (!q || !report.value) return
  fullSearching.value = true
  try {
    fullSearchRes.value = await searchReportText(route.params.id, q, 20)
  } catch (e) {
    error.value = e.message
  } finally {
    fullSearching.value = false
  }
}

const bizLoading = ref(false)
const businessProfile = computed(() => report.value?.business_profile || null)

const tabs = [
  { key: 'overview', label: '概览与风险' },
  { key: 'business', label: '业务与关联方' },
  { key: 'financials', label: '财务数据' },
  { key: 'indicators', label: '指标与杜邦分解' },
  { key: 'valuation', label: '估值与行业对比' },
  { key: 'sustainability', label: '盈利可持续性' },
  { key: 'analysis', label: '智能分析报告' },
  { key: 'chat', label: '财报问答 (RAG)' },
]

const visibleTabs = computed(() => {
  const byKey = Object.fromEntries(tabs.map((t) => [t.key, t]))
  if (isRetail.value) {
    return ['overview', 'valuation', 'sustainability', 'business', 'analysis', 'chat'].map((k) => byKey[k])
  }
  if (isInvestor.value) {
    return ['business', 'sustainability', 'valuation', 'overview', 'indicators', 'analysis', 'chat', 'financials'].map((k) => byKey[k])
  }
  if (isRisk.value) {
    return ['overview', 'indicators', 'business', 'financials', 'analysis', 'chat'].map((k) => byKey[k])
  }
  return tabs
})

const indVal = (key) => indicatorRows.value.find((i) => i.key === key)?.value

const reportDecisionInput = computed(() => {
  const riskList = risks.value || []
  return {
    roe: indVal('roe'),
    net_margin: indVal('net_margin'),
    gross_margin: indVal('gross_margin'),
    debt_ratio: indVal('debt_ratio'),
    cash_to_profit: indVal('cash_to_profit'),
    revenue_growth: indVal('revenue_growth'),
    net_profit_growth: indVal('net_profit_growth'),
    current_ratio: indVal('current_ratio'),
    interest_coverage: indVal('interest_coverage'),
    is_financial_company: isFinancialCompany.value,
    scores: scores.value,
    risk_count: riskList.length,
    high_risk_count: riskList.filter((r) => r.level === 'high').length,
    altman_z_score: altmanZ.value?.applicable ? altmanZ.value.score : null,
    altman_z_level: altmanZ.value?.applicable ? altmanZ.value.level : null,
  }
})

const retailDecision = computed(() => evaluateRetailDecision(reportDecisionInput.value, valuation.value))
const investorDecision = computed(() =>
  evaluateInvestorDecision(reportDecisionInput.value, valuation.value, sustainability.value, businessProfile.value)
)
const riskDecision = computed(() => evaluateRiskDecision(reportDecisionInput.value))

function onStartPlainAi() {
  perspective.value = 'plain'
  onStartStreamReanalyze()
}

const retailBrief = computed(() => {
  const roe = indVal('roe')
  const nm = indVal('net_margin')
  const ctp = indVal('cash_to_profit')
  const dr = indVal('debt_ratio')
  const riskList = risks.value || []
  const highCnt = riskList.filter((r) => r.level === 'high').length

  const profitText =
    roe == null
      ? '暂缺 ROE 数据，建议结合利润表查看。'
      : roe >= 15
        ? `很会赚钱：净资产收益率 ${fmtNum(roe, '%')}（净利率 ${fmtNum(nm, '%')}），属于高盈利水平。`
        : roe >= 8
          ? `赚钱稳健：净资产收益率 ${fmtNum(roe, '%')}（净利率 ${fmtNum(nm, '%')}），处于行业中等偏上。`
          : `盈利偏弱：净资产收益率 ${fmtNum(roe, '%')}（净利率 ${fmtNum(nm, '%')}），需关注增长拐点。`

  const cashText =
    ctp == null
      ? '经营现金流数据待补充。'
      : ctp >= 1
        ? `真金白银落袋：净现比 ${fmtNum(ctp, ' 倍')}，赚到的利润大多变成了真实回款。`
        : ctp >= 0.6
          ? `回款尚可：净现比 ${fmtNum(ctp, ' 倍')}，部分利润体现在应收或存货里。`
          : `现金偏紧：净现比仅 ${fmtNum(ctp, ' 倍')}，需留意账面利润与实际回款的差距。`

  const debtText = isFinancialCompany.value
    ? '金融类企业天然高杠杆，需重点看核心资本充足率而非普通负债率。'
    : dr == null
      ? '负债率数据待补充。'
      : dr <= 45
        ? `财务很宽松：资产负债率仅 ${fmtNum(dr, '%')}，债务压力很小。`
        : dr <= 65
          ? `杠杆适中：资产负债率 ${fmtNum(dr, '%')}，处于正常经营区间。`
          : `债担偏重：资产负债率达 ${fmtNum(dr, '%')}，需结合现金流关注偿债节奏。`

  const riskText =
    riskList.length === 0
      ? '未检出明显财务异常规则，整体较为干净。'
      : highCnt > 0
        ? `触发 ${riskList.length} 条风险提示（含 ${highCnt} 条高风险），建议先看下方风险清单排雷。`
        : `触发 ${riskList.length} 条中低风险提示，无高危红灯。`

  let verdictTag = '黄灯 · 中性观察'
  let badgeClass = 'badge-low'
  if (highCnt > 0 || (roe != null && roe < 5)) {
    verdictTag = '红灯 · 谨慎排雷'
    badgeClass = 'badge-high'
  } else if ((roe ?? 0) >= 15 && (ctp ?? 1) >= 0.8) {
    verdictTag = '绿灯 · 基本面扎实'
    badgeClass = 'badge-done'
  }
  return { profitText, cashText, debtText, riskText, verdictTag, badgeClass }
})

const investorBrief = computed(() => {
  const roe = indVal('roe')
  const gm = indVal('gross_margin')
  const nm = indVal('net_margin')
  const bp = businessProfile.value
  const moatSummary =
    bp?.summary ||
    bp?.business_model ||
    `${report.value?.company_name || ''} 尚未提取主营业务画像，可点击「看产业链与关联方」一键生成商业模式与上下游图谱。`
  const marginLine = `毛利率 ${fmtNum(gm, '%')} · 净利率 ${fmtNum(nm, '%')} · ROE ${fmtNum(roe, '%')}`
  const susLine = sustainability.value
    ? `${sustainability.value.score}/100（${sustainability.value.verdict}）`
    : '点击「盈利可持续性」查看 3~5 年盈利质量与现金匹配度'
  const valLine = valuation.value?.assessment
    ? `${valuation.value.assessment.rating}（PE ${fmtNum(valuation.value.metrics?.pe_ttm, 'x')} · 近5年 ${fmtNum(valuation.value.assessment.hist_percentile, '%')} 分位）`
    : '点击「估值与行业对比」拉取实时估值与 DCF 安全边际'
  const relCnt = bp?.related_parties?.length ?? 0
  const prodCnt = bp?.products?.length ?? 0
  const relLine = bp ? `已识别 ${prodCnt} 类主营产品与 ${relCnt} 项关联方线索，可点原文页码溯源核查。` : '等待提取主营产品、上下游与关联交易线索。'
  return { moatSummary, marginLine, susLine, valLine, relLine }
})

const riskBrief = computed(() => {
  const dr = indVal('debt_ratio')
  const cr = indVal('current_ratio')
  const ic = indVal('interest_coverage')
  const ctp = indVal('cash_to_profit')
  const riskList = risks.value || []
  const highCnt = riskList.filter((r) => r.level === 'high').length
  const medCnt = riskList.filter((r) => r.level === 'medium').length

  return {
    debtLine: isFinancialCompany.value
      ? `金融主体（负债率 ${fmtNum(dr, '%')} 不作为风险判据）`
      : `${fmtNum(dr, '%')}（${dr != null && dr > 70 ? '杠杆偏高' : dr != null && dr <= 50 ? '杠杆安全' : '杠杆可控'}）`,
    liqLine: isFinancialCompany.value
      ? '金融企业不适用流动比率'
      : `流动比率 ${fmtNum(cr, ' 倍')} · 利息保障 ${fmtNum(ic, ' 倍')}`,
    ocfLine: `净利润现金含量 ${fmtNum(ctp, ' 倍')}（${ctp != null && ctp >= 0.8 ? '造血覆盖良好' : '建议核查经营现金流'}）`,
    alertLine: `共 ${riskList.length} 条（高风险 ${highCnt} · 中风险 ${medCnt}），请重点复核风险明细与关联方往来。`,
  }
})

const categoryFilters = [
  { key: 'all', label: '全部' },
  { key: 'profitability', label: '盈利能力' },
  { key: 'growth', label: '成长能力' },
  { key: 'solvency', label: '偿债能力' },
  { key: 'operation', label: '营运能力' },
  { key: 'cashflow', label: '现金流质量' },
]

const levelMap = { high: '高风险', medium: '中风险', low: '提示' }
const sourceMap = {
  text: '文本行解析',
  table: '表格解析',
  derived: '公式推导',
  llm: '大模型补全',
  sec_xbrl: 'SEC XBRL 官方',
  sec_html_table: 'SEC 报表直采',
}

const reportCurrency = computed(() => report.value?.financials?.currency || 'CNY')
const yiUnit = computed(() => currencyYiUnit(reportCurrency.value))
const valCurrency = computed(() => valuation.value?.quote_currency || 'CNY')
const valYiUnit = computed(() => currencyYiUnit(valCurrency.value))
const valBaseUnit = computed(() => currencyBaseUnit(valCurrency.value))
const susCurrency = computed(() => sustainability.value?.currency || reportCurrency.value)
const susYiUnit = computed(() => currencyYiUnit(susCurrency.value))

const fairPricePinPct = computed(() => {
  const fv = valuation.value?.fair_value
  const p = valuation.value?.quote?.price
  if (!fv?.available || !p || !fv.hist_p20_price || !fv.hist_p80_price || fv.hist_p80_price <= fv.hist_p20_price) return null
  const lo = fv.hist_p20_price * 0.85
  const hi = fv.hist_p80_price * 1.15
  return Math.max(2, Math.min(98, Math.round(((p - lo) / (hi - lo)) * 100)))
})

const finItems = computed(() => report.value?.financials?.items || {})
const sections = computed(() => report.value?.financials?.sections || {})
const checks = computed(() => report.value?.financials?.checks || [])
const indicatorRows = computed(() => report.value?.indicators?.items || [])
const isFinancialCompany = computed(() => Boolean(report.value?.indicators?.is_financial_company))
const dupont = computed(() => report.value?.indicators?.dupont || null)
const altmanZ = computed(() => report.value?.indicators?.altman_z || null)
const altmanBadgeClass = computed(() => {
  const lv = altmanZ.value?.level
  if (lv === 'safe') return 'badge-done'
  if (lv === 'warning') return 'badge-medium'
  if (lv === 'danger') return 'badge-high'
  return 'badge-low'
})
const verification = computed(() => report.value?.analysis_verification || null)

// PDF 原文溯源抽屉
const pdfDrawer = ref({ visible: false, page: 1, query: '' })
function openPage(page, query = '') {
  const n = Number(page)
  if (!n || n < 1) return
  pdfDrawer.value = { visible: true, page: n, query: query || '' }
}

function formatFormulaHtml(formula) {
  if (!formula) return '—'
  const escaped = escapeHtml(formula)
  return escaped
    .replace(/\^\(([^)]+)\)/g, '<sup>$1</sup>')
    .replace(/¹⁄³/g, '<sup>1/3</sup>')
    .replace(/Z''|Z″/g, '<em>Z″</em>')
    .replace(/\bX([1-4])\b/g, '<em>X</em><sub>$1</sub>')
    .replace(/ - /g, ' − ')
}

function onMarkdownClick(e) {
  const link = e.target?.closest?.('.page-cite-link')
  if (!link) return
  e.preventDefault()
  const pg = Number(link.getAttribute('data-page'))
  if (pg > 0) openPage(pg, '')
}

// 利润结构瀑布图（兼容金融企业与负利润/负财务费用场景）
const waterfallOption = computed(() => {
  const f = finItems.value
  const rev = f.revenue?.current ?? f.total_revenue?.current
  const cost = isFinancialCompany.value ? null : f.operating_cost?.current
  const np = f.net_profit?.current
  if (rev == null || np == null || rev <= 0) return null
  const toYi = (v) => Number((v / 1e8).toFixed(2))
  const revY = toYi(rev)
  const expSum = ['selling_expense', 'admin_expense', 'rd_expense', 'finance_expense']
    .map((k) => f[k]?.current || 0)
    .reduce((a, b) => a + b, 0)
  const expY = toYi(expSum)
  const npY = toYi(np)

  let rowsMeta = []
  let helpers = []
  let bars = []

  if (cost != null) {
    const costY = toYi(cost)
    const grossY = Number((revY - costY).toFixed(2))
    const afterExp = Number((grossY - expY).toFixed(2))
    const otherY = Number((afterExp - npY).toFixed(2))
    rowsMeta = [
      { name: '营业收入', signed: revY, remain: revY, isTotal: true },
      { name: costY >= 0 ? '减:营业成本' : '营业成本冲回', signed: -costY, remain: grossY, isTotal: false },
      { name: '毛利润', signed: grossY, remain: grossY, isTotal: true },
      { name: expY >= 0 ? '减:期间费用' : '期间费用净收益', signed: -expY, remain: afterExp, isTotal: false },
      { name: '税费及其他净额', signed: -otherY, remain: npY, isTotal: false },
      { name: '净利润', signed: npY, remain: npY, isTotal: true },
    ]
    helpers = [
      0,
      Math.min(revY, grossY),
      0,
      Math.min(grossY, afterExp),
      Math.min(afterExp, npY),
      0,
    ]
    bars = [
      { value: revY, itemStyle: { color: '#1e293b', borderRadius: [5, 5, 0, 0] } },
      { value: Math.abs(costY), itemStyle: { color: costY >= 0 ? '#c28b7b' : '#6b9080', borderRadius: [5, 5, 5, 5] } },
      { value: grossY, itemStyle: { color: grossY >= 0 ? '#5b7699' : '#a65d57', borderRadius: grossY >= 0 ? [5, 5, 0, 0] : [0, 0, 5, 5] } },
      { value: Math.abs(expY), itemStyle: { color: expY >= 0 ? '#c9a97c' : '#6b9080', borderRadius: [5, 5, 5, 5] } },
      { value: Math.abs(otherY), itemStyle: { color: otherY >= 0 ? '#94a3b8' : '#6b9080', borderRadius: [5, 5, 5, 5] } },
      { value: npY, itemStyle: { color: npY >= 0 ? '#4e7f6d' : '#a65d57', borderRadius: npY >= 0 ? [5, 5, 0, 0] : [0, 0, 5, 5] } },
    ]
  } else {
    const afterExp = Number((revY - expY).toFixed(2))
    const otherY = Number((afterExp - npY).toFixed(2))
    rowsMeta = [
      { name: '营业收入', signed: revY, remain: revY, isTotal: true },
      { name: expY >= 0 ? '减:业务及管理费' : '费用净收益', signed: -expY, remain: afterExp, isTotal: false },
      { name: '信用减值/税费等', signed: -otherY, remain: npY, isTotal: false },
      { name: '净利润', signed: npY, remain: npY, isTotal: true },
    ]
    helpers = [0, Math.min(revY, afterExp), Math.min(afterExp, npY), 0]
    bars = [
      { value: revY, itemStyle: { color: '#1e293b', borderRadius: [5, 5, 0, 0] } },
      { value: Math.abs(expY), itemStyle: { color: expY >= 0 ? '#c9a97c' : '#6b9080', borderRadius: [5, 5, 5, 5] } },
      { value: Math.abs(otherY), itemStyle: { color: otherY >= 0 ? '#94a3b8' : '#6b9080', borderRadius: [5, 5, 5, 5] } },
      { value: npY, itemStyle: { color: npY >= 0 ? '#4e7f6d' : '#a65d57', borderRadius: npY >= 0 ? [5, 5, 0, 0] : [0, 0, 5, 5] } },
    ]
  }

  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params) => {
        const idx = params?.[0]?.dataIndex ?? 0
        const m = rowsMeta[idx]
        if (!m) return ''
        const pct = revY ? ((Math.abs(m.signed) / revY) * 100).toFixed(1) : '—'
        const signStr = m.isTotal ? `${m.signed.toFixed(2)}` : `${m.signed >= 0 ? '+' : ''}${m.signed.toFixed(2)}`
        return `<strong>${escapeHtml(m.name)}</strong><br/>金额：${signStr} ${escapeHtml(yiUnit.value)}（占营收 ${pct}%）<br/>该步后留存：${m.remain.toFixed(2)} ${escapeHtml(yiUnit.value)}`
      },
    },
    grid: { left: 16, right: 20, top: 44, bottom: 20, containLabel: true },
    xAxis: { type: 'category', data: rowsMeta.map((r) => r.name), axisLabel: { color: '#475569' } },
    yAxis: { type: 'value', name: yiUnit.value, nameGap: 14 },
    series: [
      {
        name: '辅助',
        type: 'bar',
        stack: 'wf',
        silent: true,
        tooltip: { show: false },
        itemStyle: { borderColor: 'transparent', color: 'transparent' },
        emphasis: { itemStyle: { borderColor: 'transparent', color: 'transparent' } },
        data: helpers,
      },
      {
        name: `金额(${yiUnit.value})`,
        type: 'bar',
        stack: 'wf',
        barMaxWidth: 72,
        label: {
          show: true,
          position: 'top',
          formatter: (p) => {
            const m = rowsMeta[p.dataIndex]
            if (!m) return p.value
            if (m.isTotal) return m.signed.toFixed(2)
            return `${m.signed >= 0 ? '+' : ''}${m.signed.toFixed(2)}`
          },
        },
        data: bars,
      },
    ],
  }
})

// 杜邦分解树状图
const dupontTreeOption = computed(() => {
  const dp = dupont.value?.current
  const f = finItems.value
  if (!dp || dp.roe == null) return null
  return {
    tooltip: { trigger: 'item', triggerOn: 'mousemove' },
    series: [
      {
        type: 'tree',
        top: '8%',
        left: '14%',
        bottom: '8%',
        right: '22%',
        symbolSize: 10,
        orient: 'LR',
        label: { position: 'top', verticalAlign: 'middle', align: 'center', fontSize: 12, backgroundColor: '#f8fafc', padding: [4, 8], borderRadius: 6, borderColor: '#cbd5e1', borderWidth: 1 },
        leaves: { label: { position: 'right', align: 'left' } },
        expandAndCollapse: false,
        data: [
          {
            name: `ROE\n${fmtNum(dp.roe, '%')}`,
            itemStyle: { color: '#1e293b', borderColor: '#1e293b' },
            children: [
              {
                name: `销售净利率\n${fmtNum(dp.net_margin, '%')}`,
                children: [
                  { name: `净利润：${fmtAmount(f.net_profit?.current, reportCurrency.value)}` },
                  { name: `营业收入：${fmtAmount(f.revenue?.current ?? f.total_revenue?.current, reportCurrency.value)}` },
                ],
              },
              {
                name: `总资产周转率\n${fmtNum(dp.asset_turnover, '次')}`,
                children: [
                  { name: `资产总计：${fmtAmount(f.total_assets?.current, reportCurrency.value)}` },
                ],
              },
              {
                name: `权益乘数\n${fmtNum(dp.equity_multiplier, '倍')}`,
                children: [
                  { name: `所有者权益：${fmtAmount(f.total_equity?.current, reportCurrency.value)}` },
                  { name: `负债合计：${fmtAmount(f.total_liabilities?.current, reportCurrency.value)}` },
                ],
              },
            ],
          },
        ],
      },
    ],
  }
})
const CORE_EXTRACT_KEYS = [
  'cash', 'accounts_receivable', 'inventory', 'current_assets', 'fixed_assets', 'total_assets',
  'current_liabilities', 'total_liabilities', 'total_equity', 'parent_equity',
  'revenue', 'operating_cost', 'selling_expense', 'admin_expense', 'finance_expense',
  'operating_profit', 'total_profit', 'net_profit', 'parent_net_profit',
  'operating_cash_flow', 'investing_cash_flow', 'financing_cash_flow',
]

const extractStats = computed(() => {
  const f = finItems.value
  const total = CORE_EXTRACT_KEYS.length
  const filled = CORE_EXTRACT_KEYS.filter((k) => {
    if (k === 'revenue') return f.revenue?.current != null || f.total_revenue?.current != null
    return f[k]?.current != null
  }).length
  const validChecks = checks.value.filter((c) => c.passed !== null)
  const checksPassed = validChecks.filter((c) => c.passed === true).length
  return {
    filled,
    total,
    pct: total ? Math.round((filled / total) * 100) : 0,
    checksPassed,
    checksTotal: validChecks.length,
  }
})

const filteredIndicators = computed(() => {
  let rows =
    categoryFilter.value === 'all'
      ? indicatorRows.value
      : indicatorRows.value.filter((r) => r.category === categoryFilter.value)
  const kw = indSearch.value.trim().toLowerCase()
  if (kw) {
    rows = rows.filter(
      (r) =>
        (r.name || '').toLowerCase().includes(kw) ||
        (r.formula || '').toLowerCase().includes(kw) ||
        (r.key || '').toLowerCase().includes(kw)
    )
  }
  return rows
})
const scores = computed(() => report.value?.indicators?.scores || {})
const risks = computed(() => report.value?.risks || [])

function yoyClass(cur, prev) {
  if (cur == null || prev == null || prev === 0) return ''
  return cur >= prev ? 'trend-up' : 'trend-down'
}

const kpis = computed(() => {
  const f = finItems.value
  const byKey = Object.fromEntries(indicatorRows.value.map((r) => [r.key, r]))
  const revCur = f.revenue?.current ?? f.total_revenue?.current
  const revPrev = f.revenue?.previous ?? f.total_revenue?.previous
  return [
    {
      label: '营业收入',
      value: fmtAmount(revCur, reportCurrency.value),
      sub: `同比 ${fmtYoY(revCur, revPrev)}`,
    },
    {
      label: '归母净利润',
      value: fmtAmount(f.parent_net_profit?.current ?? f.net_profit?.current, reportCurrency.value),
      sub: `同比 ${fmtYoY(f.parent_net_profit?.current ?? f.net_profit?.current, f.parent_net_profit?.previous ?? f.net_profit?.previous)}`,
    },
    {
      label: '经营现金流净额',
      value: fmtAmount(f.operating_cash_flow?.current, reportCurrency.value),
      sub: `经营现金流/净利润 ${fmtNum(byKey.cash_to_profit?.value, '倍')}`,
    },
    {
      label: 'ROE / 资产负债率',
      value: `${fmtNum(byKey.roe?.value, '%')} / ${fmtNum(byKey.debt_ratio?.value, '%')}`,
      sub: `毛利率 ${fmtNum(byKey.gross_margin?.value, '%')}`,
    },
  ]
})

const statements = computed(() => {
  const all = Object.entries(finItems.value).map(([key, val]) => ({ key, ...val }))
  return [
    { key: 'balance', label: '合并资产负债表', items: all.filter((i) => i.statement === 'balance') },
    { key: 'income', label: '合并利润表', items: all.filter((i) => i.statement === 'income') },
    { key: 'cashflow', label: '合并现金流量表', items: all.filter((i) => i.statement === 'cashflow') },
  ]
})

const radarOption = computed(() => ({
  tooltip: {},
  radar: {
    indicator: [
      { name: '偿债能力', max: 100 },
      { name: '盈利能力', max: 100 },
      { name: '营运能力', max: 100 },
      { name: '成长能力', max: 100 },
      { name: '现金流质量', max: 100 },
    ],
  },
  series: [
    {
      type: 'radar',
      data: [
        {
          name: report.value?.company_name || '综合评分',
          value: [
            scores.value.solvency ?? 0,
            scores.value.profitability ?? 0,
            scores.value.operation ?? 0,
            scores.value.growth ?? 0,
            scores.value.cashflow ?? 0,
          ],
          areaStyle: { color: 'rgba(30, 41, 59, 0.14)' },
          lineStyle: { color: '#1e293b', width: 2 },
          itemStyle: { color: '#1e293b' },
        },
      ],
    },
  ],
}))

const indicatorBarOption = computed(() => {
  const keys = ['gross_margin', 'net_margin', 'roe', 'roa', 'debt_ratio']
  const byKey = Object.fromEntries(indicatorRows.value.map((r) => [r.key, r]))
  const picked = keys.map((k) => byKey[k]).filter(Boolean)
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.03)' } } },
    legend: { data: ['本期 (%)', '上期 (%)'], icon: 'roundRect', itemWidth: 10, itemHeight: 10, textStyle: { color: '#64748b' } },
    grid: { left: 16, right: 16, top: 38, bottom: 20, containLabel: true },
    xAxis: { type: 'category', axisLine: { lineStyle: { color: '#e2e8f0' } }, axisTick: { show: false }, axisLabel: { color: '#475569' }, data: picked.map((r) => r.name) },
    yAxis: { type: 'value', axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#94a3b8', formatter: '{value}%' }, splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
    series: [
      { name: '本期 (%)', type: 'bar', barMaxWidth: 26, data: picked.map((r) => r.value), itemStyle: { color: '#1e293b', borderRadius: [5, 5, 0, 0] } },
      { name: '上期 (%)', type: 'bar', barMaxWidth: 26, data: picked.map((r) => r.previous), itemStyle: { color: '#cbd5e1', borderRadius: [5, 5, 0, 0] } },
    ],
  }
})

// 估值图表
const valHistoryOption = computed(() => {
  const m = valChartMetric.value
  const series = valuation.value?.history_5y?.series || []
  const stat = valuation.value?.history_5y?.[m] || {}
  const markLines = []
  if (stat.p20 != null) markLines.push({ yAxis: stat.p20, name: '20%分位', lineStyle: { color: '#5b8e7d', type: 'dashed' } })
  if (stat.median != null) markLines.push({ yAxis: stat.median, name: '中位数', lineStyle: { color: '#b58b5a', type: 'dashed' } })
  if (stat.p80 != null) markLines.push({ yAxis: stat.p80, name: '80%分位', lineStyle: { color: '#b86b6b', type: 'dashed' } })
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 14, right: 20, top: 20, bottom: 20, containLabel: true },
    xAxis: { type: 'category', axisLine: { lineStyle: { color: '#e2e8f0' } }, axisTick: { show: false }, axisLabel: { color: '#94a3b8' }, data: series.map((s) => s.date) },
    yAxis: { type: 'value', scale: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#94a3b8' }, splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
    series: [
      {
        name: m.toUpperCase(),
        type: 'line',
        showSymbol: false,
        smooth: true,
        data: series.map((s) => s[m]),
        lineStyle: { color: '#1e293b', width: 2 },
        areaStyle: { color: 'rgba(30, 41, 59, 0.06)' },
        markLine: { silent: true, symbol: 'none', data: markLines },
      },
    ],
  }
})

const valIndustryOption = computed(() => {
  const v = valuation.value
  if (!v) return {}
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.03)' } } },
    legend: { data: ['本公司', '行业中位数', '行业均值'], icon: 'roundRect', itemWidth: 10, itemHeight: 10, textStyle: { color: '#64748b' } },
    grid: { left: 14, right: 16, top: 38, bottom: 20, containLabel: true },
    xAxis: { type: 'category', axisLine: { lineStyle: { color: '#e2e8f0' } }, axisTick: { show: false }, axisLabel: { color: '#475569' }, data: ['PE(TTM)', 'PB', 'PS'] },
    yAxis: { type: 'value', axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#94a3b8' }, splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
    series: [
      { name: '本公司', type: 'bar', barMaxWidth: 24, data: [v.metrics.pe_ttm, v.metrics.pb, v.metrics.ps], itemStyle: { color: '#1e293b', borderRadius: [5, 5, 0, 0] } },
      { name: '行业中位数', type: 'bar', barMaxWidth: 24, data: [v.industry.pe.median, v.industry.pb.median, v.industry.ps.median], itemStyle: { color: '#6b9080', borderRadius: [5, 5, 0, 0] } },
      { name: '行业均值', type: 'bar', barMaxWidth: 24, data: [v.industry.pe.mean, v.industry.pb.mean, v.industry.ps.mean], itemStyle: { color: '#cbd5e1', borderRadius: [5, 5, 0, 0] } },
    ],
  }
})

const valCompareRows = computed(() => {
  const v = valuation.value
  if (!v) return []
  return [
    { name: 'PE (TTM)', cur: v.metrics.pe_ttm, hist: v.history_5y.pe, ind: v.industry.pe },
    { name: 'PB (MRQ)', cur: v.metrics.pb, hist: v.history_5y.pb, ind: v.industry.pb },
    { name: 'PS (TTM)', cur: v.metrics.ps, hist: v.history_5y.ps, ind: v.industry.ps },
  ]
})

// 盈利可持续性三线趋势图
const susChartOption = computed(() => {
  const rows = sustainability.value?.series || []
  const toYi = (v) => (v == null ? null : Number((v / 1e8).toFixed(2)))
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['营业收入', '净利润', '经营现金流净额'], icon: 'roundRect', itemWidth: 10, itemHeight: 10, textStyle: { color: '#64748b' } },
    grid: { left: 16, right: 16, top: 38, bottom: 20, containLabel: true },
    xAxis: { type: 'category', axisLine: { lineStyle: { color: '#e2e8f0' } }, axisTick: { show: false }, axisLabel: { color: '#475569' }, data: rows.map((r) => r.year) },
    yAxis: { type: 'value', name: susYiUnit.value, nameTextStyle: { color: '#94a3b8' }, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#94a3b8' }, splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
    series: [
      { name: '营业收入', type: 'bar', barMaxWidth: 32, data: rows.map((r) => toYi(r.revenue)), itemStyle: { color: '#cbd5e1', borderRadius: [5, 5, 0, 0] } },
      { name: '净利润', type: 'line', smooth: true, symbolSize: 7, data: rows.map((r) => toYi(r.net_profit)), lineStyle: { width: 2.5, color: '#1e293b' }, itemStyle: { color: '#1e293b' } },
      { name: '经营现金流净额', type: 'line', smooth: true, symbolSize: 7, data: rows.map((r) => toYi(r.operating_cash_flow)), lineStyle: { width: 2.5, type: 'dashed', color: '#5b8e7d' }, itemStyle: { color: '#5b8e7d' } },
    ],
  }
})

function goTabOrFallback(preferred, fallback = 'overview') {
  const allowed = visibleTabs.value.map((t) => t.key)
  const target = allowed.includes(preferred) ? preferred : (allowed.includes(fallback) ? fallback : allowed[0] || 'overview')
  return switchTab(target)
}

async function switchTab(key) {
  activeTab.value = key
  if (key === 'business' && !report.value?.business_profile) {
    await loadBusinessProfile(false)
  } else if (key === 'valuation' && !valuation.value && report.value?.stock_code) {
    await loadValuation(false)
  } else if (key === 'sustainability' && !sustainability.value && report.value?.stock_code) {
    await loadSustainability()
  } else if (key === 'chat' && !historyLoaded.value) {
    await loadChatHistory()
  }
}

async function loadBusinessProfile(force = false) {
  if (!report.value || report.value.status !== 'done' || bizLoading.value) return
  if (!force && report.value.business_profile) return
  bizLoading.value = true
  error.value = ''
  const targetId = route.params.id
  try {
    const profile = await refreshBusinessProfile(targetId)
    if (!alive || !report.value || String(route.params.id) !== String(targetId)) return
    report.value = { ...report.value, business_profile: profile }
  } catch (e) {
    if (alive) error.value = e.message
  } finally {
    if (alive) bizLoading.value = false
  }
}

function isFiniteNum(v) {
  return typeof v === 'number' && Number.isFinite(v)
}

async function loadValuation(useManual = false) {
  if (!report.value?.stock_code) return
  const params = {}
  if (useManual) {
    if (isFiniteNum(manualVal.value.price) && manualVal.value.price > 0) params.price = manualVal.value.price
    if (isFiniteNum(manualVal.value.total_shares_yi) && manualVal.value.total_shares_yi > 0) {
      params.total_shares_yi = manualVal.value.total_shares_yi
    }
    if (isFiniteNum(manualVal.value.dividend) && manualVal.value.dividend >= 0) {
      params.dividend = manualVal.value.dividend
    }
    if (isFiniteNum(dcfParams.value.wacc)) {
      if (dcfParams.value.wacc < 4 || dcfParams.value.wacc > 20) {
        error.value = 'WACC 需在 4% ~ 20% 之间'
        return
      }
      params.wacc = dcfParams.value.wacc
    }
    if (isFiniteNum(dcfParams.value.growth_5y)) {
      if (dcfParams.value.growth_5y < -10 || dcfParams.value.growth_5y > 30) {
        error.value = '5 年增速需在 -10% ~ 30% 之间'
        return
      }
      params.growth_5y = dcfParams.value.growth_5y
    }
    if (isFiniteNum(dcfParams.value.terminal_growth)) {
      if (dcfParams.value.terminal_growth < 0 || dcfParams.value.terminal_growth > 6) {
        error.value = '永续增速需在 0% ~ 6% 之间'
        return
      }
      params.terminal_growth = dcfParams.value.terminal_growth
    }
    if (params.wacc != null && params.terminal_growth != null && params.wacc <= params.terminal_growth) {
      error.value = '折现率 WACC 必须大于永续增速'
      return
    }
  }
  const seq = ++valSeq
  valLoading.value = true
  error.value = ''
  try {
    const res = await getCompanyValuation(report.value.stock_code, params)
    if (!alive || seq !== valSeq) return
    valuation.value = res
  } catch (e) {
    if (alive && seq === valSeq) error.value = e.message
  } finally {
    if (alive && seq === valSeq) valLoading.value = false
  }
}

async function resetManualValuation() {
  manualVal.value = { price: null, total_shares_yi: null, dividend: null }
  dcfParams.value = { wacc: 9.0, growth_5y: null, terminal_growth: 2.5 }
  await loadValuation(false)
}

async function loadSustainability() {
  if (!report.value?.stock_code) return
  const seq = ++susSeq
  susLoading.value = true
  error.value = ''
  try {
    const res = await getCompanySustainability(report.value.stock_code)
    if (!alive || seq !== susSeq) return
    sustainability.value = res
  } catch (e) {
    if (alive && seq === susSeq) error.value = e.message
  } finally {
    if (alive && seq === susSeq) susLoading.value = false
  }
}

function renderMdWithCitations(md) {
  return renderSafeMarkdown(md || '', { linkifyPages: true })
}

const analysisHtml = computed(() => renderMdWithCitations(report.value?.analysis))

// 流式智能分析报告 + 多视角
const perspectives = [
  { key: 'investor', label: '价值投资者' },
  { key: 'plain', label: '小白大白话' },
  { key: 'credit', label: '信贷风控审计' },
  { key: 'growth', label: '成长股研究员' },
]
const perspective = ref(modeInfo.value.perspective || 'investor')
const reanalyzing = ref(false)
const streamStats = ref(null)

watch(viewMode, (m) => {
  if (modeInfo.value.perspective) {
    perspective.value = modeInfo.value.perspective
  }
  const allowed = visibleTabs.value.map((t) => t.key)
  if (!allowed.includes(activeTab.value)) {
    switchTab(modeInfo.value.defaultTab || allowed[0] || 'overview')
  } else if (m === 'investor' && activeTab.value === 'overview') {
    switchTab('business')
  }
})

async function onStartStreamReanalyze() {
  if (!report.value || reanalyzing.value) return
  if (reanalyzeAbort) {
    reanalyzeAbort.abort()
    reanalyzeAbort = null
  }
  activeTab.value = 'analysis'
  reanalyzing.value = true
  error.value = ''
  streamStats.value = null
  const targetId = route.params.id
  const prevAnalysis = report.value.analysis
  const prevVerification = report.value.analysis_verification
  report.value = { ...report.value, analysis: '', analysis_verification: null }
  const controller = new AbortController()
  reanalyzeAbort = controller
  try {
    await streamReanalyzeReport(targetId, perspective.value, {
      signal: controller.signal,
      onDelta: (chunk) => {
        if (!alive || !report.value || String(route.params.id) !== String(targetId)) return
        report.value.analysis = (report.value.analysis || '') + chunk
      },
      onDone: (meta) => {
        if (!alive || !report.value || String(route.params.id) !== String(targetId)) return
        streamStats.value = { ttft: meta.ttft_seconds ?? '—', elapsed: meta.elapsed_seconds ?? '—' }
        if (meta.verification) {
          report.value = { ...report.value, analysis_verification: meta.verification }
        }
      },
    })
  } catch (e) {
    if (e?.name !== 'AbortError' && alive) {
      error.value = e.message
    }
    if (alive && report.value && !report.value.analysis && String(route.params.id) === String(targetId)) {
      report.value = { ...report.value, analysis: prevAnalysis, analysis_verification: prevVerification }
    }
  } finally {
    if (reanalyzeAbort === controller) {
      reanalyzeAbort = null
      reanalyzing.value = false
    }
  }
}

// RAG 流式问答 + 历史持久化
const question = ref('')
const lastAskedQuery = ref('')
const messages = ref([])
const chatLoading = ref(false)
const historyLoading = ref(false)
const historyLoaded = ref(false)
const presetQuestions = [
  '公司的主营业务和核心产品是什么？',
  '本期营业收入和净利润变化的主要原因是什么？',
  '公司盈利是否具有可持续性？现金流匹配情况如何？',
  '年报中提示了哪些主要经营风险？',
]

async function loadChatHistory() {
  const targetId = route.params.id
  historyLoading.value = true
  try {
    const rows = await getChatHistory(targetId)
    if (!alive || String(route.params.id) !== String(targetId)) return
    let lastUserQ = ''
    messages.value = rows.map((r) => {
      if (r.role === 'user') lastUserQ = r.content || ''
      return {
        role: r.role,
        content: r.content,
        sources: r.sources || [],
        retrieval_mode: r.retrieval_mode,
        streaming: false,
        query: r.role === 'assistant' ? lastUserQ : '',
      }
    })
    historyLoaded.value = true
    scrollChatBottom()
  } catch {
    // 忽略历史加载异常，不影响提问
  } finally {
    if (alive && String(route.params.id) === String(targetId)) historyLoading.value = false
  }
}

async function onClearChat() {
  if (chatAbort) {
    chatAbort.abort()
    chatAbort = null
  }
  chatLoading.value = false
  try {
    await clearChatHistory(route.params.id)
    messages.value = []
  } catch (e) {
    error.value = e.message
  }
}

function exportChatMd() {
  const lines = [`# ${report.value?.company_name || '财报'} (${report.value?.year || ''}) 智能问答记录`, '']
  for (const m of messages.value) {
    lines.push(m.role === 'user' ? `## 提问：${m.content}` : m.content)
    lines.push('')
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${report.value?.company_name || '财报'}_问答记录.md`
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

function scrollChatBottom() {
  nextTick(() => {
    if (chatBoxEl.value) {
      chatBoxEl.value.scrollTop = chatBoxEl.value.scrollHeight
    }
  })
}

async function askQuestion(q) {
  const text = (q || '').trim()
  if (!text || chatLoading.value || historyLoading.value) return
  const targetId = route.params.id
  question.value = ''
  lastAskedQuery.value = text
  error.value = ''
  const history = messages.value.filter((m) => m.content).map((m) => ({ role: m.role, content: m.content }))
  messages.value.push({ role: 'user', content: text })
  const assistantMsg = reactive({ role: 'assistant', content: '', sources: [], retrieval_mode: null, streaming: true, query: text })
  messages.value.push(assistantMsg)
  scrollChatBottom()
  chatLoading.value = true
  const controller = new AbortController()
  chatAbort = controller
  try {
    await streamChatWithReport(targetId, text, history, {
      signal: controller.signal,
      onSources: (srcs) => {
        if (!alive || String(route.params.id) !== String(targetId)) return
        assistantMsg.sources = srcs
        if (srcs?.[0]?.retrieval_mode) assistantMsg.retrieval_mode = srcs[0].retrieval_mode
        scrollChatBottom()
      },
      onDelta: (chunk) => {
        if (!alive || String(route.params.id) !== String(targetId)) return
        assistantMsg.content += chunk
        scrollChatBottom()
      },
      onDone: (meta) => {
        if (!alive || String(route.params.id) !== String(targetId)) return
        if (meta?.retrieval_mode) assistantMsg.retrieval_mode = meta.retrieval_mode
        assistantMsg.streaming = false
      },
    })
  } catch (e) {
    if (e?.name !== 'AbortError' && alive) {
      error.value = e.message
    }
    if (!assistantMsg.content) {
      const idx = messages.value.indexOf(assistantMsg)
      if (idx !== -1) messages.value.splice(idx, 1)
    }
  } finally {
    assistantMsg.streaming = false
    if (chatAbort === controller) {
      chatAbort = null
      chatLoading.value = false
    }
  }
}

async function onOpenPdf() {
  error.value = ''
  try {
    await openReportPdf(route.params.id, report.value?.filename || 'report.pdf')
  } catch (e) {
    error.value = e.message
  }
}

async function onExportXlsx() {
  error.value = ''
  try {
    const name = `${report.value.company_name || '财报'}_${report.value.year || ''}_财务分析研报.xlsx`
    await downloadExport(route.params.id, 'xlsx', name)
  } catch (e) {
    error.value = e.message
  }
}

async function onExportHtml() {
  error.value = ''
  try {
    const name = `${report.value.company_name || '财报'}_${report.value.year || ''}_深度研究简报.html`
    await downloadExport(route.params.id, 'html', name)
  } catch (e) {
    error.value = e.message
  }
}

async function onExportMd() {
  error.value = ''
  try {
    const name = `${report.value.company_name || '财报'}_${report.value.year || ''}_智能分析报告.md`
    await downloadExport(route.params.id, 'markdown', name)
  } catch (e) {
    error.value = e.message
  }
}

function onPrint() {
  window.print()
}

function clearPollTimer() {
  if (timer) {
    clearTimeout(timer)
    timer = null
  }
}

let preloadedCode = ''
async function load() {
  const seq = ++loadSeq
  const targetId = route.params.id
  clearPollTimer()
  try {
    const res = await getReport(targetId)
    if (!alive || seq !== loadSeq || String(route.params.id) !== String(targetId)) return
    report.value = res
    const busy = report.value.status === 'pending' || report.value.status === 'processing'
    if (busy && alive) {
      timer = setTimeout(load, 2500)
    }
    // 若当前默认落点在“业务与关联方”页签且尚未加载画像，自动触发拉取
    if (report.value.status === 'done' && activeTab.value === 'business' && !report.value.business_profile) {
      loadBusinessProfile(false)
    }
    // 报告已完成且有股票代码时，静默预加载盈利可持续性、估值摘要与同公司历年列表
    if (report.value.status === 'done' && report.value.stock_code && preloadedCode !== report.value.stock_code) {
      const code = report.value.stock_code
      preloadedCode = code
      const curSusSeq = ++susSeq
      const curValSeq = ++valSeq
      getCompanySustainability(code)
        .then((d) => {
          if (alive && curSusSeq === susSeq && preloadedCode === code) sustainability.value = d
        })
        .catch(() => {})
      getCompanyValuation(code)
        .then((d) => {
          if (alive && curValSeq === valSeq && preloadedCode === code) valuation.value = d
        })
        .catch(() => {})
      listReports({ stock_code: code, status: 'done' })
        .then((rows) => {
          if (alive && preloadedCode === code) {
            siblingReports.value = (rows || []).sort((a, b) => (b.year || 0) - (a.year || 0) || b.id - a.id)
          }
        })
        .catch(() => {})
    }
  } catch (e) {
    if (alive && seq === loadSeq) error.value = e.message
  } finally {
    if (alive && seq === loadSeq) reportLoading.value = false
  }
}

watch(
  () => route.params.id,
  (newId, oldId) => {
    if (newId && newId !== oldId) {
      clearPollTimer()
      chatAbort?.abort()
      chatAbort = null
      reanalyzeAbort?.abort()
      reanalyzeAbort = null
      chatLoading.value = false
      reanalyzing.value = false
      report.value = null
      reportLoading.value = true
      error.value = ''
      fullSearchRes.value = null
      messages.value = []
      historyLoaded.value = false
      preloadedCode = ''
      valuation.value = null
      sustainability.value = null
      siblingReports.value = []
      load()
    }
  }
)

onMounted(() => {
  alive = true
  load()
})
onBeforeUnmount(() => {
  alive = false
  clearPollTimer()
  chatAbort?.abort()
  chatAbort = null
  reanalyzeAbort?.abort()
  reanalyzeAbort = null
})
</script>

<style scoped>
.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.decision-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}
.persona-brief-card {
  border-color: var(--border-strong);
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
}
.persona-brief-lead {
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--text);
}
.persona-brief-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.persona-brief-box {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 11px 13px;
}
.persona-brief-text {
  font-size: 12.8px;
  line-height: 1.55;
  color: var(--text);
  margin-top: 4px;
}
@media (max-width: 900px) {
  .persona-brief-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 560px) {
  .persona-brief-grid {
    grid-template-columns: 1fr;
  }
}
.decision-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 13px;
  padding: 16px 18px;
  cursor: pointer;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.02);
  transition: transform 0.16s var(--ease), box-shadow 0.16s var(--ease), border-color 0.16s var(--ease);
}
.decision-card:hover {
  transform: translateY(-1px);
  border-color: var(--border-strong);
  box-shadow: var(--shadow-hover);
}
.decision-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.decision-q {
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
}
.decision-verdict {
  font-size: 16.5px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--text);
  margin-bottom: 4px;
}
.decision-sub {
  font-size: 12px;
  color: var(--muted);
}
.fv-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.fv-cell {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 10px;
  text-align: center;
}
.fv-mid {
  background: var(--primary-soft);
  border-color: rgba(29, 78, 216, 0.18);
}
.fv-bar-wrap {
  margin-top: 22px;
}
.fv-bar {
  position: relative;
  height: 10px;
  border-radius: 999px;
  display: flex;
  overflow: visible;
  margin-bottom: 6px;
}
.fv-zone-low { flex: 1; background: #d5e5de; border-radius: 999px 0 0 999px; }
.fv-zone-fair { flex: 1.4; background: #dbe3ec; }
.fv-zone-high { flex: 1; background: #edd5d8; border-radius: 0 999px 999px 0; }
.fv-pin {
  position: absolute;
  top: -4px;
  width: 18px;
  height: 18px;
  margin-left: -9px;
  border-radius: 50%;
  background: #1e293b;
  border: 3px solid #fff;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.3);
}
.fv-pin-tag {
  position: absolute;
  bottom: 20px;
  left: 50%;
  transform: translateX(-50%);
  white-space: nowrap;
  font-size: 11px;
  font-weight: 600;
  color: #1e293b;
  background: #f8fafc;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 1px 6px;
}
.dcf-params {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: flex-end;
  margin-top: 6px;
}
.dcf-params label {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 11.5px;
  color: var(--muted);
}
.dcf-input {
  width: 78px;
  padding: 5px 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 13px;
}
.year-switch-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
}
.year-switch-pill {
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: #f8fafc;
  color: var(--text);
  font-size: 12px;
  font-weight: 500;
}
.year-switch-pill:hover {
  border-color: var(--primary);
  color: var(--primary);
}
.year-switch-pill.active {
  background: var(--ink);
  border-color: var(--ink);
  color: #fff;
}
.full-search-panel {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px dashed var(--border);
}
.full-search-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 260px;
  overflow-y: auto;
}
.full-search-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: #f8fafc;
  cursor: pointer;
}
.full-search-item:hover {
  background: #eff6ff;
  border-color: #93c5fd;
}
.full-search-snippet {
  font-size: 12.5px;
  color: var(--text);
  line-height: 1.5;
}
@media (max-width: 900px) {
  .decision-strip,
  .fv-grid {
    grid-template-columns: 1fr;
  }
}
.biz-summary {
  padding: 12px 16px;
  border-radius: 8px;
  background: var(--primary-soft);
  border-left: 4px solid var(--primary);
  font-size: 15px;
  font-weight: 500;
  color: #1e3a8a;
}
.biz-box {
  padding: 14px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid var(--border);
}
.product-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 14px;
}
.product-card {
  padding: 14px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: #fafcff;
}
.product-share {
  font-size: 13px;
  color: var(--primary);
}
.retail-decision-card {
  border-color: rgba(5, 150, 105, 0.22);
}
.retail-action-banner {
  padding: 12px 15px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: #ffffff;
}
.ra-green {
  background: rgba(5, 150, 105, 0.06);
  border-color: rgba(5, 150, 105, 0.24);
}
.ra-yellow {
  background: rgba(217, 119, 6, 0.06);
  border-color: rgba(217, 119, 6, 0.24);
}
.ra-red {
  background: rgba(220, 38, 38, 0.06);
  border-color: rgba(220, 38, 38, 0.24);
}
.ra-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
}
.ra-desc {
  font-size: 13px;
  color: var(--text-secondary);
  margin-top: 3px;
  line-height: 1.55;
}
.pb-headline {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
  margin-top: 4px;
  line-height: 1.4;
}
.pb-good {
  border-top: 2px solid #059669;
}
.pb-warn {
  border-top: 2px solid #d97706;
}
.procon-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;
}
.procon-box {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 11px 14px;
}
.pro-box {
  border-color: rgba(5, 150, 105, 0.2);
}
.con-box {
  border-color: rgba(217, 119, 6, 0.24);
}
.procon-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text);
  margin-bottom: 6px;
}
.procon-box ul {
  margin: 0;
  padding-left: 17px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}
.risk-check-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}
.chk-dot {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 999px;
}
.chk-pass {
  background: rgba(5, 150, 105, 0.1);
  color: #047857;
}
.chk-warn {
  background: rgba(217, 119, 6, 0.12);
  color: #b45309;
}
.chk-fail {
  background: rgba(220, 38, 38, 0.1);
  color: #b91c1c;
}
.dupont-flow {
  display: flex;
  align-items: stretch;
  gap: 10px;
  flex-wrap: wrap;
}
.dupont-node {
  flex: 1;
  min-width: 170px;
  background: #f8fafc;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
}
.dupont-root {
  background: var(--primary-soft);
  border-color: #93c5fd;
}
.dupont-op {
  display: flex;
  align-items: center;
  font-size: 22px;
  font-weight: 700;
  color: var(--muted);
}
.val-rating {
  min-width: 120px;
  text-align: center;
  padding: 12px 20px;
  border-radius: 10px;
  color: #fff;
}
.rating-undervalued, .sus-high { background: #265949; }
.rating-fair, .sus-medium { background: #1e293b; }
.rating-overvalued, .sus-low { background: #8c3b3b; }
.rating-unknown { background: #64748b; }

.chat-box {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  min-height: 280px;
  max-height: 540px;
  overflow-y: auto;
  background: #f9fafb;
}
.chat-msg {
  display: flex;
  margin-bottom: 12px;
}
.chat-msg.user {
  justify-content: flex-end;
}
.chat-bubble {
  max-width: 82%;
  padding: 10px 14px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid var(--border);
  font-size: 14px;
}
@media (max-width: 960px) {
  .risk-check-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 900px) {
  .grid-3,
  .procon-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .risk-check-grid {
    grid-template-columns: 1fr;
  }
  .dupont-flow {
    flex-direction: column;
  }
  .dupont-op {
    justify-content: center;
    font-size: 18px;
    line-height: 1;
  }
  .chat-bubble {
    max-width: 92%;
  }
}
.chat-msg.user .chat-bubble {
  background: var(--ink);
  color: #fff;
  border-color: var(--ink);
}
.chat-user-text {
  color: #ffffff;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.6;
}
.chat-input {
  flex: 1;
  min-width: 0;
  height: 42px;
  padding: 0 14px;
  border: 1px solid var(--border-strong);
  border-radius: 10px;
  font-size: 14px;
}
.source-item {
  margin-top: 6px;
  padding: 6px 8px;
  background: #f8fafc;
  border-left: 2px solid #cbd5e1;
  color: var(--muted);
}
.cite-link-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 8px;
  border-radius: 6px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  cursor: pointer;
}
.cite-link-btn:hover {
  background: #dbeafe;
}
:deep(.page-cite-link) {
  display: inline;
  border: none;
  font: inherit;
  cursor: pointer;
  color: #1d4ed8;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
  font-weight: 600;
  padding: 0 3px;
  border-radius: 3px;
  background: #eff6ff;
}
:deep(.page-cite-link:hover) {
  background: #dbeafe;
}
.analysis-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border);
}
.verify-banner {
  padding: 10px 14px;
  border-radius: 8px;
  margin-bottom: 14px;
  font-size: 13px;
  border: 1px solid var(--border);
}
.verify-verified {
  background: #ecfdf5;
  border-color: #a7f3d0;
  color: #065f46;
}
.verify-warning {
  background: #fffbeb;
  border-color: #fde68a;
  color: #92400e;
}
.verify-unverified {
  background: #f8fafc;
  color: var(--muted);
}
.altman-layout {
  display: flex;
  justify-content: space-between;
  align-items: stretch;
  gap: 20px;
  flex-wrap: wrap;
}
.altman-main {
  flex: 1;
  min-width: 280px;
}
.altman-verdict {
  font-size: 14.5px;
  font-weight: 500;
  color: var(--text);
  margin-bottom: 12px;
}
.math-var,
.math-eq {
  font-family: "Cambria Math", "Times New Roman", Georgia, serif;
}
.math-var {
  font-style: italic;
  padding-right: 1px;
}
.math-eq var {
  font-style: italic;
  font-weight: 500;
}
.math-eq sub {
  font-size: 0.72em;
  line-height: 0;
  vertical-align: -0.22em;
  margin-left: 1px;
}
.math-eq-bar {
  display: inline-flex;
  align-items: center;
  padding: 6px 14px;
  border-radius: 8px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  color: var(--text-secondary);
  font-size: 14px;
  letter-spacing: 0.02em;
  margin-bottom: 14px;
}
.altman-factors {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.af-item {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
}
.af-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 13px;
  color: var(--text);
}
.af-weight {
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.af-val {
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
  color: var(--text);
  margin-top: 4px;
}
.af-desc {
  font-size: 11.5px;
  color: var(--muted);
  margin-top: 2px;
}
.altman-note {
  margin-top: 10px;
  font-size: 12px;
  color: var(--muted);
}
.altman-score-box {
  min-width: 148px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
  padding: 16px 22px;
  border-radius: 12px;
  color: #fff;
}
.as-label {
  font-size: 12px;
  opacity: 0.86;
}
.as-val {
  font-size: 30px;
  font-weight: 700;
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
  margin: 4px 0;
}
.as-sub {
  font-size: 11.5px;
  opacity: 0.88;
}
.altman-safe { background: #265949; }
.altman-warning { background: #8c6230; }
.altman-danger { background: #8c3b3b; }
.extract-quality-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 18px;
}
.ind-calc-proof {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 3px;
  font-size: 11.5px;
  color: var(--text-secondary);
}
.ind-calc-text {
  font-variant-numeric: tabular-nums;
}
.cite-mini-btn {
  padding: 1px 6px;
  border-radius: 5px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
}
.cite-mini-btn:hover {
  background: #dbeafe;
}
.val-rel-pills {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.val-sources-foot {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--border);
  font-size: 12px;
  color: var(--muted);
  line-height: 1.55;
}
.sus-yoy {
  font-size: 11px;
  margin-top: 1px;
}
@media (max-width: 768px) {
  .altman-factors {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.detail-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.m-sub-prev,
.m-ind-formula {
  display: none;
}
@media (max-width: 768px) {
  .detail-actions {
    width: 100%;
    margin-top: 6px;
  }
  .sticky-tabs {
    position: sticky;
    top: 55px;
    z-index: 15;
    background: rgba(245, 247, 251, 0.94);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    padding: 8px 0 6px;
    margin: -4px -2px 12px;
  }
  .m-sub-prev {
    display: block;
    font-size: 11px;
    color: var(--muted);
  }
  .m-ind-formula {
    display: block;
    font-size: 11px;
    color: var(--muted);
    margin-top: 2px;
    line-height: 1.35;
  }
  .val-rating,
  .altman-score-box {
    width: 100%;
  }
  .chat-box {
    max-height: 55vh;
    padding: 10px;
  }
  .chat-bubble {
    max-width: 94%;
    font-size: 13.5px;
  }
}
</style>
