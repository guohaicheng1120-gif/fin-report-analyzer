<template>
  <div>
    <div v-if="error" class="alert alert-error">{{ error }}</div>

    <Transition name="page-soft" mode="out-in">
    <!-- 普通仪表盘模式 -->
    <div v-if="!screenMode" key="dash-normal">
      <div class="card">
        <div class="card-title" style="flex-wrap:wrap;margin-bottom:0">
          <div>
            <span style="font-size:18px">
              {{ isRetail ? '小白选股决策中心' : isInvestor ? '机构投资寻标工作台' : isRisk ? '信贷风控排雷审查台' : '总览仪表盘与任务监控' }}
            </span>
            <span class="muted" style="margin-left:10px;font-weight:400">
              {{ isRetail ? '四象限直观选出「既会赚钱又安全」的标的，直接给出红绿灯决策参考' : isInvestor ? '按投资策略聚焦盈利护城河与成长动能，一键圈选标的发起横向尽调' : isRisk ? '聚焦杠杆与现金流安全垫，一眼排查高负债低回款违约隐患' : '汇总当前账号已解析上市公司的核心指标排行与异步任务日志' }}
            </span>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn btn-sm" @click="load">刷新数据</button>
            <button v-if="isPro" class="btn btn-primary btn-sm" v-magnet="{ strength: 0.16, max: 4 }" @click="enterFullscreen">进入全屏大屏</button>
            <router-link v-else to="/compare" class="btn btn-primary btn-sm">进入多公司对比 PK →</router-link>
          </div>
        </div>
      </div>

      <div v-if="loading && !dash" class="card muted">加载中…</div>

      <template v-else-if="dash">
        <!-- 4 项总览指标（专业模式保留原样全量工程+财务概览；非专业模式展示角色专属精简决策统计） -->
        <div v-if="isPro" class="grid-4" style="margin-bottom:20px">
          <div class="kpi-card kpi-accent-blue" v-tilt="{ max: 3.8, lift: 2 }">
            <div class="kpi-label">覆盖上市公司 / 已完成财报</div>
            <div class="kpi-value">{{ dash.summary.company_count }} <span class="muted" style="font-size:14px">家 / {{ dash.summary.report_count }} 份</span></div>
            <div class="kpi-sub">
              PDF 解析 {{ dash.summary.avg_parse_seconds != null ? `${dash.summary.avg_parse_seconds}s` : '—' }} · 总计 {{ dash.summary.avg_total_seconds != null ? `${dash.summary.avg_total_seconds}s` : '—' }}
            </div>
          </div>
          <div class="kpi-card kpi-accent-teal" v-tilt="{ max: 3.8, lift: 2 }">
            <div class="kpi-label">样本平均 ROE</div>
            <div class="kpi-value">{{ fmtNum(dash.summary.avg_roe, '%') }}</div>
            <div class="kpi-sub">各公司最新报告期算术均值</div>
          </div>
          <div class="kpi-card kpi-accent-indigo" v-tilt="{ max: 3.8, lift: 2 }">
            <div class="kpi-label">平均销售净利率 / 毛利率</div>
            <div class="kpi-value">{{ fmtNum(dash.summary.avg_net_margin, '%') }}</div>
            <div class="kpi-sub">平均毛利率 {{ fmtNum(dash.summary.avg_gross_margin, '%') }}</div>
          </div>
          <div class="kpi-card kpi-accent-amber" v-tilt="{ max: 3.8, lift: 2 }">
            <div class="kpi-label">平均资产负债率 / 风险信号</div>
            <div class="kpi-value">{{ fmtNum(dash.summary.avg_debt_ratio, '%') }}</div>
            <div class="kpi-sub">高风险 {{ dash.summary.high_risks }} 条 · 共 {{ dash.summary.total_risks }} 条</div>
          </div>
        </div>

        <div v-if="!dash.companies.length" class="card muted" style="text-align:center;padding:32px 0">
          暂无已解析完成的公司数据，请先在「财报管理」页面从巨潮资讯网抓取或上传财报。
        </div>

        <template v-else>
          <!-- 非专业模式专属：四象限决策矩阵气泡图（一眼看出“谁在黄金区 / 谁在高危区”） -->
          <div v-if="!isPro && quadrantOption" class="card quadrant-card">
            <div class="card-title" style="flex-wrap:wrap">
              <div>
                <span>{{ quadrantMeta.title }}</span>
                <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">{{ quadrantMeta.subtitle }}</span>
              </div>
              <span class="badge" :class="quadrantMeta.badgeClass">{{ quadrantMeta.zoneHint }}</span>
            </div>
            <EChartBox :option="quadrantOption" height="330px" />
          </div>

          <!-- 非专业模式：角色专属智能筛选 / 寻标 / 风控排雷面板（专业模式保持原样纯净） -->
          <Transition name="soft-fade" mode="out-in">
            <!-- 1. 小白选股决策模式：多因子筛选 + 明确决策动作 + 大白话亮点/避坑 -->
            <div v-if="isRetail" key="mode-retail" class="card persona-panel">
              <div class="card-title" style="flex-wrap:wrap">
                <div>
                  <span>小白选股红绿灯决策榜</span>
                  <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">不仅给数据，更直接给出参考动作、10 万元体感与避坑提示</span>
                </div>
                <span class="badge badge-low">共筛选出 {{ retailRanked.length }} / {{ dash.companies.length }} 家</span>
              </div>
              <div class="persona-filter-row">
                <button
                  v-for="f in retailFilters"
                  :key="f.key"
                  type="button"
                  class="dash-chip"
                  :class="{ active: retailFilter === f.key }"
                  @click="retailFilter = f.key"
                >
                  {{ f.label }}
                </button>
              </div>
              <div v-if="!retailRanked.length" class="muted" style="padding:18px 0;text-align:center">
                当前筛选条件下暂无符合标的，可点击「全部标的」放宽条件。
              </div>
              <div v-else class="persona-card-grid">
                <div v-for="c in retailRanked" :key="c.report_id" v-tilt="{ max: 3.2, lift: 2 }" class="persona-item-card" :class="`p-tier-${c._dec.tier}`">
                  <div class="persona-item-head">
                    <div>
                      <strong class="persona-name">{{ c.company_name }}</strong>
                      <code class="persona-code">{{ c.stock_code }}</code>
                    </div>
                    <span class="badge" :class="c._dec.badgeClass">{{ c._dec.lightLabel }}</span>
                  </div>
                  <div class="persona-action-title">{{ c._dec.actionTitle }}</div>
                  <p class="persona-verdict">{{ c._dec.actionHint }}</p>
                  <div class="persona-procon-mini">
                    <div class="pp-pro">✓ {{ c._dec.pros[0] }}</div>
                    <div class="pp-con">! {{ c._dec.cons[0] }}</div>
                  </div>
                  <div class="persona-metrics-mini">
                    <span>综合分 <strong>{{ c._dec.overall }}</strong></span>
                    <span>ROE <strong>{{ fmtNum(c.roe, '%') }}</strong></span>
                    <span>净现比 <strong>{{ fmtNum(c.cash_to_profit, ' 倍') }}</strong></span>
                    <span>负债率 <strong>{{ fmtNum(c.debt_ratio, '%') }}</strong></span>
                  </div>
                  <div class="persona-item-foot">
                    <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">看 10 万账本诊断 →</router-link>
                    <router-link :to="{ path: '/compare', query: { ids: String(c.report_id) } }" class="btn btn-sm">同行 PK</router-link>
                  </div>
                </div>
              </div>
              <div class="persona-disclaimer">
                合规提示：以上选股参考与分级均基于上市公司公开年报量化指标规则推理生成，仅作学习与决策参考，不构成任何直接买卖建议。
              </div>
            </div>

            <!-- 2. 机构尽调模式：战略寻标矩阵 + 一键横向尽调对比 -->
            <div v-else-if="isInvestor" key="mode-investor" class="card persona-panel">
              <div class="card-title" style="flex-wrap:wrap">
                <div>
                  <span>战略投资与并购寻标优选</span>
                  <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">按投资风格对标的池加权排序，勾选 2~5 家即可一键发起横向尽调</span>
                </div>
                <div style="display:flex;gap:8px;align-items:center">
                  <button
                    v-if="selectedCompanyCodes.length >= 2 && selectedCompanyCodes.length <= 5"
                    class="btn btn-primary btn-sm"
                    @click="goCompareSelected"
                  >
                    发起 {{ selectedCompanyCodes.length }} 家标的横向尽调 →
                  </button>
                  <span v-else class="muted" style="font-size:12px">已选 {{ selectedCompanyCodes.length }} 家（勾选 2~5 家可对比）</span>
                </div>
              </div>
              <div class="persona-filter-row">
                <button
                  v-for="m in investorMandates"
                  :key="m.key"
                  type="button"
                  class="dash-chip"
                  :class="{ active: investorMandate === m.key }"
                  @click="investorMandate = m.key"
                >
                  {{ m.label }}
                </button>
              </div>
              <div class="persona-card-grid">
                <div
                  v-for="(c, idx) in investorRanked"
                  :key="c.report_id"
                  v-tilt="{ max: 3.2, lift: 2 }"
                  class="persona-item-card"
                  :class="{ 'persona-picked': selectedCompanyCodes.includes(c.report_id) }"
                >
                  <div class="persona-item-head">
                    <div>
                      <span class="rank-index">#{{ idx + 1 }}</span>
                      <strong class="persona-name">{{ c.company_name }}</strong>
                      <code class="persona-code">{{ c.stock_code }}</code>
                    </div>
                    <span class="badge badge-low">匹配度 {{ c._fitScore }}</span>
                  </div>
                  <p class="persona-verdict">{{ c._fitReason }}</p>
                  <div class="persona-metrics-mini">
                    <span>营收 <strong>{{ fmtNum(c.revenue_yi, ` ${currencyYiUnit(c.currency)}`) }}</strong></span>
                    <span>ROE <strong>{{ fmtNum(c.roe, '%') }}</strong></span>
                    <span>盈利分 <strong>{{ c.scores?.profitability ?? '—' }}</strong></span>
                    <span>成长分 <strong>{{ c.scores?.growth ?? '—' }}</strong></span>
                  </div>
                  <div class="persona-item-foot">
                    <button
                      type="button"
                      class="btn btn-sm"
                      :class="{ 'btn-primary': selectedCompanyCodes.includes(c.report_id) }"
                      :disabled="!selectedCompanyCodes.includes(c.report_id) && selectedCompanyCodes.length >= 5"
                      @click="toggleCompanyPick(c.report_id)"
                    >
                      {{ selectedCompanyCodes.includes(c.report_id) ? '✓ 已入对比池' : '+ 加入对比池' }}
                    </button>
                    <router-link :to="`/reports/${c.report_id}`" class="btn btn-sm">尽调档案 →</router-link>
                  </div>
                </div>
              </div>
            </div>

            <!-- 3. 风控信贷模式：风险优先排序 + 授信安全垫审查 -->
            <div v-else-if="isRisk" key="mode-risk" class="card persona-panel">
              <div class="card-title" style="flex-wrap:wrap">
                <div>
                  <span>信贷与信用风控排雷看板</span>
                  <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">按风险暴露从高到低排序，优先核查高杠杆与异常信号主体</span>
                </div>
                <span class="badge badge-medium">高风险信号合计 {{ dash.summary.high_risks }} 条</span>
              </div>
              <div class="persona-card-grid">
                <div v-for="c in riskRanked" :key="c.report_id" v-tilt="{ max: 3.2, lift: 2 }" class="persona-item-card">
                  <div class="persona-item-head">
                    <div>
                      <strong class="persona-name">{{ c.company_name }}</strong>
                      <code class="persona-code">{{ c.stock_code }}</code>
                    </div>
                    <span class="badge" :class="c._creditClass">{{ c._creditLabel }}</span>
                  </div>
                  <p class="persona-verdict">{{ c._creditNote }}</p>
                  <div class="persona-metrics-mini">
                    <span>负债率 <strong>{{ fmtNum(c.debt_ratio, '%') }}</strong></span>
                    <span>偿债分 <strong>{{ c.scores?.solvency ?? '—' }}</strong></span>
                    <span>现金流分 <strong>{{ c.scores?.cashflow ?? '—' }}</strong></span>
                    <span>风险信号 <strong>{{ c.risk_count }} 条</strong></span>
                  </div>
                  <div class="persona-item-foot">
                    <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">进入风控核查 →</router-link>
                  </div>
                </div>
              </div>
            </div>
          </Transition>

          <!-- 排行榜图表（非专业模式下已展示更直观的四象限决策矩阵与角色卡片；专业模式完整保留排行榜与全量摘要表） -->
          <div v-if="isPro" class="grid-2">
            <div class="card">
              <div class="card-title">净资产收益率 (ROE) 排行榜</div>
              <EChartBox :option="roeBarOption" height="300px" />
            </div>
            <div class="card">
              <div class="card-title">营业收入与净利润规模排行（{{ revHasMixedCurrency ? '各自原币种·亿' : revSingleYiUnit }}）</div>
              <EChartBox :option="revBarOption" height="300px" />
            </div>
          </div>

          <div v-if="isPro" class="card">
            <div class="card-title" style="flex-wrap:wrap">
              <span>各公司最新一期核心财务摘要（{{ filteredCompanies.length }} / {{ dash.companies.length }} 家）</span>
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                <button
                  v-if="selectedCompanyCodes.length >= 2 && selectedCompanyCodes.length <= 5"
                  class="btn btn-primary btn-sm"
                  @click="goCompareSelected"
                >
                  横向对比已选 ({{ selectedCompanyCodes.length }})
                </button>
                <span v-else-if="selectedCompanyCodes.length > 5" class="muted" style="font-size:12px">
                  已选 {{ selectedCompanyCodes.length }} 家（横向对比最多选 5 家）
                </span>
                <button v-if="selectedCompanyCodes.length" class="btn btn-sm" @click="selectedCompanyCodes = []">
                  显示全部
                </button>
              </div>
            </div>

            <!-- 公司多选筛选胶囊栏 -->
            <div v-if="dash.companies.length > 1" class="dash-company-bar mobile-scroll-row">
              <button
                type="button"
                class="dash-chip"
                :class="{ active: selectedCompanyCodes.length === 0 }"
                @click="selectedCompanyCodes = []"
              >
                全部公司 ({{ dash.companies.length }})
              </button>
              <button
                v-for="c in dash.companies"
                :key="c.report_id"
                type="button"
                class="dash-chip"
                :class="{ active: selectedCompanyCodes.includes(c.report_id) }"
                @click="toggleCompanyPick(c.report_id)"
              >
                <span v-if="selectedCompanyCodes.includes(c.report_id)">✓ </span>{{ c.company_name }}
                <span class="muted" style="font-size:11px">{{ c.stock_code }}</span>
              </button>
            </div>

            <div class="table-wrap desktop-table">
              <table>
                <thead>
                  <tr>
                    <th>公司</th>
                    <th>代码</th>
                    <th>最新年度</th>
                    <th class="num">营业收入</th>
                    <th class="num">净利润</th>
                    <th class="num">ROE</th>
                    <th class="num">净利率</th>
                    <th class="num">资产负债率</th>
                    <th class="num">风险数</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="c in filteredCompanies" :key="c.report_id">
                    <td>
                      <strong>{{ c.company_name }}</strong>
                      <span v-if="c.currency && c.currency !== 'CNY'" class="badge badge-low" style="margin-left:6px">{{ c.currency }}</span>
                      <span v-if="c.is_financial_company" class="badge badge-medium" style="margin-left:6px">金融业</span>
                    </td>
                    <td><code>{{ c.stock_code }}</code></td>
                    <td>{{ c.year || '—' }}</td>
                    <td class="num">{{ fmtNum(c.revenue_yi, ` ${currencyYiUnit(c.currency)}`) }}</td>
                    <td class="num">{{ fmtNum(c.net_profit_yi, ` ${currencyYiUnit(c.currency)}`) }}</td>
                    <td class="num">{{ fmtNum(c.roe, '%') }}</td>
                    <td class="num">{{ fmtNum(c.net_margin, '%') }}</td>
                    <td class="num">{{ fmtNum(c.debt_ratio, '%') }}</td>
                    <td class="num">{{ c.risk_count }}</td>
                    <td>
                      <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">详情</router-link>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="mobile-cards">
              <div v-for="c in filteredCompanies" :key="c.report_id" class="m-dash-card">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                  <div>
                    <strong>{{ c.company_name }}</strong>
                    <code class="muted" style="margin-left:6px;font-size:12px">{{ c.stock_code }}</code>
                    <span class="badge badge-low" style="margin-left:6px">{{ c.year || '—' }}</span>
                  </div>
                  <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">详情</router-link>
                </div>
                <div class="m-dash-metrics">
                  <div><span class="muted">营收</span><strong>{{ fmtNum(c.revenue_yi, currencyYiUnit(c.currency)) }}</strong></div>
                  <div><span class="muted">净利</span><strong>{{ fmtNum(c.net_profit_yi, currencyYiUnit(c.currency)) }}</strong></div>
                  <div><span class="muted">ROE</span><strong>{{ fmtNum(c.roe, '%') }}</strong></div>
                  <div><span class="muted">负债率</span><strong>{{ fmtNum(c.debt_ratio, '%') }}</strong></div>
                </div>
              </div>
            </div>
          </div>
        </template>

        <!-- 云原生组件实时健康与可观测性（仅专业模式显示，避免干扰小白/尽调/风控决策视图） -->
        <div class="card" v-if="isPro && health">
          <div class="card-title" style="flex-wrap:wrap">
            <span>云原生运行状态与可观测性监控</span>
            <span class="badge" :class="health.status === 'healthy' ? 'badge-done' : 'badge-high'">
              {{ health.status === 'healthy' ? '全部组件运行正常' : '部分组件降级' }} · 已运行 {{ formatUptime(health.uptime_seconds) }}
            </span>
          </div>
          <div class="grid-4">
            <div class="kpi-card">
              <div class="kpi-label">数据库引擎（{{ health.database.engine }}）</div>
              <div class="kpi-value" style="font-size:18px">
                {{ health.database.ok ? `${health.database.latency_ms} ms` : '异常' }}
              </div>
              <div class="kpi-sub">探活延迟 · 状态 {{ health.database.ok ? '正常' : '离线' }}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">异步队列（{{ health.queue.enabled ? 'Celery + Redis' : '本地线程' }}）</div>
              <div class="kpi-value" style="font-size:18px">
                {{ health.queue.enabled ? (health.queue.ok ? `${health.queue.latency_ms} ms` : '异常') : '本地模式' }}
              </div>
              <div class="kpi-sub">
                {{ health.queue.enabled ? `待处理队列积压：${health.queue.queue_length ?? 0} 条` : '容器化部署自动启用 Redis' }}
              </div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">AI 与检索引擎</div>
              <div class="kpi-value" style="font-size:16px">{{ health.ai.llm_model }}</div>
              <div class="kpi-sub">{{ health.ai.rag_mode }}</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">近 24h 任务成功率 / 存储</div>
              <div class="kpi-value" style="font-size:18px">{{ health.tasks_24h.success_rate }}%</div>
              <div class="kpi-sub">
                {{ health.storage.backend.toUpperCase() }} · {{ health.storage.user_files_count }} 份 / {{ health.storage.user_storage_mb }} MB
              </div>
            </div>
          </div>
        </div>

        <!-- 任务与解析日志（仅专业模式显示） -->
        <div v-if="isPro" class="card">
          <div class="card-title">
            <span>财报抓取与解析任务日志（最近 {{ logs.length }} 条）</span>
            <button class="btn btn-sm" @click="load">刷新日志</button>
          </div>
          <div v-if="!logs.length" class="muted" style="text-align:center;padding:24px 0">
            暂无任务执行日志（后续上传、巨潮抓取、解析、批量删除等操作会自动记录于此）。
          </div>
          <template v-else>
            <div class="table-wrap desktop-table">
              <table>
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>任务类型</th>
                    <th>对象</th>
                    <th>状态</th>
                    <th class="num">耗时</th>
                    <th>详情说明</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="l in logs" :key="l.id">
                    <td class="muted" style="white-space:nowrap">{{ fmtTime(l.created_at) }}</td>
                    <td style="white-space:nowrap"><span class="badge badge-low">{{ actionMap[l.action] || l.action }}</span></td>
                    <td style="white-space:nowrap">
                      <router-link v-if="l.report_id && l.action !== 'delete'" :to="`/reports/${l.report_id}`">{{ l.target }}</router-link>
                      <span v-else>{{ l.target }}</span>
                    </td>
                    <td style="white-space:nowrap">
                      <span class="badge" :class="l.status === 'success' ? 'badge-done' : l.status === 'failed' ? 'badge-failed' : 'badge-pending'">
                        {{ logStatusMap[l.status] || l.status }}
                      </span>
                    </td>
                    <td class="num">{{ l.duration_seconds != null ? `${l.duration_seconds}s` : '—' }}</td>
                    <td class="muted">{{ l.detail || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="mobile-cards">
              <div v-for="l in logs.slice(0, 20)" :key="l.id" class="m-dash-card">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                  <span class="badge badge-low">{{ actionMap[l.action] || l.action }}</span>
                  <span class="badge" :class="l.status === 'success' ? 'badge-done' : l.status === 'failed' ? 'badge-failed' : 'badge-pending'">
                    {{ logStatusMap[l.status] || l.status }}
                  </span>
                </div>
                <div style="font-size:13.5px;font-weight:600">
                  <router-link v-if="l.report_id && l.action !== 'delete'" :to="`/reports/${l.report_id}`">{{ l.target }}</router-link>
                  <span v-else>{{ l.target }}</span>
                </div>
                <div class="muted" style="font-size:12px">{{ l.detail || '—' }}</div>
                <div style="display:flex;justify-content:space-between;font-size:11.5px" class="muted">
                  <span>{{ fmtTime(l.created_at) }}</span>
                  <span v-if="l.duration_seconds != null">耗时 {{ l.duration_seconds }}s</span>
                </div>
              </div>
            </div>
          </template>
        </div>
      </template>
    </div>

    <!-- 全屏深色科技感数据大屏模式 -->
    <div v-else key="dash-screen" class="screen-root">
      <div class="screen-header">
        <div class="screen-title">ChengSight · 海城智能财报实时数据大屏</div>
        <div class="screen-controls">
          <span class="screen-clock">{{ clockText }}</span>
          <button class="screen-btn" @click="autoPlay = !autoPlay">{{ autoPlay ? '⏸ 暂停轮播' : '▶ 自动轮播' }}</button>
          <button class="screen-btn" @click="exitFullscreen">✕ 退出全屏</button>
        </div>
      </div>

      <div class="screen-kpis" v-if="dash">
        <div class="screen-kpi">
          <div class="sk-label">分析公司数</div>
          <div class="sk-val">{{ dash.summary.company_count }} <small>家</small></div>
        </div>
        <div class="screen-kpi">
          <div class="sk-label">已解析财报</div>
          <div class="sk-val">{{ dash.summary.report_count }} <small>份</small></div>
        </div>
        <div class="screen-kpi">
          <div class="sk-label">平均 ROE</div>
          <div class="sk-val">{{ fmtNum(dash.summary.avg_roe, '%') }}</div>
        </div>
        <div class="screen-kpi">
          <div class="sk-label">平均销售净利率</div>
          <div class="sk-val">{{ fmtNum(dash.summary.avg_net_margin, '%') }}</div>
        </div>
        <div class="screen-kpi">
          <div class="sk-label">平均总耗时 / 解析</div>
          <div class="sk-val">
            {{ dash.summary.avg_total_seconds != null ? `${dash.summary.avg_total_seconds}s` : '—' }}
            <small v-if="dash.summary.avg_parse_seconds != null">/ {{ dash.summary.avg_parse_seconds }}s</small>
          </div>
        </div>
      </div>

      <div class="screen-grid" v-if="dash && dash.companies.length">
        <!-- 左列：ROE 与营收排行 -->
        <div class="screen-panel">
          <div class="sp-title">净资产收益率 (ROE) TOP 排行</div>
          <EChartBox :option="darkRoeOption" height="260px" />
          <div class="sp-title" style="margin-top:14px">营业收入与净利润排行（{{ revHasMixedCurrency ? '各自原币种·亿' : revSingleYiUnit }}）</div>
          <EChartBox :option="darkRevOption" height="260px" />
        </div>

        <!-- 中列：轮播焦点公司五维雷达 + 杜邦拆解 -->
        <div class="screen-panel">
          <div class="sp-title" style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <span>焦点公司轮播：{{ activeCompany.company_name }}（{{ activeCompany.stock_code }} · {{ activeCompany.year }}）</span>
            <div style="display:flex;gap:6px">
              <button class="screen-btn" @click="stepCompany(-1)">‹</button>
              <button class="screen-btn" @click="stepCompany(1)">›</button>
            </div>
          </div>

          <EChartBox :option="darkRadarOption" height="280px" />

          <div v-if="activeCompany.dupont?.current" class="dark-dupont">
            <div class="sp-title" style="margin-bottom:10px">杜邦分析拆解（ROE = 净利率 × 总资产周转率 × 权益乘数）</div>
            <div class="dd-row">
              <div class="dd-box dd-hl">
                <div class="sk-label">ROE</div>
                <div class="dd-val">{{ fmtNum(activeCompany.dupont.current.roe, '%') }}</div>
              </div>
              <div class="dd-op">=</div>
              <div class="dd-box">
                <div class="sk-label">销售净利率</div>
                <div class="dd-val">{{ fmtNum(activeCompany.dupont.current.net_margin, '%') }}</div>
              </div>
              <div class="dd-op">×</div>
              <div class="dd-box">
                <div class="sk-label">资产周转率</div>
                <div class="dd-val">{{ fmtNum(activeCompany.dupont.current.asset_turnover, ' 次') }}</div>
              </div>
              <div class="dd-op">×</div>
              <div class="dd-box">
                <div class="sk-label">权益乘数</div>
                <div class="dd-val">{{ fmtNum(activeCompany.dupont.current.equity_multiplier, ' 倍') }}</div>
              </div>
            </div>
            <div class="dd-summary">{{ activeCompany.dupont.driver_summary }}</div>
          </div>
        </div>

        <!-- 右列：最近任务流水 -->
        <div class="screen-panel">
          <div class="sp-title">实时解析与采集日志</div>
          <div class="screen-logs">
            <div v-for="l in logs.slice(0, 12)" :key="l.id" class="sl-item">
              <div style="display:flex;justify-content:space-between;gap:8px">
                <strong>{{ actionMap[l.action] || l.action }} · {{ l.target }}</strong>
                <span :style="{ color: l.status === 'success' ? '#34d399' : l.status === 'failed' ? '#f87171' : '#60a5fa' }">
                  {{ logStatusMap[l.status] || l.status }}
                </span>
              </div>
              <div class="sl-sub">{{ fmtTime(l.created_at) }} <span v-if="l.duration_seconds != null">· {{ l.duration_seconds }}s</span></div>
            </div>
            <div v-if="!logs.length" class="sl-sub">暂无任务记录</div>
          </div>
        </div>
      </div>
    </div>
    </Transition>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getDashboard, getSystemHealthDetail, getTaskLogs } from '../api/client'
import EChartBox from '../components/EChartBox.vue'
import { currencyYiUnit, fmtNum, fmtTime } from '../utils/format'
import { escapeHtml } from '../utils/sanitize'
import { useViewMode } from '../composables/useViewMode'
import { evaluateRetailDecision, evaluateRiskDecision } from '../utils/decisionEngine'

const router = useRouter()
const { isPro, isRetail, isInvestor, isRisk } = useViewMode()
const dash = ref(null)
const logs = ref([])
const health = ref(null)
const selectedCompanyCodes = ref([])

// 多角色筛选器状态
const retailFilter = ref('all')
const retailFilters = [
  { key: 'all', label: '全部标的' },
  { key: 'high_roe', label: '高盈利白马 (ROE ≥ 15%)' },
  { key: 'high_margin', label: '高净利现金牛 (净利率 ≥ 15%)' },
  { key: 'low_debt', label: '低负债稳健 (负债率 ≤ 45%)' },
  { key: 'zero_risk', label: '零风险排雷 (风险 = 0)' },
]

const investorMandate = ref('balanced')
const investorMandates = [
  { key: 'balanced', label: '综合优选' },
  { key: 'moat', label: '高盈利护城河' },
  { key: 'growth', label: '成长扩张型' },
  { key: 'safe_value', label: '稳健现金流' },
]

const retailRanked = computed(() => {
  const list = dash.value?.companies || []
  const filtered = list.filter((c) => {
    if (retailFilter.value === 'high_roe') return (c.roe ?? -999) >= 15
    if (retailFilter.value === 'high_margin') return (c.net_margin ?? -999) >= 15
    if (retailFilter.value === 'low_debt') return c.debt_ratio != null && c.debt_ratio <= 45
    if (retailFilter.value === 'zero_risk') return (c.risk_count ?? 0) === 0
    return true
  })
  const tierOrder = { green: 0, yellow: 1, red: 2 }
  return filtered
    .map((c) => ({ ...c, _dec: evaluateRetailDecision(c) }))
    .sort((a, b) => tierOrder[a._dec.tier] - tierOrder[b._dec.tier] || b._dec.overall - a._dec.overall)
})

const quadrantMeta = computed(() => {
  if (isRetail.value) {
    return {
      title: '小白选股四象限矩阵：赚钱能力 × 财务安全度',
      subtitle: '气泡越大代表综合分越高，越靠近右上角代表「既会赚钱又稳健安全」',
      zoneHint: '右上角 = 🟢 黄金优选区',
      badgeClass: 'badge-done',
    }
  }
  if (isInvestor.value) {
    return {
      title: '机构寻标四象限矩阵：盈利护城河 (ROE) × 成长动能 (营收增速)',
      subtitle: '一眼识别高盈利高成长标的，点击下方卡片可直接勾选发起横向尽调',
      zoneHint: '右上角 = 🟢 成长护城河龙头',
      badgeClass: 'badge-low',
    }
  }
  return {
    title: '信贷风控排雷矩阵：资产负债率 × 现金造血力 (净现比)',
    subtitle: '左上角为低杠杆强回款安全区，右下角为高杠杆低回款高危警戒区',
    zoneHint: '右下角 = 🔴 高危排雷警戒区',
    badgeClass: 'badge-high',
  }
})

const quadrantOption = computed(() => {
  const list = dash.value?.companies || []
  if (!list.length) return null

  if (isRetail.value) {
    const pts = list
      .filter((c) => c.roe != null)
      .map((c) => {
        const dec = evaluateRetailDecision(c)
        const safety = c.is_financial_company
          ? Math.max(40, Math.min(95, (c.scores?.solvency ?? 70) - (c.high_risk_count || 0) * 15))
          : Math.max(5, Math.min(98, Math.round(100 - (c.debt_ratio ?? 50) * 0.85 - (c.risk_count || 0) * 6)))
        const color = dec.tier === 'green' ? '#059669' : dec.tier === 'red' ? '#dc2626' : '#d97706'
        return {
          name: c.company_name,
          value: [Number(c.roe.toFixed(2)), safety, dec.overall],
          itemStyle: { color, opacity: 0.86, borderColor: '#ffffff', borderWidth: 2 },
          _meta: { code: c.stock_code, action: dec.actionTitle, dr: c.debt_ratio, ctp: c.cash_to_profit },
        }
      })
    if (!pts.length) return null
    return {
      tooltip: {
        trigger: 'item',
        formatter: (p) => {
          const m = p.data._meta || {}
          return `<div style="font-weight:600;margin-bottom:4px">${escapeHtml(p.name)} <span style="color:#94a3b8;font-weight:400">${escapeHtml(m.code)}</span></div>
            <div style="color:#0f172a;font-weight:600;margin-bottom:4px">${escapeHtml(m.action)}</div>
            <div>ROE（赚钱力）：<strong>${p.value[0]}%</strong> · 安全度：<strong>${p.value[1]} 分</strong></div>
            <div>负债率：${m.dr != null ? `${m.dr}%` : '—'} · 净现比：${m.ctp != null ? `${m.ctp} 倍` : '—'}</div>`
        },
      },
      grid: { left: 18, right: 26, top: 28, bottom: 24, containLabel: true },
      xAxis: {
        type: 'value',
        name: '赚钱能力 ROE (%)',
        nameLocation: 'middle',
        nameGap: 26,
        splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
      },
      yAxis: {
        type: 'value',
        name: '财务安全度',
        min: 0,
        max: 100,
        splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
      },
      series: [
        {
          type: 'scatter',
          symbolSize: (val) => Math.max(20, Math.min(44, (val[2] || 60) * 0.44)),
          label: { show: true, position: 'top', formatter: (p) => shortName(p.name, '', 6), color: '#334155', fontSize: 11.5, fontWeight: 500 },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: '#cbd5e1', type: 'dashed' },
            label: { color: '#94a3b8', fontSize: 11 },
            data: [{ xAxis: 15, name: '高盈利线 15%' }, { yAxis: 55, name: '安全中线' }],
          },
          data: pts,
        },
      ],
    }
  }

  if (isInvestor.value) {
    const pts = list
      .filter((c) => c.roe != null)
      .map((c) => {
        const revG = c.revenue_growth ?? 0
        const fit = Math.round(((c.scores?.profitability ?? 60) + (c.scores?.growth ?? 60) + (c.scores?.cashflow ?? 60)) / 3)
        const color = c.roe >= 15 && (c.revenue_growth ?? -999) >= 5 ? '#1d4ed8' : c.roe >= 12 ? '#5b7699' : '#94a3b8'
        return {
          name: c.company_name,
          value: [Number(c.roe.toFixed(2)), Number(revG.toFixed(2)), fit],
          itemStyle: { color, opacity: 0.85, borderColor: '#ffffff', borderWidth: 2 },
          _meta: { code: c.stock_code, nm: c.net_margin, gm: c.gross_margin, revG: c.revenue_growth },
        }
      })
    if (!pts.length) return null
    return {
      tooltip: {
        trigger: 'item',
        formatter: (p) => {
          const m = p.data._meta || {}
          const revLabel = m.revG != null ? `${Number(m.revG).toFixed(2)}%` : '—'
          return `<div style="font-weight:600;margin-bottom:4px">${escapeHtml(p.name)} <span style="color:#94a3b8;font-weight:400">${escapeHtml(m.code)}</span></div>
            <div>ROE：<strong>${p.value[0]}%</strong> · 营收增速：<strong>${revLabel}</strong></div>
            <div>毛利率：${m.gm != null ? `${m.gm}%` : '—'} · 净利率：${m.nm != null ? `${m.nm}%` : '—'}</div>`
        },
      },
      grid: { left: 18, right: 26, top: 28, bottom: 24, containLabel: true },
      xAxis: { type: 'value', name: '盈利护城河 ROE (%)', nameLocation: 'middle', nameGap: 26, splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
      yAxis: { type: 'value', name: '营收增速 (%)', splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
      series: [
        {
          type: 'scatter',
          symbolSize: (val) => Math.max(20, Math.min(44, (val[2] || 60) * 0.44)),
          label: { show: true, position: 'top', formatter: (p) => shortName(p.name, '', 6), color: '#334155', fontSize: 11.5, fontWeight: 500 },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: '#cbd5e1', type: 'dashed' },
            data: [{ xAxis: 15 }, { yAxis: 5 }],
          },
          data: pts,
        },
      ],
    }
  }

  // 风控排雷矩阵：资产负债率(%) × 净现比(倍)（使用统一 decisionEngine 口径并保留真实净现比 tooltip）
  const pts = list
    .filter((c) => c.debt_ratio != null)
    .map((c) => {
      const ctpClamped = c.cash_to_profit != null ? Math.max(-1, Math.min(3, c.cash_to_profit)) : 0
      const rk = evaluateRiskDecision(c)
      const color = rk.riskTier === 'high' ? '#dc2626' : rk.riskTier === 'safe' ? '#059669' : '#d97706'
      return {
        name: c.company_name,
        value: [Number(c.debt_ratio.toFixed(2)), Number(ctpClamped.toFixed(2)), (c.risk_count || 0) + 1],
        itemStyle: { color, opacity: 0.86, borderColor: '#ffffff', borderWidth: 2 },
        _meta: { code: c.stock_code, risks: c.risk_count, high: c.high_risk_count, z: c.altman_z_score, ctp: c.cash_to_profit, verdict: rk.verdict },
      }
    })
  if (!pts.length) return null
  return {
    tooltip: {
      trigger: 'item',
      formatter: (p) => {
        const m = p.data._meta || {}
        const ctpLabel = m.ctp != null ? `${Number(m.ctp).toFixed(2)} 倍` : '—'
        return `<div style="font-weight:600;margin-bottom:4px">${escapeHtml(p.name)} <span style="color:#94a3b8;font-weight:400">${escapeHtml(m.code)}</span></div>
          <div style="color:#0f172a;font-weight:600;margin-bottom:4px">${escapeHtml(m.verdict)}</div>
          <div>资产负债率：<strong>${p.value[0]}%</strong> · 净现比：<strong>${ctpLabel}</strong></div>
          <div>风险信号：${m.risks ?? 0} 条（高危 ${m.high ?? 0} 条）${m.z != null ? ` · Z″ = ${m.z}` : ''}</div>`
      },
    },
    grid: { left: 18, right: 26, top: 28, bottom: 24, containLabel: true },
    xAxis: { type: 'value', name: '资产负债率 (%)', nameLocation: 'middle', nameGap: 26, min: 0, max: 100, splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
    yAxis: { type: 'value', name: '净现比 (倍)', splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } } },
    series: [
      {
        type: 'scatter',
        symbolSize: (val) => Math.max(20, Math.min(44, 18 + (val[2] || 1) * 5)),
        label: { show: true, position: 'top', formatter: (p) => shortName(p.name, '', 6), color: '#334155', fontSize: 11.5, fontWeight: 500 },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: '#cbd5e1', type: 'dashed' },
          data: [{ xAxis: 65, name: '高杠杆警戒' }, { yAxis: 0.8, name: '健康回款线' }],
        },
        data: pts,
      },
    ],
  }
})

const investorRanked = computed(() => {
  const list = dash.value?.companies || []
  return list
    .map((c) => {
      const s = c.scores || {}
      const prof = s.profitability ?? 60
      const grow = s.growth ?? 60
      const cash = s.cashflow ?? 60
      const solv = s.solvency ?? 60
      const oper = s.operation ?? 60
      let fit = 0
      let reason = ''
      if (investorMandate.value === 'moat') {
        fit = Math.round(prof * 0.5 + cash * 0.3 + solv * 0.2)
        reason = `护城河权重聚焦盈利与现金质量：净利率 ${fmtNum(c.net_margin, '%')}、ROE ${fmtNum(c.roe, '%')}。`
      } else if (investorMandate.value === 'growth') {
        fit = Math.round(grow * 0.5 + prof * 0.3 + oper * 0.2)
        reason = `成长策略侧重扩张动能与营运效率：成长评分 ${grow}、营运评分 ${oper}。`
      } else if (investorMandate.value === 'safe_value') {
        fit = Math.round(cash * 0.4 + solv * 0.4 + prof * 0.2)
        reason = `稳健价值侧重造血与安全边际：现金流评分 ${cash}、偿债评分 ${solv}。`
      } else {
        fit = Math.round((prof + grow + cash + solv + oper) / 5)
        reason = `五维均衡匹配：盈利 ${prof} · 成长 ${grow} · 现金流 ${cash} · 偿债 ${solv}。`
      }
      return { ...c, _fitScore: fit, _fitReason: reason }
    })
    .sort((a, b) => b._fitScore - a._fitScore)
})

const riskRanked = computed(() => {
  const list = dash.value?.companies || []
  const tierOrder = { high: 0, medium: 1, safe: 2 }
  return list
    .map((c) => {
      const rk = evaluateRiskDecision(c)
      const note = `${rk.checklist[0].text}；${rk.checklist[2].text}。`
      return {
        ...c,
        _riskTier: rk.riskTier,
        _creditLabel: rk.verdict,
        _creditClass: rk.badgeClass,
        _creditNote: note,
      }
    })
    .sort((a, b) => tierOrder[a._riskTier] - tierOrder[b._riskTier] || (b.high_risk_count || 0) - (a.high_risk_count || 0) || (b.risk_count || 0) - (a.risk_count || 0))
})

const filteredCompanies = computed(() => {
  const list = dash.value?.companies || []
  if (!selectedCompanyCodes.value.length) return list
  const picked = new Set(selectedCompanyCodes.value)
  return list.filter((c) => picked.has(c.report_id))
})

function toggleCompanyPick(reportId) {
  if (selectedCompanyCodes.value.includes(reportId)) {
    selectedCompanyCodes.value = selectedCompanyCodes.value.filter((x) => x !== reportId)
  } else {
    selectedCompanyCodes.value = [...selectedCompanyCodes.value, reportId]
  }
}

function goCompareSelected() {
  router.push({ path: '/compare', query: { ids: selectedCompanyCodes.value.slice(0, 5).join(',') } })
}
const loading = ref(false)
const error = ref('')
const screenMode = ref(false)
const activeIdx = ref(0)
const autoPlay = ref(true)
const clockText = ref('')

let clockTimer = null
let carouselTimer = null

const actionMap = {
  upload: '手动上传',
  cninfo_fetch: '巨潮抓取',
  sec_fetch: 'SEC 英文抓取',
  parse: '财报解析',
  reanalyze: 'AI 报告',
  business_profile: '业务画像',
  delete: '删除财报',
}
const logStatusMap = { queued: '排队中', success: '成功', failed: '失败' }

const activeCompany = computed(() => {
  const list = dash.value?.companies || []
  return list[activeIdx.value % Math.max(1, list.length)] || {}
})

function stepCompany(delta) {
  const n = dash.value?.companies?.length || 1
  activeIdx.value = (activeIdx.value + delta + n) % n
}

function shortName(name, code = '', maxLen = 9) {
  if (!name) return code || ''
  let cleaned = String(name)
    .replace(/,?\s*(Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|PLC|N\.V\.|Co\.?,?\s*Ltd\.?|S\.A\.|A\/S)$/i, '')
    .trim()
  // 对英文公司名再去掉常见行业泛词（如 Marvell Technology -> Marvell），避免半截截断
  if (/^[A-Za-z0-9\s.&'-]+$/.test(cleaned)) {
    const simplified = cleaned
      .replace(/\s+(Technology|Technologies|Holdings?|Group|Semiconductor|Communications|Financial|Systems|Solutions|Services|International|Company|Enterprises|Industries)$/i, '')
      .trim()
    if (simplified.length >= 2) cleaned = simplified
    if (cleaned.length > maxLen) {
      const firstWord = cleaned.split(/\s+/)[0]
      if (firstWord.length >= 2 && firstWord.length <= maxLen) return firstWord
      if (code && /^[A-Z0-9.-]{1,8}$/i.test(code)) return code.toUpperCase()
      return `${cleaned.slice(0, maxLen - 1)}…`
    }
    return cleaned
  }
  return cleaned.length <= maxLen ? cleaned : `${cleaned.slice(0, maxLen - 1)}…`
}

const revCurrencies = computed(() => Array.from(new Set((dash.value?.revenue_ranking || []).map((i) => i.currency || 'CNY'))))
const revHasMixedCurrency = computed(() => revCurrencies.value.length > 1)
const revSingleYiUnit = computed(() => currencyYiUnit(revCurrencies.value[0] || 'CNY'))

const roeBarOption = computed(() => {
  const items = dash.value?.roe_ranking || []
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.035)' } },
      formatter: (params) => {
        const p = params?.[0]
        if (!p) return ''
        const item = items[p.dataIndex]
        const full = escapeHtml(item?.name || p.name || '')
        const codeTag = item?.code ? ` <span style="color:#94a3b8;font-weight:400">${escapeHtml(item.code)}</span>` : ''
        return `<div style="font-weight:600;margin-bottom:4px;color:#0f172a">${full}${codeTag}</div><div style="color:#475569">净资产收益率 (ROE)：<strong style="color:#0f172a">${escapeHtml(p.value ?? '—')}%</strong></div>`
      },
    },
    grid: { left: 10, right: 44, top: 14, bottom: 18, containLabel: true },
    xAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11, formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      triggerEvent: true,
      data: items.map((i) => shortName(i.name, i.code, 10)),
      _fullLabels: items.map((i) => ({ title: i.name, sub: i.code ? `股票代码：${i.code}` : '' })),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#334155', fontSize: 12, fontWeight: 500, margin: 12 },
    },
    series: [
      {
        name: 'ROE',
        type: 'bar',
        barMaxWidth: 20,
        barMinHeight: 6,
        label: {
          show: true,
          position: 'right',
          distance: 8,
          formatter: '{c}%',
          color: '#475569',
          fontSize: 11.5,
          fontWeight: 500,
        },
        data: items.map((i, idx) => ({
          value: i.value,
          itemStyle: {
            color: idx === 0 ? '#1e293b' : idx === 1 ? '#334155' : '#5b7699',
            borderRadius: [0, 6, 6, 0],
          },
        })),
      },
    ],
  }
})

const revBarOption = computed(() => {
  const items = dash.value?.revenue_ranking || []
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(15,23,42,0.035)' } },
      formatter: (params) => {
        if (!params?.length) return ''
        const idx = params[0].dataIndex
        const item = items[idx]
        const full = escapeHtml(item?.name || params[0].axisValue || '')
        const codeTag = item?.code ? ` <span style="color:#94a3b8;font-weight:400">${escapeHtml(item.code)}</span>` : ''
        const unit = escapeHtml(currencyYiUnit(item?.currency || 'CNY'))
        const lines = params.map(
          (p) => `<div style="display:flex;align-items:center;gap:6px;margin-top:3px"><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${escapeHtml(p.color)}"></span><span style="color:#475569">${escapeHtml(p.seriesName)}：</span><strong style="color:#0f172a">${escapeHtml(p.value ?? '—')} ${unit}</strong></div>`
        )
        return `<div style="font-weight:600;margin-bottom:4px;color:#0f172a">${full}${codeTag}</div>${lines.join('')}`
      },
    },
    legend: {
      data: ['营业收入', '净利润'],
      top: 0,
      right: 8,
      icon: 'roundRect',
      itemWidth: 10,
      itemHeight: 10,
      itemGap: 16,
      textStyle: { color: '#64748b', fontSize: 12 },
    },
    grid: { left: 10, right: 12, top: 40, bottom: 12, containLabel: true },
    xAxis: {
      type: 'category',
      triggerEvent: true,
      data: items.map((i) => shortName(i.name, i.code, 9)),
      _fullLabels: items.map((i) => ({ title: i.name, sub: i.code ? `股票代码：${i.code}` : '' })),
      axisLine: { lineStyle: { color: '#e2e8f0' } },
      axisTick: { show: false },
      axisLabel: {
        interval: 0,
        rotate: items.length > 5 ? 24 : 0,
        margin: 12,
        color: '#334155',
        fontSize: 12,
        fontWeight: 500,
      },
    },
    yAxis: {
      type: 'value',
      name: revHasMixedCurrency.value ? '单位：原币种亿' : `单位：${revSingleYiUnit.value}`,
      nameTextStyle: { color: '#94a3b8', fontSize: 11, align: 'left', padding: [0, 0, 4, -24] },
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: '#f1f5f9', type: 'dashed' } },
    },
    series: [
      {
        name: '营业收入',
        type: 'bar',
        barMaxWidth: 24,
        barMinHeight: 5,
        barGap: '18%',
        barCategoryGap: '38%',
        data: items.map((i) => i.revenue_yi),
        itemStyle: { color: '#334155', borderRadius: [5, 5, 0, 0] },
      },
      {
        name: '净利润',
        type: 'bar',
        barMaxWidth: 24,
        barMinHeight: 4,
        data: items.map((i) => i.net_profit_yi),
        itemStyle: { color: '#6b9080', borderRadius: [5, 5, 0, 0] },
      },
    ],
  }
})

// 深色大屏主题图表（柔和低饱和高级暗色）
const darkRoeOption = computed(() => {
  const items = (dash.value?.roe_ranking || []).slice(0, 7)
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15, 23, 42, 0.92)',
      borderColor: 'rgba(148, 163, 184, 0.25)',
      textStyle: { color: '#f1f5f9', fontSize: 12 },
      formatter: (params) => {
        const p = params?.[0]
        if (!p) return ''
        const item = items[p.dataIndex]
        const full = escapeHtml(item?.name || p.name || '')
        return `<div style="font-weight:600;margin-bottom:3px">${full}</div><div>ROE：<strong>${escapeHtml(p.value ?? '—')}%</strong></div>`
      },
    },
    grid: { left: 10, right: 20, top: 10, bottom: 16, containLabel: true },
    xAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11, formatter: '{value}%' },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)', type: 'dashed' } },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      triggerEvent: true,
      data: items.map((i) => shortName(i.name, i.code, 10)),
      _fullLabels: items.map((i) => ({ title: i.name, sub: i.code ? `股票代码：${i.code}` : '' })),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#cbd5e1', fontSize: 11 },
    },
    series: [
      {
        name: 'ROE',
        type: 'bar',
        barMaxWidth: 16,
        data: items.map((i) => i.value),
        itemStyle: { color: '#7fa3c9', borderRadius: [0, 5, 5, 0] },
      },
    ],
  }
})

const darkRevOption = computed(() => {
  const items = (dash.value?.revenue_ranking || []).slice(0, 7)
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15, 23, 42, 0.92)',
      borderColor: 'rgba(148, 163, 184, 0.25)',
      textStyle: { color: '#f1f5f9', fontSize: 12 },
      formatter: (params) => {
        if (!params?.length) return ''
        const item = items[params[0].dataIndex]
        const full = escapeHtml(item?.name || params[0].axisValue || '')
        const unit = escapeHtml(currencyYiUnit(item?.currency || 'CNY'))
        const lines = params.map(
          (p) => `<div>${escapeHtml(p.seriesName)}：<strong>${escapeHtml(p.value ?? '—')} ${unit}</strong></div>`
        )
        return `<div style="font-weight:600;margin-bottom:3px">${full}</div>${lines.join('')}`
      },
    },
    legend: {
      data: ['营收', '净利润'],
      icon: 'roundRect',
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: '#cbd5e1', fontSize: 11 },
    },
    grid: { left: 10, right: 14, top: 32, bottom: 12, containLabel: true },
    xAxis: {
      type: 'category',
      triggerEvent: true,
      data: items.map((i) => shortName(i.name, i.code, 8)),
      _fullLabels: items.map((i) => ({ title: i.name, sub: i.code ? `股票代码：${i.code}` : '' })),
      axisLine: { lineStyle: { color: 'rgba(148,163,184,0.2)' } },
      axisTick: { show: false },
      axisLabel: { color: '#cbd5e1', fontSize: 11, interval: 0, rotate: items.length > 5 ? 24 : 0 },
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)', type: 'dashed' } },
    },
    series: [
      { name: '营收', type: 'bar', barMaxWidth: 18, barMinHeight: 4, data: items.map((i) => i.revenue_yi), itemStyle: { color: '#7fa3c9', borderRadius: [4, 4, 0, 0] } },
      { name: '净利润', type: 'bar', barMaxWidth: 18, barMinHeight: 3, data: items.map((i) => i.net_profit_yi), itemStyle: { color: '#76a897', borderRadius: [4, 4, 0, 0] } },
    ],
  }
})

const darkRadarOption = computed(() => {
  const s = activeCompany.value?.scores || {}
  return {
    backgroundColor: 'transparent',
    tooltip: {
      backgroundColor: 'rgba(15, 23, 42, 0.92)',
      borderColor: 'rgba(148, 163, 184, 0.25)',
      textStyle: { color: '#f1f5f9', fontSize: 12 },
    },
    radar: {
      axisName: { color: '#cbd5e1', fontSize: 11 },
      splitLine: { lineStyle: { color: 'rgba(148,163,184,0.2)' } },
      axisLine: { lineStyle: { color: 'rgba(148,163,184,0.16)' } },
      splitArea: { areaStyle: { color: ['rgba(30,41,59,0.35)', 'rgba(15,23,42,0.35)'] } },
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
            name: activeCompany.value?.company_name || '',
            value: [s.solvency ?? 0, s.profitability ?? 0, s.operation ?? 0, s.growth ?? 0, s.cashflow ?? 0],
            areaStyle: { color: 'rgba(127, 163, 201, 0.24)' },
            lineStyle: { color: '#93b4d8', width: 2 },
            itemStyle: { color: '#93b4d8' },
          },
        ],
      },
    ],
  }
})

function updateClock() {
  clockText.value = new Date().toLocaleString('zh-CN', { hour12: false })
}

function enterFullscreen() {
  screenMode.value = true
  updateClock()
  if (document.documentElement.requestFullscreen) {
    document.documentElement.requestFullscreen().catch(() => {})
  }
}

function exitFullscreen() {
  screenMode.value = false
  if (document.fullscreenElement && document.exitFullscreen) {
    document.exitFullscreen().catch(() => {})
  }
}

function onFullscreenChange() {
  if (!document.fullscreenElement && screenMode.value) {
    screenMode.value = false
  }
}

function onKeyDown(e) {
  if (e.key === 'Escape' && screenMode.value) {
    exitFullscreen()
  }
}

function formatUptime(sec) {
  if (!sec || sec < 60) return `${sec || 0} 秒`
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  if (h >= 24) return `${Math.floor(h / 24)} 天 ${h % 24} 小时`
  if (h > 0) return `${h} 小时 ${m} 分钟`
  return `${m} 分钟`
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [d, l, h] = await Promise.all([
      getDashboard(),
      getTaskLogs(50),
      getSystemHealthDetail().catch(() => null),
    ])
    dash.value = d
    logs.value = l
    health.value = h
    const validIds = new Set((d?.companies || []).map((c) => c.report_id))
    selectedCompanyCodes.value = selectedCompanyCodes.value.filter((id) => validIds.has(id))
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  load()
  updateClock()
  clockTimer = setInterval(() => {
    if (screenMode.value) updateClock()
  }, 1000)
  carouselTimer = setInterval(() => {
    if (screenMode.value && autoPlay.value && (dash.value?.companies?.length || 0) > 1) {
      stepCompany(1)
    }
  }, 8000)
  document.addEventListener('fullscreenchange', onFullscreenChange)
  window.addEventListener('keydown', onKeyDown)
})

onBeforeUnmount(() => {
  clearInterval(clockTimer)
  clearInterval(carouselTimer)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  window.removeEventListener('keydown', onKeyDown)
  if (screenMode.value || document.fullscreenElement) {
    exitFullscreen()
  }
})
</script>

<style scoped>
.screen-root {
  position: fixed;
  inset: 0;
  z-index: 100;
  background: radial-gradient(ellipse 80% 50% at 50% -10%, rgba(37, 99, 235, 0.16) 0%, #070b14 60%);
  color: #e2e8f0;
  padding: 20px 26px;
  overflow-y: auto;
}
.screen-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.screen-title {
  font-size: 18px;
  font-weight: 600;
  letter-spacing: -0.015em;
  color: #ffffff;
}
.screen-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.screen-clock {
  font-variant-numeric: tabular-nums;
  font-size: 12.5px;
  color: rgba(203, 213, 225, 0.72);
}
.screen-btn {
  padding: 5px 12px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.04);
  color: #e2e8f0;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.screen-btn:hover {
  border-color: rgba(255, 255, 255, 0.28);
  background: rgba(255, 255, 255, 0.08);
  color: #fff;
}
.screen-kpis {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin: 16px 0;
}
.screen-kpi {
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 12px;
  padding: 14px 16px;
}
.sk-label {
  font-size: 11.5px;
  color: rgba(203, 213, 225, 0.62);
}
.sk-val {
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
  color: #ffffff;
  margin-top: 4px;
}
.sk-val small {
  font-size: 12.5px;
  font-weight: 400;
  color: rgba(203, 213, 225, 0.62);
}
.screen-grid {
  display: grid;
  grid-template-columns: 1.1fr 1.2fr 0.85fr;
  gap: 14px;
}
.m-dash-card {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 13px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.dash-company-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 14px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}
.dash-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-secondary);
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.15s var(--ease);
}
.dash-chip:hover {
  border-color: var(--border-strong);
  color: var(--text);
}
.persona-panel {
  border-color: var(--border-strong);
}
.persona-filter-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}
.persona-card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}
.persona-item-card {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
  background: var(--surface-subtle);
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.2s ease, background 0.2s ease, transform 0.2s ease;
}
.persona-item-card:hover {
  border-color: var(--border-strong);
  background: #ffffff;
  transform: translateY(-1px);
}
.persona-item-card.persona-picked {
  border-color: #0f172a;
  background: #ffffff;
  box-shadow: 0 4px 14px -6px rgba(15, 23, 42, 0.14);
}
.persona-item-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.rank-index {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  color: #64748b;
  margin-right: 6px;
}
.persona-name {
  font-size: 14.5px;
  color: var(--text);
}
.persona-code {
  font-size: 11.5px;
  color: var(--muted);
  margin-left: 6px;
}
.persona-score-line {
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.persona-score-num {
  font-size: 22px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.02em;
}
.persona-verdict {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-secondary);
}
.persona-metrics-mini {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 10px;
  font-size: 12px;
  color: var(--muted);
  padding-top: 6px;
  border-top: 1px dashed var(--border);
}
.persona-metrics-mini strong {
  color: var(--text);
  font-weight: 600;
}
.persona-item-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}
.persona-disclaimer {
  margin-top: 12px;
  font-size: 11.5px;
  color: var(--muted);
}
.dash-chip.active {
  background: var(--ink);
  border-color: var(--ink);
  color: #ffffff;
  font-weight: 500;
}
.dash-chip.active .muted {
  color: rgba(255, 255, 255, 0.72);
}
.m-dash-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px;
  text-align: center;
}
.m-dash-metrics > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 12px;
}
@media (max-width: 960px) {
  .screen-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .screen-grid {
    grid-template-columns: 1fr;
  }
  .screen-root {
    padding: 12px;
  }
  .screen-title {
    font-size: 16px;
  }
}
.screen-panel {
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 16px;
}
.sp-title {
  font-size: 13.5px;
  font-weight: 600;
  color: rgba(248, 250, 252, 0.9);
  margin-bottom: 10px;
}
.dark-dupont {
  margin-top: 10px;
  padding-top: 12px;
  border-top: 1px solid rgba(148, 163, 184, 0.18);
}
.dd-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.dd-box {
  flex: 1;
  min-width: 90px;
  background: rgba(30, 41, 59, 0.75);
  border: 1px solid rgba(148, 163, 184, 0.2);
  border-radius: 8px;
  padding: 8px 10px;
  text-align: center;
}
.dd-hl {
  border-color: rgba(56, 189, 248, 0.6);
  background: rgba(14, 116, 144, 0.25);
}
.dd-val {
  font-size: 16px;
  font-weight: 700;
  color: #f8fafc;
  margin-top: 2px;
}
.dd-op {
  color: #94a3b8;
  font-weight: 700;
}
.dd-summary {
  margin-top: 10px;
  font-size: 12px;
  color: #cbd5e1;
  line-height: 1.5;
}
.screen-logs {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 540px;
  overflow-y: auto;
}
.sl-item {
  padding: 8px 10px;
  border-radius: 8px;
  background: rgba(30, 41, 59, 0.55);
  border-left: 3px solid #38bdf8;
  font-size: 12px;
}
.sl-sub {
  color: #94a3b8;
  font-size: 11px;
  margin-top: 3px;
}
@media (max-width: 1024px) {
  .screen-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .screen-grid {
    grid-template-columns: 1fr;
  }
}
.quadrant-card {
  border-color: var(--border-strong);
}
.p-tier-green {
  border-left: 3px solid #059669;
}
.p-tier-yellow {
  border-left: 3px solid #d97706;
}
.p-tier-red {
  border-left: 3px solid #dc2626;
}
.persona-action-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
}
.persona-procon-mini {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 11.8px;
  line-height: 1.45;
  padding: 7px 9px;
  border-radius: 8px;
  background: var(--surface-subtle);
}
.pp-pro {
  color: #047857;
}
.pp-con {
  color: #b45309;
}
</style>
