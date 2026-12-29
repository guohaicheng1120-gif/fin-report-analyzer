<template>
  <div>
    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="notice" class="alert alert-info">{{ notice }}</div>

    <!-- 非专业模式：首页首屏直接呈现对应角色的决策工作台（切模式即刻大变身，专业模式保持 100% 原样） -->
    <Transition name="soft-fade" mode="out-in">
      <!-- 1. 小白选股决策台 -->
      <div v-if="isRetail && homeDashCompanies.length" key="home-retail" class="card home-persona-card home-persona-retail">
        <div class="card-title" style="flex-wrap:wrap">
          <div>
            <span style="font-size:16.5px">小白选股决策榜 · 一眼看懂谁能重点关注、谁要避坑</span>
            <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">把 30 项专业指标翻译成红绿灯建议与「投 10 万」大白话</span>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <span class="badge badge-done">🟢 优选 {{ homeRetailSummary.green }} 家</span>
            <span class="badge badge-medium">🟡 观察 {{ homeRetailSummary.yellow }} 家</span>
            <span class="badge badge-high">🔴 避坑 {{ homeRetailSummary.red }} 家</span>
          </div>
        </div>
        <div class="hp-grid">
          <div v-for="c in homeRetailCards" :key="c.report_id" v-tilt="{ max: 3.4, lift: 2 }" class="hp-card" :class="`hp-tier-${c._dec.tier}`">
            <div class="hp-head">
              <div>
                <strong class="hp-name">{{ c.company_name }}</strong>
                <code class="hp-code">{{ c.stock_code }}</code>
              </div>
              <span class="badge" :class="c._dec.badgeClass">{{ c._dec.lightLabel }}</span>
            </div>
            <div class="hp-action">{{ c._dec.actionTitle }}</div>
            <ul class="hp-bullets">
              <li>{{ c._dec.tenWanCards[0].headline }}</li>
              <li>{{ c._dec.tenWanCards[1].headline }}</li>
            </ul>
            <div class="hp-foot">
              <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">看 10 万账本诊断 →</router-link>
              <router-link
                v-if="homeDashCompanies.length >= 2"
                :to="{ path: '/compare', query: { ids: String(c.report_id) } }"
                class="btn btn-sm"
              >
                和同行 PK
              </router-link>
            </div>
          </div>
        </div>
        <div class="hp-foot-bar">
          <span class="muted" style="font-size:11.5px">提示：仅基于公开财报量化规则，不构成直接买卖建议；点击顶部「大屏」可查看四象限选股气泡图。</span>
          <router-link to="/dashboard" class="btn btn-sm">打开小白四象限选股图 →</router-link>
        </div>
      </div>

      <!-- 2. 机构尽调寻标台 -->
      <div v-else-if="isInvestor && homeDashCompanies.length" key="home-investor" class="card home-persona-card home-persona-investor">
        <div class="card-title" style="flex-wrap:wrap">
          <div>
            <span style="font-size:16.5px">机构尽调寻标工作台 · 优先立项标的池</span>
            <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">按盈利护城河、现金流质量与成长性自动排位</span>
          </div>
          <router-link to="/compare" class="btn btn-primary btn-sm">进入多标的横向尽调 →</router-link>
        </div>
        <div class="hp-grid">
          <div v-for="(c, idx) in homeInvestorCards" :key="c.report_id" v-tilt="{ max: 3.4, lift: 2 }" class="hp-card">
            <div class="hp-head">
              <div>
                <span class="hp-rank">#{{ idx + 1 }}</span>
                <strong class="hp-name">{{ c.company_name }}</strong>
                <code class="hp-code">{{ c.stock_code }}</code>
              </div>
              <span class="badge" :class="c._inv.badgeClass">{{ c._inv.stageLabel }}</span>
            </div>
            <div class="hp-action">综合尽调匹配度 {{ c._inv.fit }} / 100 · {{ c.year || '最新' }}年报</div>
            <ul class="hp-bullets">
              <li>{{ c._inv.checklist[0].text }}</li>
              <li>{{ c._inv.checklist[1].text }}</li>
            </ul>
            <div class="hp-foot">
              <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">进入尽调档案 →</router-link>
              <router-link :to="{ path: '/compare', query: { ids: String(c.report_id) } }" class="btn btn-sm">同业对比</router-link>
            </div>
          </div>
        </div>
      </div>

      <!-- 3. 信贷风控排雷台 -->
      <div v-else-if="isRisk && homeDashCompanies.length" key="home-risk" class="card home-persona-card home-persona-risk">
        <div class="card-title" style="flex-wrap:wrap">
          <div>
            <span style="font-size:16.5px">信贷风控排雷台 · 按风险暴露从高到低审查</span>
            <span class="muted" style="margin-left:8px;font-weight:400;font-size:12.5px">高杠杆、低回款或触发预警的主体自动置顶提示</span>
          </div>
          <router-link to="/dashboard" class="btn btn-sm">查看风控四象限矩阵 →</router-link>
        </div>
        <div class="hp-grid">
          <div v-for="c in homeRiskCards" :key="c.report_id" v-tilt="{ max: 3.4, lift: 2 }" class="hp-card" :class="`hp-risk-${c._rk.riskTier}`">
            <div class="hp-head">
              <div>
                <strong class="hp-name">{{ c.company_name }}</strong>
                <code class="hp-code">{{ c.stock_code }}</code>
              </div>
              <span class="badge" :class="c._rk.badgeClass">{{ c._rk.verdict }}</span>
            </div>
            <ul class="hp-bullets">
              <li>{{ c._rk.checklist[0].text }}</li>
              <li>{{ c._rk.checklist[2].text }} · 异常信号 {{ c.risk_count }} 条</li>
            </ul>
            <div class="hp-foot">
              <router-link :to="`/reports/${c.report_id}`" class="btn btn-primary btn-sm">进入授信核查 →</router-link>
            </div>
          </div>
        </div>
      </div>
    </Transition>

    <!-- 顶部统计概览（小白模式下隐藏偏工程的解析耗时卡片，聚焦资产池概况） -->
    <div class="grid-4" style="margin-bottom:20px" v-if="stats && !isRetail">
      <div class="kpi-card kpi-accent-blue" v-tilt="{ max: 3.8, lift: 2 }">
        <div class="kpi-label">已完成 / 已上传财报</div>
        <div class="kpi-value">{{ stats.done_reports }} <span class="muted" style="font-size:14px">/ {{ stats.total_reports }}</span></div>
        <div class="kpi-sub">仅当前账号可见，数据严格隔离</div>
      </div>
      <div class="kpi-card kpi-accent-teal" v-tilt="{ max: 3.8, lift: 2 }">
        <div class="kpi-label">覆盖上市公司</div>
        <div class="kpi-value">{{ stats.company_count }} <span class="muted" style="font-size:14px">家</span></div>
        <div class="kpi-sub">支持估值分位、可持续性与横向对比</div>
      </div>
      <div class="kpi-card kpi-accent-indigo" v-tilt="{ max: 3.8, lift: 2 }">
        <div class="kpi-label">平均处理总耗时</div>
        <div class="kpi-value">{{ stats.avg_total_seconds != null ? `${stats.avg_total_seconds}s` : (stats.avg_parse_seconds != null ? `${stats.avg_parse_seconds}s` : '—') }}</div>
        <div class="kpi-sub">其中 PDF 解析均耗时 {{ stats.avg_parse_seconds != null ? `${stats.avg_parse_seconds}s` : '—' }}（含 AI 并发生成）</div>
      </div>
      <div class="kpi-card kpi-accent-amber" v-tilt="{ max: 3.8, lift: 2 }">
        <div class="kpi-label">识别高风险信号</div>
        <div class="kpi-value">{{ stats.high_risk_count }} <span class="muted" style="font-size:14px">条</span></div>
        <div class="kpi-sub">规则引擎 + 财务指标自动扫描</div>
      </div>
    </div>

    <!-- 财报导入区：巨潮资讯自动获取 / 手动上传 PDF -->
    <div class="card">
      <div class="tabs" style="margin-bottom:18px">
        <button class="tab-btn" :class="{ active: importMode === 'cninfo' }" @click="importMode = 'cninfo'">
          巨潮 A 股年报
        </button>
        <button class="tab-btn" :class="{ active: importMode === 'sec' }" @click="importMode = 'sec'">
          美股 SEC 年报
        </button>
        <button class="tab-btn" :class="{ active: importMode === 'upload' }" @click="importMode = 'upload'">
          本地上传 PDF（中 / 英）
        </button>
      </div>

      <Transition name="tab-soft" mode="out-in">
      <!-- 模式 1：巨潮资讯自动获取 -->
      <div v-if="importMode === 'cninfo'" key="cninfo">
        <form @submit.prevent="onCninfoSearch(false)" style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px">
          <input
            v-model.trim="cnQuery"
            type="text"
            placeholder="模糊搜索：代码 / 简称 / 俗称(宁王、招行) / 行业(白酒、芯片、运营商) / 错别字纠偏…"
            class="cn-input"
            @input="onCnQueryInput"
          />
          <button type="submit" class="btn btn-primary" v-magnet="{ strength: 0.14, max: 3 }" :disabled="cnSearching || !cnQuery">
            {{ cnSearching ? '检索中…' : '搜索上市公司' }}
          </button>
        </form>

        <div class="mobile-scroll-row" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px">
          <span class="muted" style="font-size:12px">试试模糊词：</span>
          <button
            v-for="kw in fuzzyExamples"
            :key="kw"
            type="button"
            class="fuzzy-chip"
            @click="quickFuzzySearch(kw)"
          >
            {{ kw }}
          </button>
        </div>

        <div v-if="cnStocks.length" style="margin-bottom:14px">
          <div class="muted" style="margin-bottom:6px">为您模糊匹配到 {{ cnStocks.length }} 家上市公司（点击查询历年年报）：</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button
              v-for="s in cnStocks"
              :key="s.code"
              class="btn btn-sm"
              :class="{ 'btn-primary': selectedStock?.code === s.code }"
              @click="onSelectStock(s)"
            >
              <span>{{ s.name }} ({{ s.code }})</span>
              <span
                v-if="s.match_hint && s.match_hint !== '精确匹配' && s.match_hint !== '在线检索'"
                class="match-hint-tag"
                :class="{ 'match-hint-active': selectedStock?.code === s.code }"
              >
                {{ s.match_hint }}
              </span>
            </button>
          </div>
        </div>

        <div v-if="cnLoadingAnns" class="muted">正在从巨潮资讯网查询历年年度报告…</div>
        <div v-else-if="cnAnns.length" class="cn-anns-box">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
            <strong>{{ selectedStock?.name }}（{{ selectedStock?.code }}）近年正式年度报告（默认勾选尚未导入的近 3 年）：</strong>
            <button
              class="btn btn-primary btn-sm"
              :disabled="!pickedAnns.length || cnFetching"
              @click="onCninfoFetch"
            >
              {{ cnFetching ? '正在从巨潮下载入库…' : `一键抓取并解析（已选 ${pickedAnns.length} 份）` }}
            </button>
          </div>
          <div style="display:flex;flex-direction:column;gap:6px">
            <label v-for="a in cnAnns" :key="a.announcement_id" class="ann-row">
              <input type="checkbox" :value="a.announcement_id" v-model="pickedAnns" />
              <span class="badge badge-low">{{ a.year }} 年报</span>
              <span>{{ a.title }}</span>
              <span v-if="isAlreadyImported(a.code, a.year)" class="badge badge-done">已在列表</span>
              <span class="muted" style="margin-left:auto">发布日期：{{ a.publish_date }}</span>
            </label>
          </div>
        </div>
      </div>

      <!-- 模式 2：美国证监会 SEC EDGAR 英文年报自动获取 -->
      <div v-else-if="importMode === 'sec'" key="sec">
        <form @submit.prevent="onSecSearch(false)" style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px">
          <input
            v-model.trim="secQuery"
            type="text"
            placeholder="输入美股代码 / 英文名 / 中文俗称（如 AAPL、苹果、NVDA、英伟达、特斯拉、微软、阿里）…"
            class="cn-input"
            @input="onSecQueryInput"
          />
          <button type="submit" class="btn btn-primary" v-magnet="{ strength: 0.14, max: 3 }" :disabled="secSearching || !secQuery">
            {{ secSearching ? '检索中…' : '搜索美股公司' }}
          </button>
        </form>

        <div class="mobile-scroll-row" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px">
          <span class="muted" style="font-size:12px">热门美股 / 中概：</span>
          <button
            v-for="kw in secExamples"
            :key="kw"
            type="button"
            class="fuzzy-chip"
            @click="quickSecSearch(kw)"
          >
            {{ kw }}
          </button>
        </div>

        <div v-if="secStocks.length" style="margin-bottom:14px">
          <div class="muted" style="margin-bottom:6px">匹配到 {{ secStocks.length }} 家 SEC 上市公司（点击查询 10-K / 20-F 英文年报）：</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button
              v-for="s in secStocks"
              :key="s.ticker"
              class="btn btn-sm"
              :class="{ 'btn-primary': selectedSecStock?.ticker === s.ticker }"
              @click="onSelectSecStock(s)"
            >
              <span>{{ s.name }} ({{ s.ticker }})</span>
              <span
                v-if="s.match_hint"
                class="match-hint-tag"
                :class="{ 'match-hint-active': selectedSecStock?.ticker === s.ticker }"
              >
                {{ s.match_hint }}
              </span>
            </button>
          </div>
        </div>

        <div v-if="secLoadingFilings" class="muted">正在从美国证监会 SEC EDGAR 查询历年 10-K / 20-F 英文年报…</div>
        <div v-else-if="secFilings.length" class="cn-anns-box">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
            <strong>{{ selectedSecStock?.name }}（{{ selectedSecStock?.ticker }}）SEC 正式英文年报（自动提取官方 XBRL 三大报表 + 生成中文研报）：</strong>
            <button
              class="btn btn-primary btn-sm"
              :disabled="!pickedSecFilings.length || secFetching"
              @click="onSecFetch"
            >
              {{ secFetching ? '正在入库解析…' : `一键抓取并分析（已选 ${pickedSecFilings.length} 份）` }}
            </button>
          </div>
          <div style="display:flex;flex-direction:column;gap:6px">
            <label v-for="f in secFilings" :key="f.accession" class="ann-row">
              <input type="checkbox" :value="f.accession" v-model="pickedSecFilings" />
              <span class="badge badge-low">FY{{ f.year }} · {{ f.form }}</span>
              <span>{{ f.title }}</span>
              <span v-if="isAlreadyImported(f.ticker, f.year)" class="badge badge-done">已在列表</span>
              <span class="muted" style="margin-left:auto">申报日：{{ f.filing_date }}</span>
            </label>
          </div>
        </div>
      </div>

      <!-- 模式 3：本地手动上传 -->
      <div v-else key="upload">
        <div
          class="dropzone"
          :class="{ active: dragging, disabled: uploading }"
          @dragover.prevent="!uploading && (dragging = true)"
          @dragleave.prevent="dragging = false"
          @drop.prevent="onDrop"
          @click="!uploading && fileInput && fileInput.click()"
        >
          <input ref="fileInput" type="file" accept=".pdf" multiple hidden @change="onFileSelect" />
          <div class="dropzone-icon" aria-hidden="true">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
          </div>
          <div v-if="!uploading">
            <strong>点击选择或拖拽 PDF 财报到此处</strong>
            <div class="muted" style="margin-top:4px">支持 A 股中文年报/季报及美股/港股英文 PDF 财报，单文件 ≤ 50MB，支持多选批量上传</div>
          </div>
          <div v-else>
            <strong>正在上传：{{ uploadName }} ({{ uploadPct }}%)</strong>
            <div class="progress-bar"><div class="progress-fill" :style="{ width: `${uploadPct}%` }"></div></div>
          </div>
        </div>
      </div>
      </Transition>
    </div>

    <!-- 列表区 -->
    <div class="card">
      <!-- 顶部工具栏：搜索 + 状态 + 排序 + 视图切换 -->
      <div class="card-title" style="flex-wrap:wrap">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <span>我的财报列表（{{ filteredReports.length }}）</span>
          <div class="pill-group">
            <button class="pill-btn" :class="{ active: viewMode === 'grouped' }" @click="viewMode = 'grouped'">
              按公司分组
            </button>
            <button class="pill-btn" :class="{ active: viewMode === 'flat' }" @click="viewMode = 'flat'">
              平铺列表
            </button>
          </div>
          <button v-if="viewMode === 'grouped' && pagedGroupedReports.length > 1" class="btn btn-sm" @click="toggleAllCollapse">
            {{ allCollapsed ? '全部展开' : '全部折叠' }}
          </button>
        </div>

        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <div class="search-wrap">
            <input
              v-model.trim="searchText"
              type="text"
              placeholder="模糊搜公司 / 代码 / 年份（如 茅台 2025）…"
              class="search-input"
              style="padding-right:28px"
            />
            <button
              v-if="searchText"
              type="button"
              class="search-clear-btn"
              title="清除搜索词"
              @click="searchText = ''"
            >
              ×
            </button>
          </div>
          <select v-model="sortBy" class="sort-select">
            <option value="year_desc">按财报年度降序</option>
            <option value="created_desc">按上传时间最新</option>
            <option value="code_asc">按股票代码排序</option>
          </select>
          <div class="pill-group">
            <button
              v-for="m in marketFilters"
              :key="m.value"
              class="pill-btn"
              :class="{ active: marketFilter === m.value }"
              @click="marketFilter = m.value"
            >
              {{ m.label }}
            </button>
          </div>
          <div class="pill-group">
            <button
              v-for="f in statusFilters"
              :key="f.value"
              class="pill-btn"
              :class="{ active: statusFilter === f.value }"
              @click="statusFilter = f.value"
            >
              {{ f.label }}
            </button>
          </div>
          <button class="btn btn-sm" @click="load">刷新</button>
        </div>
      </div>

      <!-- 公司分类快捷筛选栏 -->
      <div v-if="companyTabs.length > 1" class="company-bar mobile-scroll-row">
        <button
          class="company-chip"
          :class="{ active: companyFilter === '' }"
          @click="companyFilter = ''"
        >
          全部公司 ({{ reports.length }})
        </button>
        <button
          v-for="c in companyTabs"
          :key="c.key"
          class="company-chip"
          :class="{ active: companyFilter === c.key }"
          @click="companyFilter = c.key"
        >
          {{ c.name }}
          <span v-if="c.code" class="muted" style="font-size:11px">{{ c.code }}</span>
          <span class="chip-count">{{ c.count }}</span>
        </button>
      </div>

      <!-- 批量操作栏（有勾选项时展开） -->
      <Transition name="soft-fade">
      <div v-if="selectedIds.length" class="batch-bar">
        <span>已选择 <strong>{{ selectedIds.length }}</strong> 份财报</span>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button
            v-if="selectedDoneIds.length >= 2 && selectedDoneIds.length <= 5"
            class="btn btn-primary btn-sm"
            @click="onBatchCompare"
          >
            横向对比选中 ({{ selectedDoneIds.length }})
          </button>
          <button
            v-if="selectedDoneIds.length"
            class="btn btn-sm"
            :disabled="batchBusy"
            @click="onBatchReanalyze"
          >
            批量重新生成 AI 报告
          </button>
          <button class="btn btn-sm" :disabled="batchBusy" @click="onBatchReprocess">
            批量重跑解析
          </button>
          <button class="btn btn-danger btn-sm" :disabled="batchBusy" @click="onBatchDelete">
            批量删除 ({{ selectedIds.length }})
          </button>
          <button class="btn btn-sm" @click="selectedIds = []">取消选择</button>
        </div>
      </div>
      </Transition>

      <div v-if="initialLoading" class="skeleton-box">
        <div class="skeleton-bar" style="width:38%"></div>
        <div class="skeleton-bar" style="width:100%;height:44px"></div>
        <div class="skeleton-bar" style="width:100%;height:44px"></div>
        <div class="skeleton-bar" style="width:86%;height:44px"></div>
      </div>

      <div v-else-if="!filteredReports.length" class="muted" style="text-align:center;padding:36px 0">
        {{ reports.length ? '没有符合筛选条件的财报。' : '暂无财报记录，请在上方从巨潮资讯网一键获取或手动上传 PDF。' }}
      </div>

      <!-- 视图 A：按公司分组视图（按整公司分页，每页约 pageSize 条） -->
      <div v-else-if="viewMode === 'grouped'" class="group-list">
        <div v-for="g in pagedGroupedReports" :key="g.key" class="company-group">
          <div class="group-header">
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
              <input
                type="checkbox"
                :checked="isGroupAllSelected(g)"
                @change="toggleGroupSelect(g, $event.target.checked)"
                title="全选该公司全部财报"
              />
              <button class="collapse-btn" @click="toggleCollapse(g.key)">
                {{ collapsedGroups[g.key] ? '▸' : '▾' }}
              </button>
              <strong style="font-size:15px">{{ g.name }}</strong>
              <code v-if="g.code" class="muted">{{ g.code }}</code>
              <span v-if="g.code" class="badge" :class="isUsCode(g.code) ? 'badge-medium' : 'badge-low'">
                {{ isUsCode(g.code) ? '美股 SEC' : 'A股' }}
              </span>
              <span class="badge badge-low">{{ g.items.length }} 份财报</span>
              <span v-if="g.yearSpan" class="muted">{{ g.yearSpan }}</span>
            </div>
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
              <router-link
                v-if="g.code && g.doneCount >= 1"
                :to="{ path: '/compare', query: { code: g.code } }"
                class="btn btn-sm"
              >
                多年度趋势
              </router-link>
              <button class="btn btn-danger btn-sm" @click="onDeleteGroup(g)">删除该公司全部</button>
            </div>
          </div>

          <template v-if="!collapsedGroups[g.key]">
            <div class="table-wrap desktop-table">
              <table>
                <thead>
                  <tr>
                    <th style="width:36px"></th>
                    <th>年度</th>
                    <th>文件名 / 大小</th>
                    <th>状态 / 进度</th>
                    <th class="num">处理耗时</th>
                    <th>上传时间</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in g.items" :key="r.id" :class="{ 'row-selected': selectedIds.includes(r.id) }">
                    <td><input type="checkbox" :value="r.id" v-model="selectedIds" /></td>
                    <td>
                      <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" style="font-weight:600">
                        {{ r.year ? `${r.year} 年` : '未识别' }}
                      </router-link>
                      <span v-else>{{ r.year || '—' }}</span>
                    </td>
                    <td>
                      <div>{{ r.filename }}</div>
                      <div class="muted">{{ fmtFileSize(r.file_size) }}<span v-if="r.page_count"> · {{ r.page_count }}页</span></div>
                    </td>
                    <td>
                      <span class="badge" :class="`badge-${r.status}`">{{ statusLabel[r.status] || r.status }}</span>
                      <div class="muted" style="margin-top:2px">{{ r.error || r.progress }}</div>
                    </td>
                    <td class="num">
                      <div>{{ r.total_seconds != null ? `${r.total_seconds}s` : (r.parse_seconds != null ? `${r.parse_seconds}s` : '—') }}</div>
                      <div v-if="r.parse_seconds != null && r.total_seconds != null" class="muted" style="font-size:11px">解析 {{ r.parse_seconds }}s</div>
                    </td>
                    <td class="muted">{{ fmtTime(r.created_at) }}</td>
                    <td style="white-space:nowrap">
                      <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" class="btn btn-primary btn-sm" style="margin-right:6px">
                        查看分析
                      </router-link>
                      <button class="btn btn-sm" style="margin-right:6px" @click="onReprocess(r.id)">
                        {{ r.status === 'processing' ? '强制重跑' : '重跑' }}
                      </button>
                      <button class="btn btn-danger btn-sm" @click="onDelete(r.id)">删除</button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <!-- 移动端原生卡片流 -->
            <div class="mobile-cards m-group-cards">
              <div v-for="r in g.items" :key="r.id" class="m-report-card" :class="{ 'row-selected': selectedIds.includes(r.id) }">
                <div class="m-card-top">
                  <label class="m-card-title">
                    <input type="checkbox" :value="r.id" v-model="selectedIds" />
                    <strong>{{ r.year ? `${r.year} 年度财报` : '未识别年度' }}</strong>
                  </label>
                  <span class="badge" :class="`badge-${r.status}`">{{ statusLabel[r.status] || r.status }}</span>
                </div>
                <div class="m-card-file">{{ r.filename }}</div>
                <div class="m-card-meta">
                  <span>{{ fmtFileSize(r.file_size) }}<template v-if="r.page_count"> · {{ r.page_count }}页</template></span>
                  <span>耗时 {{ r.total_seconds != null ? `${r.total_seconds}s` : (r.parse_seconds != null ? `${r.parse_seconds}s` : '—') }}</span>
                </div>
                <div v-if="r.status !== 'done'" class="muted" style="font-size:12px">{{ r.error || r.progress }}</div>
                <div class="m-card-actions">
                  <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" class="btn btn-primary btn-sm" style="flex:1">
                    查看分析
                  </router-link>
                  <button class="btn btn-sm" @click="onReprocess(r.id)">{{ r.status === 'processing' ? '强制重跑' : '重跑' }}</button>
                  <button class="btn btn-danger btn-sm" @click="onDelete(r.id)">删除</button>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>

      <!-- 视图 B：平铺列表视图 -->
      <div v-else>
        <div class="table-wrap desktop-table">
          <table>
            <thead>
              <tr>
                <th style="width:36px">
                  <input
                    type="checkbox"
                    :checked="isAllPageSelected"
                    @change="toggleSelectPage($event.target.checked)"
                    title="全选当前页"
                  />
                </th>
                <th>公司</th>
                <th>代码</th>
                <th>年度</th>
                <th>文件名 / 大小</th>
                <th>状态 / 进度</th>
                <th class="num">处理耗时</th>
                <th>上传时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in pagedFlatReports" :key="r.id" :class="{ 'row-selected': selectedIds.includes(r.id) }">
                <td><input type="checkbox" :value="r.id" v-model="selectedIds" /></td>
                <td>
                  <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" style="font-weight:600">
                    {{ r.company_name || '未识别公司' }}
                  </router-link>
                  <span v-else>{{ r.company_name || '解析中…' }}</span>
                </td>
                <td><code>{{ r.stock_code || '—' }}</code></td>
                <td>{{ r.year || '—' }}</td>
                <td>
                  <div>{{ r.filename }}</div>
                  <div class="muted">{{ fmtFileSize(r.file_size) }}<span v-if="r.page_count"> · {{ r.page_count }}页</span></div>
                </td>
                <td>
                  <span class="badge" :class="`badge-${r.status}`">{{ statusLabel[r.status] || r.status }}</span>
                  <div class="muted" style="margin-top:2px">{{ r.error || r.progress }}</div>
                </td>
                <td class="num">
                  <div>{{ r.total_seconds != null ? `${r.total_seconds}s` : (r.parse_seconds != null ? `${r.parse_seconds}s` : '—') }}</div>
                  <div v-if="r.parse_seconds != null && r.total_seconds != null" class="muted" style="font-size:11px">解析 {{ r.parse_seconds }}s</div>
                </td>
                <td class="muted">{{ fmtTime(r.created_at) }}</td>
                <td style="white-space:nowrap">
                  <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" class="btn btn-primary btn-sm" style="margin-right:6px">
                    查看分析
                  </router-link>
                  <button class="btn btn-sm" style="margin-right:6px" @click="onReprocess(r.id)">
                    {{ r.status === 'processing' ? '强制重跑' : '重跑' }}
                  </button>
                  <button class="btn btn-danger btn-sm" @click="onDelete(r.id)">删除</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="mobile-cards">
          <div v-for="r in pagedFlatReports" :key="r.id" class="m-report-card" :class="{ 'row-selected': selectedIds.includes(r.id) }">
            <div class="m-card-top">
              <label class="m-card-title">
                <input type="checkbox" :value="r.id" v-model="selectedIds" />
                <strong>{{ r.company_name || '解析中…' }}</strong>
                <span v-if="r.year" class="badge badge-low">{{ r.year }}</span>
              </label>
              <span class="badge" :class="`badge-${r.status}`">{{ statusLabel[r.status] || r.status }}</span>
            </div>
            <div class="m-card-file">{{ r.filename }}</div>
            <div class="m-card-meta">
              <span><code>{{ r.stock_code || '—' }}</code> · {{ fmtFileSize(r.file_size) }}</span>
              <span>耗时 {{ r.total_seconds != null ? `${r.total_seconds}s` : (r.parse_seconds != null ? `${r.parse_seconds}s` : '—') }}</span>
            </div>
            <div v-if="r.status !== 'done'" class="muted" style="font-size:12px">{{ r.error || r.progress }}</div>
            <div class="m-card-actions">
              <router-link v-if="r.status === 'done'" :to="`/reports/${r.id}`" class="btn btn-primary btn-sm" style="flex:1">
                查看分析
              </router-link>
              <button class="btn btn-sm" @click="onReprocess(r.id)">{{ r.status === 'processing' ? '强制重跑' : '重跑' }}</button>
              <button class="btn btn-danger btn-sm" @click="onDelete(r.id)">删除</button>
            </div>
          </div>
        </div>
      </div>

      <!-- 分页栏 -->
      <div v-if="filteredReports.length" class="pagination-bar">
        <div class="muted">
          共 <strong>{{ filteredReports.length }}</strong> 份财报 · 第 <strong>{{ currentPage }}</strong> / {{ totalPages }} 页
          <span v-if="viewMode === 'grouped' && totalPages > 1">（按整家公司分页，每页上限 {{ pageSize }} 份）</span>
        </div>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <select v-model.number="pageSize" class="sort-select" title="每页显示条数">
            <option :value="10">10 条/页</option>
            <option :value="15">15 条/页</option>
            <option :value="30">30 条/页</option>
            <option :value="50">50 条/页</option>
          </select>
          <button class="btn btn-sm" :disabled="currentPage <= 1" @click="currentPage -= 1">上一页</button>
          <button
            v-for="p in pageNumbers"
            :key="p"
            class="btn btn-sm"
            :class="{ 'btn-primary': p === currentPage }"
            @click="currentPage = p"
          >
            {{ p }}
          </button>
          <button class="btn btn-sm" :disabled="currentPage >= totalPages" @click="currentPage += 1">下一页</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  batchDeleteReports,
  batchReanalyzeReports,
  batchReprocessReports,
  deleteReport,
  fetchCninfoReports,
  fetchSecReports,
  getDashboard,
  getReportStats,
  listCninfoAnnouncements,
  listReports,
  listSecFilings,
  reprocessReport,
  searchCninfo,
  searchSec,
  uploadReport,
} from '../api/client'
import { fmtFileSize, fmtTime } from '../utils/format'
import { useViewMode } from '../composables/useViewMode'
import { evaluateInvestorDecision, evaluateRetailDecision, evaluateRiskDecision } from '../utils/decisionEngine'

const route = useRoute()
const router = useRouter()
const { viewMode: appViewMode, isPro, isRetail, isInvestor, isRisk } = useViewMode()
const reports = ref([])
const homeDashCompanies = ref([])
const initialLoading = ref(true)
const stats = ref(null)
const error = ref('')
const notice = ref('')
const importMode = ref('cninfo')

// 巨潮资讯网自动获取状态
const cnQuery = ref('')
const cnSearching = ref(false)
const cnStocks = ref([])
const selectedStock = ref(null)
const cnLoadingAnns = ref(false)
const cnAnns = ref([])
const pickedAnns = ref([])
const cnFetching = ref(false)
const fuzzyExamples = ['白酒', '运营商', '新能源', '芯片', '宁王', '招行', '中芯']
let cnSearchTimer = null
let cnSearchSeq = 0
let cnAnnSeq = 0
let secFilingSeq = 0
let loadSeq = 0
let alive = true

// 美股 SEC EDGAR 英文年报自动获取状态
const secQuery = ref('')
const secSearching = ref(false)
const secStocks = ref([])
const selectedSecStock = ref(null)
const secLoadingFilings = ref(false)
const secFilings = ref([])
const pickedSecFilings = ref([])
const secFetching = ref(false)
const secExamples = ['苹果', '英伟达', '特斯拉', '微软', '谷歌', '亚马逊', '阿里', '台积电']
let secSearchTimer = null
let secSearchSeq = 0

// 手动上传状态
const dragging = ref(false)
const uploading = ref(false)
const uploadName = ref('')
const uploadPct = ref(0)
const fileInput = ref(null)

// 列表视图、筛选、排序与批量选择
const viewMode = ref('grouped')
const searchText = ref('')
const marketFilter = ref('')
const statusFilter = ref('')
const companyFilter = ref('')
const sortBy = ref('year_desc')
const selectedIds = ref([])
const collapsedGroups = ref({})
const batchBusy = ref(false)
const currentPage = ref(1)
const pageSize = ref(15)
let timer = null

const statusLabel = {
  pending: '排队中',
  processing: '解析中',
  done: '已完成',
  failed: '失败',
}

const marketFilters = [
  { value: '', label: '全部市场' },
  { value: 'A', label: 'A股' },
  { value: 'US', label: '美股' },
]

function isACode(code) {
  return Boolean(code && /^\d{6}$/.test(code))
}

function isUsCode(code) {
  return Boolean(code && /^[A-Za-z]/.test(code))
}

const statusFilters = [
  { value: '', label: '全部' },
  { value: 'done', label: '已完成' },
  { value: 'processing', label: '解析中' },
  { value: 'failed', label: '失败' },
]

function companyKey(r) {
  return r.stock_code || r.company_name || '__unknown__'
}

const companyTabs = computed(() => {
  const map = new Map()
  for (const r of reports.value) {
    const key = companyKey(r)
    if (!map.has(key)) {
      map.set(key, { key, code: r.stock_code || '', name: r.company_name || '未识别公司', count: 0 })
    }
    const item = map.get(key)
    item.count += 1
    if (r.company_name && item.name === '未识别公司') item.name = r.company_name
  }
  return Array.from(map.values()).sort((a, b) => b.count - a.count)
})

function isSubsequence(needle, hay) {
  let i = 0
  for (let j = 0; j < hay.length && i < needle.length; j += 1) {
    if (hay[j] === needle[i]) i += 1
  }
  return i === needle.length
}

function fuzzyMatchLocal(hay, rawKw) {
  const tokens = rawKw.toLowerCase().split(/[\s,，/]+/).filter(Boolean)
  if (!tokens.length) return true
  const compactHay = hay.replace(/\s+/g, '')
  return tokens.every((tk) => {
    if (hay.includes(tk)) return true
    if (tk.length >= 2 && isSubsequence(tk, compactHay)) return true
    // 轻量中文错别字容错：长度 >= 3 时允许 1 字偏差
    if (tk.length >= 3) {
      let hit = 0
      for (const ch of new Set(tk)) {
        if (compactHay.includes(ch)) hit += 1
      }
      if (hit >= tk.length - 1) return true
    }
    return false
  })
}

const filteredReports = computed(() => {
  const kw = searchText.value.trim()
  const list = reports.value.filter((r) => {
    if (marketFilter.value === 'A' && !isACode(r.stock_code)) return false
    if (marketFilter.value === 'US' && !isUsCode(r.stock_code)) return false
    if (statusFilter.value) {
      if (statusFilter.value === 'processing') {
        if (r.status !== 'processing' && r.status !== 'pending') return false
      } else if (r.status !== statusFilter.value) {
        return false
      }
    }
    if (companyFilter.value && companyKey(r) !== companyFilter.value) return false
    if (kw) {
      const hay = `${r.company_name || ''} ${r.stock_code || ''} ${r.filename || ''} ${r.year || ''}`.toLowerCase()
      if (!fuzzyMatchLocal(hay, kw)) return false
    }
    return true
  })
  return [...list].sort((a, b) => {
    if (sortBy.value === 'year_desc') {
      return (b.year || 0) - (a.year || 0) || b.id - a.id
    }
    if (sortBy.value === 'code_asc') {
      return (a.stock_code || 'zzzzzz').localeCompare(b.stock_code || 'zzzzzz') || (b.year || 0) - (a.year || 0)
    }
    return b.id - a.id
  })
})

const groupedReports = computed(() => {
  const map = new Map()
  for (const r of filteredReports.value) {
    const key = companyKey(r)
    if (!map.has(key)) {
      map.set(key, { key, code: r.stock_code || '', name: r.company_name || '未识别公司', items: [], doneCount: 0 })
    }
    const g = map.get(key)
    g.items.push(r)
    if (r.status === 'done') g.doneCount += 1
    if (r.company_name && g.name === '未识别公司') g.name = r.company_name
  }
  return Array.from(map.values()).map((g) => {
    g.items.sort((a, b) => (b.year || 0) - (a.year || 0) || b.id - a.id)
    const years = g.items.map((x) => x.year).filter(Boolean)
    const yearSpan = years.length >= 2 ? `${Math.min(...years)}–${Math.max(...years)} 年` : years.length === 1 ? `${years[0]} 年` : ''
    return { ...g, yearSpan }
  })
})

// 分组分页：以每页 pageSize 条财报为容量，按整家公司打包分页，不把同一公司拆成两页
const groupPages = computed(() => {
  const pages = []
  let cur = []
  let count = 0
  for (const g of groupedReports.value) {
    if (cur.length && count + g.items.length > pageSize.value) {
      pages.push(cur)
      cur = []
      count = 0
    }
    cur.push(g)
    count += g.items.length
  }
  if (cur.length) pages.push(cur)
  return pages
})

const totalPages = computed(() => {
  if (viewMode.value === 'grouped') {
    return Math.max(1, groupPages.value.length)
  }
  return Math.max(1, Math.ceil(filteredReports.value.length / pageSize.value))
})

const pagedGroupedReports = computed(() => groupPages.value[currentPage.value - 1] || [])

const pagedFlatReports = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredReports.value.slice(start, start + pageSize.value)
})

const pageNumbers = computed(() => {
  const total = totalPages.value
  const cur = currentPage.value
  const start = Math.max(1, cur - 2)
  const end = Math.min(total, start + 4)
  const realStart = Math.max(1, end - 4)
  const arr = []
  for (let i = realStart; i <= end; i++) arr.push(i)
  return arr
})

const allCollapsed = computed(
  () => pagedGroupedReports.value.length > 0 && pagedGroupedReports.value.every((g) => collapsedGroups.value[g.key])
)

function toggleAllCollapse() {
  const next = !allCollapsed.value
  const copy = { ...collapsedGroups.value }
  for (const g of pagedGroupedReports.value) copy[g.key] = next
  collapsedGroups.value = copy
}

watch([searchText, marketFilter, statusFilter, companyFilter, sortBy, viewMode, pageSize], () => {
  currentPage.value = 1
})

watch(totalPages, (tp) => {
  if (currentPage.value > tp) currentPage.value = tp
})

watch(companyTabs, (tabs) => {
  if (companyFilter.value && !tabs.some((c) => c.key === companyFilter.value)) {
    companyFilter.value = ''
  }
})

const selectedDoneIds = computed(() => {
  const doneSet = new Set(reports.value.filter((r) => r.status === 'done').map((r) => r.id))
  return selectedIds.value.filter((id) => doneSet.has(id))
})

const isAllPageSelected = computed(
  () => pagedFlatReports.value.length > 0 && pagedFlatReports.value.every((r) => selectedIds.value.includes(r.id))
)

function isAlreadyImported(code, year) {
  return reports.value.some((r) => r.stock_code === code && r.year === year)
}

function toggleSelectPage(checked) {
  const ids = pagedFlatReports.value.map((r) => r.id)
  if (checked) {
    selectedIds.value = Array.from(new Set([...selectedIds.value, ...ids]))
  } else {
    const removeSet = new Set(ids)
    selectedIds.value = selectedIds.value.filter((id) => !removeSet.has(id))
  }
}

function isGroupAllSelected(g) {
  return g.items.length > 0 && g.items.every((r) => selectedIds.value.includes(r.id))
}

function toggleGroupSelect(g, checked) {
  const ids = g.items.map((r) => r.id)
  if (checked) {
    selectedIds.value = Array.from(new Set([...selectedIds.value, ...ids]))
  } else {
    const removeSet = new Set(ids)
    selectedIds.value = selectedIds.value.filter((id) => !removeSet.has(id))
  }
}

function toggleCollapse(key) {
  collapsedGroups.value = { ...collapsedGroups.value, [key]: !collapsedGroups.value[key] }
}

async function onBatchDelete() {
  if (!selectedIds.value.length) return
  if (!confirm(`确定批量删除选中的 ${selectedIds.value.length} 份财报及其分析数据吗？`)) return
  error.value = ''
  notice.value = ''
  batchBusy.value = true
  try {
    const res = await batchDeleteReports(selectedIds.value)
    selectedIds.value = []
    notice.value = `已成功批量删除 ${res.deleted} 份财报。`
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    batchBusy.value = false
  }
}

async function onDeleteGroup(g) {
  const ids = g.items.map((r) => r.id)
  if (!confirm(`确定删除「${g.name}」名下的全部 ${ids.length} 份财报吗？`)) return
  error.value = ''
  notice.value = ''
  batchBusy.value = true
  try {
    const res = await batchDeleteReports(ids)
    const rm = new Set(ids)
    selectedIds.value = selectedIds.value.filter((id) => !rm.has(id))
    notice.value = `已删除「${g.name}」的 ${res.deleted} 份财报。`
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    batchBusy.value = false
  }
}

async function onBatchReprocess() {
  if (!selectedIds.value.length) return
  error.value = ''
  notice.value = ''
  batchBusy.value = true
  try {
    const res = await batchReprocessReports(selectedIds.value)
    selectedIds.value = []
    notice.value = `已提交 ${res.queued} 份财报重新解析。`
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    batchBusy.value = false
  }
}

async function onBatchReanalyze() {
  if (!selectedDoneIds.value.length) return
  error.value = ''
  notice.value = ''
  batchBusy.value = true
  try {
    const res = await batchReanalyzeReports(selectedDoneIds.value)
    selectedIds.value = []
    notice.value = `已提交 ${res.queued} 份财报重新生成大模型分析报告。`
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    batchBusy.value = false
  }
}

function onBatchCompare() {
  router.push({ path: '/compare', query: { ids: selectedDoneIds.value.join(',') } })
}

function onCnQueryInput() {
  clearTimeout(cnSearchTimer)
  const q = cnQuery.value.trim()
  if (!q) {
    cnSearchSeq += 1
    cnSearching.value = false
    cnStocks.value = []
    return
  }
  cnSearchTimer = setTimeout(() => {
    onCninfoSearch(true)
  }, 300)
}

function quickFuzzySearch(kw) {
  cnQuery.value = kw
  onCninfoSearch(false)
}

async function onCninfoSearch(isAuto = false) {
  const q = cnQuery.value.trim()
  if (!q) return
  clearTimeout(cnSearchTimer)
  const seq = ++cnSearchSeq
  if (!isAuto) {
    error.value = ''
    notice.value = ''
    cnAnns.value = []
    selectedStock.value = null
  }
  cnSearching.value = true
  try {
    const res = await searchCninfo(q)
    if (!alive || seq !== cnSearchSeq) return
    cnStocks.value = res
    if (!isAuto && !cnStocks.value.length) {
      error.value = '未找到匹配的 A 股上市公司，可换简称、拼音、俗称或行业词再试'
    } else if (!isAuto && cnStocks.value.length === 1) {
      await onSelectStock(cnStocks.value[0])
    }
  } catch (e) {
    if (alive && !isAuto && seq === cnSearchSeq) error.value = e.message
  } finally {
    if (alive && seq === cnSearchSeq) cnSearching.value = false
  }
}

async function onSelectStock(stock) {
  const seq = ++cnAnnSeq
  error.value = ''
  selectedStock.value = stock
  cnLoadingAnns.value = true
  cnAnns.value = []
  pickedAnns.value = []
  try {
    const anns = await listCninfoAnnouncements(stock.code, stock.org_id, 5)
    if (!alive || seq !== cnAnnSeq) return
    cnAnns.value = anns
    // 默认勾选尚未导入的近 3 年年报，避免重复抓取
    pickedAnns.value = cnAnns.value
      .slice(0, 3)
      .filter((a) => !isAlreadyImported(a.code, a.year))
      .map((a) => a.announcement_id)
    if (!cnAnns.value.length) {
      error.value = `未查到 ${stock.name} 的正式年度报告公告`
    }
  } catch (e) {
    if (alive && seq === cnAnnSeq) error.value = e.message
  } finally {
    if (alive && seq === cnAnnSeq) cnLoadingAnns.value = false
  }
}

function onSecQueryInput() {
  clearTimeout(secSearchTimer)
  const q = secQuery.value.trim()
  if (!q) {
    secSearchSeq += 1
    secSearching.value = false
    secStocks.value = []
    return
  }
  secSearchTimer = setTimeout(() => {
    onSecSearch(true)
  }, 300)
}

function quickSecSearch(kw) {
  secQuery.value = kw
  onSecSearch(false)
}

async function onSecSearch(isAuto = false) {
  const q = secQuery.value.trim()
  if (!q) return
  clearTimeout(secSearchTimer)
  const seq = ++secSearchSeq
  if (!isAuto) {
    error.value = ''
    notice.value = ''
    secFilings.value = []
    selectedSecStock.value = null
  }
  secSearching.value = true
  try {
    const res = await searchSec(q)
    if (!alive || seq !== secSearchSeq) return
    secStocks.value = res
    if (!isAuto && !secStocks.value.length) {
      error.value = '未找到匹配的 SEC 上市公司，请尝试美股代码（如 AAPL / NVDA）或中文俗称'
    } else if (!isAuto && secStocks.value.length === 1) {
      await onSelectSecStock(secStocks.value[0])
    }
  } catch (e) {
    if (alive && !isAuto && seq === secSearchSeq) error.value = e.message
  } finally {
    if (alive && seq === secSearchSeq) secSearching.value = false
  }
}

async function onSelectSecStock(stock) {
  const seq = ++secFilingSeq
  error.value = ''
  selectedSecStock.value = stock
  secLoadingFilings.value = true
  secFilings.value = []
  pickedSecFilings.value = []
  try {
    const filings = await listSecFilings(stock.cik, stock.ticker, stock.name, 5)
    if (!alive || seq !== secFilingSeq) return
    secFilings.value = filings
    pickedSecFilings.value = secFilings.value
      .filter((f) => !isAlreadyImported(f.ticker, f.year))
      .slice(0, 3)
      .map((f) => f.accession)
    if (!secFilings.value.length) {
      error.value = '未查询到该公司的 10-K / 20-F 正式年度报告'
    }
  } catch (e) {
    if (alive && seq === secFilingSeq) error.value = e.message
  } finally {
    if (alive && seq === secFilingSeq) secLoadingFilings.value = false
  }
}

async function onSecFetch() {
  const chosen = secFilings.value.filter((f) => pickedSecFilings.value.includes(f.accession))
  if (!chosen.length) return
  error.value = ''
  notice.value = ''
  secFetching.value = true
  try {
    const created = await fetchSecReports(chosen)
    notice.value = `已接入 ${created.length} 份 SEC 英文年报（XBRL 官方数据 + 10-K 正文），正在生成中文智能分析报告…`
    secFilings.value = []
    pickedSecFilings.value = []
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    secFetching.value = false
  }
}

async function onCninfoFetch() {
  const chosen = cnAnns.value.filter((a) => pickedAnns.value.includes(a.announcement_id))
  if (!chosen.length) return
  error.value = ''
  notice.value = ''
  cnFetching.value = true
  try {
    const items = chosen.map((a) => ({
      code: a.code,
      company_name: a.company_name || (selectedStock.value?.code === a.code ? selectedStock.value?.name : ''),
      year: a.year,
      title: a.title,
      adjunct_url: a.adjunct_url,
    }))
    const created = await fetchCninfoReports(items)
    pickedAnns.value = []
    notice.value = `已从巨潮资讯网成功获取 ${created.length} 份年报并进入后台解析队列！`
    await load()
  } catch (e) {
    error.value = e.message
  } finally {
    cnFetching.value = false
  }
}

function clearPollTimer() {
  if (timer) {
    clearTimeout(timer)
    timer = null
  }
}

const homeRetailCards = computed(() => {
  const rankOrder = { green: 0, yellow: 1, red: 2 }
  return homeDashCompanies.value
    .map((c) => ({ ...c, _dec: evaluateRetailDecision(c) }))
    .sort((a, b) => rankOrder[a._dec.tier] - rankOrder[b._dec.tier] || b._dec.overall - a._dec.overall)
})

const homeRetailSummary = computed(() => {
  const list = homeRetailCards.value
  return {
    green: list.filter((x) => x._dec.tier === 'green').length,
    yellow: list.filter((x) => x._dec.tier === 'yellow').length,
    red: list.filter((x) => x._dec.tier === 'red').length,
  }
})

const homeInvestorCards = computed(() =>
  homeDashCompanies.value
    .map((c) => ({ ...c, _inv: evaluateInvestorDecision(c) }))
    .sort((a, b) => b._inv.fit - a._inv.fit)
)

const homeRiskCards = computed(() => {
  const tierOrder = { high: 0, medium: 1, safe: 2 }
  return homeDashCompanies.value
    .map((c) => ({ ...c, _rk: evaluateRiskDecision(c) }))
    .sort((a, b) => tierOrder[a._rk.riskTier] - tierOrder[b._rk.riskTier] || (b.high_risk_count || 0) - (a.high_risk_count || 0))
})

async function loadHomePersonaData() {
  if (isPro.value) return
  try {
    const d = await getDashboard()
    if (alive) homeDashCompanies.value = d?.companies || []
  } catch {
    // 忽略首页决策板附加拉取异常
  }
}

watch(appViewMode, (m) => {
  if (m !== 'pro') {
    loadHomePersonaData()
  } else {
    homeDashCompanies.value = []
  }
})

async function load() {
  const seq = ++loadSeq
  clearPollTimer()
  try {
    const reqs = [listReports(), getReportStats()]
    if (!isPro.value) reqs.push(getDashboard().catch(() => null))
    const [list, st, dashRes] = await Promise.all(reqs)
    if (!alive || seq !== loadSeq) return
    reports.value = list
    stats.value = st
    if (dashRes?.companies) homeDashCompanies.value = dashRes.companies
    // 清理已不存在的选中项
    const validIds = new Set(list.map((r) => r.id))
    selectedIds.value = selectedIds.value.filter((id) => validIds.has(id))
    const busy = reports.value.some((r) => r.status === 'pending' || r.status === 'processing')
    if (busy && alive) {
      timer = setTimeout(load, 2500)
    }
  } catch (e) {
    if (alive && seq === loadSeq) error.value = e.message
  } finally {
    if (alive && seq === loadSeq) initialLoading.value = false
  }
}

const MAX_PDF_BYTES = 50 * 1024 * 1024

async function handleFiles(fileList) {
  if (uploading.value) return
  error.value = ''
  const files = Array.from(fileList || []).filter((f) => f.name.toLowerCase().endsWith('.pdf'))
  if (!files.length) {
    error.value = '请选择 PDF 格式的财报文件'
    return
  }
  const oversized = files.find((f) => f.size > MAX_PDF_BYTES)
  if (oversized) {
    error.value = `文件「${oversized.name}」超过 50MB 上限，请压缩后再上传`
    return
  }
  uploading.value = true
  let uploadedAny = false
  try {
    for (const file of files) {
      uploadName.value = file.name
      uploadPct.value = 0
      await uploadReport(file, (pct) => {
        uploadPct.value = pct
      })
      uploadedAny = true
    }
  } catch (e) {
    error.value = e.message
  } finally {
    uploading.value = false
    if (fileInput.value) fileInput.value.value = ''
    if (uploadedAny) await load()
  }
}

function onFileSelect(e) {
  handleFiles(e.target.files)
}

function onDrop(e) {
  dragging.value = false
  if (uploading.value) return
  handleFiles(e.dataTransfer.files)
}

async function onReprocess(id) {
  error.value = ''
  try {
    await reprocessReport(id)
    await load()
  } catch (e) {
    error.value = e.message
  }
}

async function onDelete(id) {
  if (!confirm('确定删除这份财报及分析结果吗？')) return
  error.value = ''
  try {
    await deleteReport(id)
    await load()
  } catch (e) {
    error.value = e.message
  }
}

onMounted(() => {
  alive = true
  load()
  const fetchCode = String(route.query.fetch || '').trim()
  if (fetchCode) {
    if (/^[A-Za-z]/.test(fetchCode)) {
      importMode.value = 'sec'
      secQuery.value = fetchCode
      onSecSearch(false)
    } else {
      importMode.value = 'cninfo'
      cnQuery.value = fetchCode
      onCninfoSearch(false)
    }
  }
})
onBeforeUnmount(() => {
  alive = false
  clearPollTimer()
  clearTimeout(cnSearchTimer)
  clearTimeout(secSearchTimer)
})
</script>

<style scoped>
.cn-input {
  flex: 1;
  min-width: 240px;
  height: 40px;
  padding: 0 14px;
  border: 1px solid var(--border-strong);
  border-radius: 10px;
  font-size: 13.5px;
}
.search-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
}
.search-clear-btn {
  position: absolute;
  right: 7px;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 50%;
  background: rgba(15, 23, 42, 0.08);
  color: var(--muted);
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.search-clear-btn:hover {
  background: rgba(15, 23, 42, 0.16);
  color: var(--text);
}
.fuzzy-chip {
  border: 1px solid var(--border);
  background: var(--surface-subtle);
  color: var(--muted);
  border-radius: 999px;
  padding: 3px 11px;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.16s var(--ease);
}
.fuzzy-chip:hover {
  border-color: var(--border-strong);
  color: var(--text);
  background: var(--surface);
}
.match-hint-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.06);
  color: var(--muted);
  margin-left: 4px;
}
.match-hint-active {
  background: rgba(255, 255, 255, 0.18);
  color: #fff;
}
.cn-anns-box {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
}
.ann-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 9px;
  font-size: 13px;
  cursor: pointer;
  transition: border-color 0.15s var(--ease);
}
.ann-row:hover {
  border-color: var(--border-strong);
}
.dropzone {
  border: 1.5px dashed rgba(15, 23, 42, 0.18);
  border-radius: 14px;
  padding: 38px 20px;
  text-align: center;
  cursor: pointer;
  transition: all 0.18s var(--ease);
  background: var(--surface-subtle);
}
.dropzone-icon {
  width: 44px;
  height: 44px;
  margin: 0 auto 12px;
  border-radius: 11px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
}
.dropzone:hover,
.dropzone.active {
  border-color: var(--ink);
  background: #ffffff;
}
.progress-bar {
  max-width: 320px;
  height: 5px;
  background: rgba(15, 23, 42, 0.08);
  border-radius: 999px;
  margin: 12px auto 0;
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  background: var(--ink);
  transition: width 0.2s;
}
.search-input,
.sort-select {
  height: 34px;
  padding: 0 11px;
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  font-size: 13px;
  background: var(--surface);
}
.search-input {
  width: 210px;
}
.company-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 16px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border);
}
.company-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-secondary);
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.15s var(--ease);
}
.company-chip:hover {
  border-color: var(--border-strong);
  color: var(--text);
}
.company-chip.active {
  background: var(--ink);
  border-color: var(--ink);
  color: #ffffff;
  font-weight: 500;
}
.company-chip.active .muted {
  color: rgba(255, 255, 255, 0.72);
}
.company-chip.active .chip-count {
  background: rgba(255, 255, 255, 0.18);
  color: #ffffff;
}
.chip-count {
  background: rgba(15, 23, 42, 0.06);
  padding: 0 6px;
  border-radius: 999px;
  font-size: 11px;
}
.batch-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 15px;
  margin-bottom: 16px;
  border-radius: 11px;
  background: var(--surface-subtle);
  border: 1px solid var(--border-strong);
  font-size: 13px;
}
.group-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.company-group {
  border: 1px solid var(--border);
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface);
}
.group-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 16px;
  background: var(--surface-subtle);
  border-bottom: 1px solid var(--border);
}
.collapse-btn {
  border: none;
  background: transparent;
  cursor: pointer;
  font-size: 14px;
  color: var(--muted);
  padding: 0 4px;
}
.row-selected {
  background: #f0f7ff;
}
.pagination-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  font-size: 13px;
}
.m-group-cards {
  padding: 10px;
  background: #f8fafc;
}
.m-report-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.m-card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.m-card-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  cursor: pointer;
}
.m-card-file {
  font-size: 12.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.m-card-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  color: var(--muted);
}
.m-card-actions {
  display: flex;
  gap: 8px;
  padding-top: 4px;
}
.home-persona-card {
  border-width: 1px;
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
}
.home-persona-retail {
  border-color: rgba(5, 150, 105, 0.24);
}
.home-persona-investor {
  border-color: rgba(29, 78, 216, 0.22);
}
.home-persona-risk {
  border-color: rgba(185, 28, 28, 0.22);
}
.hp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}
.hp-card {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 15px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.hp-tier-green {
  border-left: 3px solid #059669;
}
.hp-tier-yellow {
  border-left: 3px solid #d97706;
}
.hp-tier-red,
.hp-risk-high {
  border-left: 3px solid #dc2626;
}
.hp-risk-medium {
  border-left: 3px solid #d97706;
}
.hp-risk-safe {
  border-left: 3px solid #059669;
}
.hp-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}
.hp-rank {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  color: var(--primary);
  margin-right: 5px;
}
.hp-name {
  font-size: 14.5px;
  color: var(--text);
}
.hp-code {
  margin-left: 5px;
  font-size: 11.5px;
  color: var(--muted);
}
.hp-action {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}
.hp-bullets {
  margin: 0;
  padding-left: 16px;
  font-size: 12.2px;
  line-height: 1.55;
  color: var(--text-secondary);
}
.hp-foot {
  margin-top: auto;
  padding-top: 6px;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.hp-foot-bar {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--border);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
@media (max-width: 768px) {
  .search-wrap,
  .cn-input,
  .search-input,
  .sort-select {
    width: 100%;
    min-width: 0;
  }
  .ann-row {
    flex-wrap: wrap;
  }
  .group-header {
    align-items: flex-start;
  }
  .pagination-bar {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
