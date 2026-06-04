#!/usr/bin/env python3
"""
生成可转债全量统计 HTML 报告 v5
用法: python gen_html_report.py <csv_file> [output.html]
"""
import sys, os, pandas as pd, datetime

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>A股可转债每日统计 __DATE__</title>
<style>
  * { box-sizing: border-box; margin:0; padding:0; }
  body {
    font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
    background: #f5f7fa; color: #333; font-size: 13px;
  }
  .header {
    background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
    color: white; padding: 24px 32px;
    display: flex; align-items: center; justify-content: space-between;
  }
  .header h1 { font-size: 22px; font-weight: 600; letter-spacing: 1px; }
  .header .date { font-size: 15px; opacity: 0.8; margin-top: 4px; }
  .stats-bar {
    display: flex; gap: 16px; padding: 16px 32px; background: white;
    border-bottom: 1px solid #e8ecf0; flex-wrap: wrap; align-items: center;
  }
  .stat-item {
    display: flex; flex-direction: column; align-items: center;
    padding: 8px 20px; background: #f8fafc; border-radius: 8px;
    border: 1px solid #e2e8f0; min-width: 90px; cursor: default;
  }
  .stat-item .num { font-size: 22px; font-weight: 700; color: #1a56db; }
  .stat-item .label { font-size: 11px; color: #6b7280; margin-top: 2px; }
  .stat-item.warn .num { color: #e3a008; }
  .stat-item.danger .num { color: #e02424; }
  .stat-item.green .num { color: #059669; }
  .filter-bar {
    padding: 12px 32px; background: white; border-bottom: 1px solid #e8ecf0;
    display: flex; align-items: center; gap: 16px; flex-wrap: wrap;
    position: sticky; top: 0; z-index: 20; background: white;
  }
  .table-wrap {
    max-height: calc(100vh - 320px); overflow-y: auto;
    border-radius: 10px; box-shadow: 0 1px 4px rgba(0,0,0,0.08);
  }
  .btn-golden {
    padding: 7px 16px; background: linear-gradient(135deg, #1a1a2e, #0f3460);
    color: white; border: none; border-radius: 8px; cursor: pointer;
    font-size: 13px; font-weight: 600; transition: opacity 0.15s, transform 0.1s;
  }
  .btn-golden:hover { opacity: 0.85; transform: translateY(-1px); }
  .btn-golden.active { background: linear-gradient(135deg, #059669, #047857); }
  .filter-group { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #4b5563; }
  .filter-group label { font-weight: 500; min-width: 60px; }
  .filter-group input[type="text"] {
    padding: 5px 10px; border: 1px solid #d1d5db; border-radius: 6px;
    font-size: 12px; outline: none; width: 180px; transition: border-color 0.15s;
  }
  .filter-group input[type="text"]:focus { border-color: #1a56db; box-shadow: 0 0 0 2px rgba(26,86,219,0.1); }
  .filter-group input[type="number"] {
    padding: 5px 8px; border: 1px solid #d1d5db; border-radius: 6px;
    font-size: 12px; outline: none; width: 80px; transition: border-color 0.15s;
  }
  .filter-group input[type="number"]:focus { border-color: #1a56db; box-shadow: 0 0 0 2px rgba(26,86,219,0.1); }
  .filter-sep { width: 1px; height: 24px; background: #e5e7eb; }
  .match-count { font-size: 12px; color: #6b7280; margin-left: auto; }
  .btn-reset {
    padding: 5px 12px; background: #f3f4f6; border: 1px solid #d1d5db;
    border-radius: 6px; cursor: pointer; font-size: 12px; color: #374151; transition: background 0.15s;
  }
  .btn-reset:hover { background: #e5e7eb; }
  .container { padding: 16px 32px; }
  .legend {
    display: flex; gap: 20px; flex-wrap: wrap; margin-bottom: 12px;
    padding: 10px 16px; background: #fffbeb; border-radius: 6px; border: 1px solid #fde68a; font-size: 12px;
  }
  .legend-item { display: flex; align-items: center; gap: 6px; }
  table {
    width: 100%; border-collapse: collapse; background: white;
  }
  thead th {
    position: sticky; top: 0; z-index: 10;
    padding: 11px 10px; text-align: left; font-weight: 600; font-size: 12px;
    white-space: nowrap; letter-spacing: 0.3px; cursor: pointer; user-select: none;
    background: #1e3a5f; color: white;
  }
  thead th:hover { background: #2a4f7a; }
  thead th.sort-asc::after { content: " ▲"; font-size: 10px; opacity: 0.8; }
  thead th.sort-desc::after { content: " ▼"; font-size: 10px; opacity: 0.8; }
  tbody tr { border-bottom: 1px solid #f0f2f5; transition: background 0.15s; }
  tbody tr:hover { background: #f0f7ff; }
  tbody tr:nth-child(even) { background: #fafbfc; }
  tbody tr:nth-child(even):hover { background: #f0f7ff; }
  td { padding: 8px 10px; white-space: nowrap; }
  .rank { color: #9ca3af; font-size: 12px; width: 30px; }
  .code { font-family: monospace; font-size: 12px; color: #4b5563; }
  .name { font-weight: 500; }
  .amt { font-family: monospace; color: #374151; }
  .chg-up { color: #dc2626; font-weight: 700; }
  .chg-down { color: #059669; font-weight: 700; }
  .prem-high { color: #d97706; font-weight: 600; }
  .prem-neg { color: #059669; font-weight: 600; }
  .scale-small { color: #d97706; font-weight: 600; }
  .scale-border { color: #b45309; font-weight: 500; }
  .ma-ok { color: #059669; font-weight: 500; }
  .ma-bad { color: #dc2626; font-weight: 500; }
  .ma-detail { font-size: 11px; color: #6b7280; max-width: 220px; white-space: normal; line-height: 1.4; }
  .tags { display: flex; gap: 4px; flex-wrap: wrap; min-width: 80px; }
  .tag-redeem {
    display: inline-block; padding: 2px 7px; background: #fee2e2; color: #dc2626;
    border-radius: 4px; font-size: 11px; font-weight: 700; white-space: nowrap;
  }
  .tag-small {
    display: inline-block; padding: 2px 7px; background: #fff7ed; color: #c2410c;
    border-radius: 4px; font-size: 11px; font-weight: 600; white-space: nowrap;
  }
  a.stock-link, a.cb-link, a.ma-link {
    color: inherit; text-decoration: none; border-bottom: 1px dashed rgba(0,0,0,0.2);
    transition: color 0.15s, border-color 0.15s;
  }
  a.stock-link:hover, a.cb-link:hover { color: #1a56db; border-bottom-color: #1a56db; }
  a.ma-link { color: #6b7280; font-size: 11px; border-bottom: 1px dashed rgba(107,114,128,0.4); }
  a.ma-link:hover { color: #0369a1; border-bottom-color: #0369a1; }
  .link-icon { font-size: 10px; opacity: 0.5; vertical-align: super; }
  .footer { text-align: center; padding: 20px; font-size: 12px; color: #9ca3af; }
  @media (max-width: 768px) {
    .header { padding: 16px; } .container { padding: 8px; }
    .stats-bar, .filter-bar { padding: 10px; }
  }
  tr.filtered-out { display: none !important; }
  tr.golden-hidden { display: none !important; }
</style>
</head>
<body>

<div class="header">
  <div>
    <h1>📊 A股可转债每日统计</h1>
    <div class="date">数据日期：__DATE__</div>
  </div>
  <div style="font-size:12px; opacity:0.6; text-align:right;">
    __SUBTITLE__
  </div>
</div>

<div class="stats-bar">
  __STATS__
</div>

__FILTER_BAR__

<div class="container">
  <div class="legend">
    <span class="legend-item"><span class="tag-redeem">⚡强赎</span> 已公告强制赎回</span>
    <span class="legend-item" style="color:#059669;font-weight:600;">📊 金债 = 剩余规模≤6亿 &amp; 溢价率&lt;35% &amp; 正股未破均线</span>
    <span class="legend-item"><span style="color:#dc2626;font-weight:700">+涨红</span>/<span style="color:#059669;font-weight:700">-跌绿</span> 今日涨跌幅</span>
    <span class="legend-item"><span style="color:#d97706;font-weight:600">溢价率橙色</span> &gt; 20%</span>
    <span class="legend-item"><span class="ma-ok">✓ 未破均线</span> 正股 &gt; MA5/10/20</span>
    <span class="legend-item" style="color:#6b7280;">📎 均线详情可点击 → 日K图</span>
  </div>
  <div class="table-wrap">
  <table id="mainTable">
    <thead><tr>
      <th onclick="sortTable(0)">#</th>
      <th onclick="sortTable(1)">转债代码</th>
      <th onclick="sortTable(2)">转债名称</th>
      <th onclick="sortTable(3)">最新价</th>
      <th onclick="sortTable(4)">今日涨幅</th>
      <th onclick="sortTable(5)">溢价率</th>
      <th onclick="sortTable(6)">规模(亿)</th>
      <th onclick="sortTable(7)">成交额(亿)</th>
      <th onclick="sortTable(8)">正股代码</th>
      <th onclick="sortTable(9)">正股名称</th>
      <th onclick="sortTable(10)">均线状态</th>
      <th>均线详情 ↗</th>
      <th>特殊标注</th>
    </tr></thead>
    <tbody id="tableBody">__ROWS__</tbody>
  </table>
</div>
</div>

<div class="footer">
  数据来源：akshare / 集思录 · 均线详情点击可跳转东方财富查看日K图 · 仅供参考，不构成投资建议<br>
  生成时间：__GEN_TIME__
</div>

<script>
let goldenMode = false;
function applyFilters() {
  const search = (document.getElementById('searchInput').value || '').toLowerCase().trim();
  const chgMin = parseFloat(document.getElementById('chgMin').value);
  const chgMax = parseFloat(document.getElementById('chgMax').value);
  const amtMin = parseFloat(document.getElementById('amtMin').value) || 0;
  const amtMax = parseFloat(document.getElementById('amtMax').value);
  const rows = document.querySelectorAll('#tableBody tr');
  let matchCount = 0;
  rows.forEach(row => {
    const text = row.innerText.toLowerCase();
    const chg = parseFloat(row.dataset.chg) || 0;
    const amt = parseFloat(row.dataset.amt) || 0;
    const isGolden = row.dataset.golden === 'true';
    const matchSearch = !search || text.includes(search);
    const matchChgMin = isNaN(chgMin) || chg >= chgMin;
    const matchChgMax = isNaN(chgMax) || chg <= chgMax;
    const matchAmtMin = isNaN(amtMin) || amt >= amtMin;
    const matchAmtMax = isNaN(amtMax) || amt <= amtMax;
    const matchGolden = !goldenMode || isGolden;
    const show = matchSearch && matchChgMin && matchChgMax && matchAmtMin && matchAmtMax && matchGolden;
    row.classList.toggle('filtered-out', !show);
    if (goldenMode) row.classList.toggle('golden-hidden', !isGolden);
    if (show) matchCount++;
  });
  const countEl = document.getElementById('matchCount');
  const totalRows = rows.length;
  countEl.textContent = matchCount < totalRows ? '显示 ' + matchCount + ' / ' + totalRows + ' 条' : '共 ' + totalRows + ' 条';
}
function toggleGolden() {
  goldenMode = !goldenMode;
  const btn = document.getElementById('btnGolden');
  if (goldenMode) { btn.classList.add('active'); btn.textContent = '📋 显示全部'; }
  else { btn.classList.remove('active'); btn.textContent = '📊 金债筛选'; }
  applyFilters();
}
function resetFilters() {
  document.getElementById('searchInput').value = '';
  document.getElementById('chgMin').value = document.getElementById('chgMin').defaultValue;
  document.getElementById('chgMax').value = document.getElementById('chgMax').defaultValue;
  document.getElementById('amtMin').value = '0';
  document.getElementById('amtMax').value = document.getElementById('amtMax').defaultValue;
  goldenMode = false;
  const btn = document.getElementById('btnGolden');
  if (btn) { btn.classList.remove('active'); btn.textContent = '📊 金债筛选'; }
  applyFilters();
}
let sortDir = {};
function sortTable(colIdx) {
  const tbody = document.getElementById('tableBody');
  const rows = Array.from(tbody.querySelectorAll('tr'));
  const ths = document.querySelectorAll('#mainTable thead th');
  const dir = sortDir[colIdx] === 'asc' ? 'desc' : 'asc';
  sortDir[colIdx] = dir;
  ths.forEach(th => th.classList.remove('sort-asc', 'sort-desc'));
  ths[colIdx].classList.add(dir === 'asc' ? 'sort-asc' : 'sort-desc');
  rows.sort((a, b) => {
    const aText = a.cells[colIdx]?.innerText.replace(/[,%⚡⬇↗+]/g, '').trim() || '';
    const bText = b.cells[colIdx]?.innerText.replace(/[,%⚡⬇↗+]/g, '').trim() || '';
    const aNum = parseFloat(aText);
    const bNum = parseFloat(bText);
    let cmp;
    if (!isNaN(aNum) && !isNaN(bNum)) { cmp = aNum - bNum; }
    else { cmp = aText.localeCompare(bText, 'zh-CN'); }
    return dir === 'asc' ? cmp : -cmp;
  });
  rows.forEach(row => tbody.appendChild(row));
}
applyFilters();
</script>
</body>
</html>"""

def make_stock_link(code, name):
    code = str(code).strip().zfill(6)
    name = str(name).strip()
    if not code or code == "000000": return name
    market = "sh" if code.startswith("6") else "sz"
    return '<a href="https://quote.eastmoney.com/{}{}.html" target="_blank" class="stock-link">{} <span class="link-icon">↗</span></a>'.format(market, code, name)

def make_cb_link(code, name):
    code = str(code).strip().zfill(6)
    name = str(name).strip()
    if not code or code == "000000": return name
    prefix = "sh" if code.startswith("11") else "sz"
    return '<a href="https://quote.eastmoney.com/{}{}.html" target="_blank" class="cb-link">{}</a>'.format(prefix, code, name)

def make_ma_html(ma_str, stock_code):
    detail = str(ma_str).strip()
    if not detail or detail.lower() in ("nan", "none", "-", ""): return "-"
    code = str(stock_code).strip().zfill(6)
    if not code or code == "000000": return detail
    market = "sh" if code.startswith("6") else "sz"
    return '<a href="https://quote.eastmoney.com/{}{}.html" target="_blank" class="ma-link" title="点击查看{}日K图">{} <span class="link-icon">↗</span></a>'.format(market, code, code, detail)

def fmt_chg(v):
    try:
        v = float(v)
        if abs(v) < 0.001: return "0.00%", "", 0.0
        cls = "chg-up" if v > 0 else "chg-down"
        return "{}+{}%".format("" if v > 0 else "", round(v, 2)), cls, v
    except: return "-", "", 0.0

def gen(html_path, csv_path, output_path):
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    is_full = "是否金债" in df.columns

    total = len(df)

    # ── 先查找列名 ──
    # 成交额列
    amt_col, amt_unit = None, "亿"
    for c in ["成交额(亿)"]:
        if c in df.columns: amt_col, amt_unit = c, "亿"; break
    if not amt_col:
        for c in ["成交额(万)", "成交额万"]:
            if c in df.columns: amt_col, amt_unit = c, "万"; break

    # 涨幅列
    chg_col = None
    for c in ["今日涨幅(%)", "涨幅(%)", "涨幅"]:
        if c in df.columns: chg_col = c; break

    # 规模列
    scale_col = None
    for c in ["规模(亿)", "剩余规模(亿)", "发行规模(亿)"]:
        if c in df.columns: scale_col = c; break

    # ── 统计计算 ──
    if is_full:
        golden_count = int((df["是否金债"] == "是").sum())
        rc = int(df["金债说明"].astype(str).str.contains("强赎", na=False).sum()) if "金债说明" in df.columns else 0
        # 统计低规模（规模≤6亿的总数，含金债和非金债）
        sc = 0
        if scale_col:
            try:
                sc = int((pd.to_numeric(df[scale_col], errors="coerce").fillna(999) <= 6).sum())
            except: sc = 0
    else:
        rc = int(df["特殊标注"].astype(str).str.contains("强赎", na=False).sum()) if "特殊标注" in df.columns else 0
        sc = 0
        golden_count = total

    total_amt = 0.0
    if amt_col:
        raw = pd.to_numeric(df[amt_col], errors="coerce").fillna(0).sum()
        if amt_unit == "万": raw /= 10000
        total_amt_str = "{:.2f}亿".format(raw)
    else: total_amt_str = ""

    # 解析日期
    bname = os.path.basename(csv_path)
    parts = bname.replace("cb_stats_", "").replace(".csv", "")
    if len(parts) == 8: date_str = "{}-{}-{}".format(parts[:4], parts[4:6], parts[6:])
    else: date_str = datetime.datetime.now().strftime("%Y-%m-%d")

    # 生成统计栏
    stats = '<div class="stat-item"><span class="num">{}</span><span class="label">全部可转债</span></div>'.format(total)
    stats += '<div class="stat-item danger"><span class="num">{}</span><span class="label">⚡强赎公告</span></div>'.format(rc)
    stats += '<div class="stat-item warn"><span class="num">{}</span><span class="label">⬇规模&lt;6亿</span></div>'.format(sc)
    if total_amt_str:
        stats += '<div class="stat-item green"><span class="num" style="font-size:18px;">{}</span><span class="label">合计成交额</span></div>'.format(total_amt_str)
    if is_full:
        stats += '<div class="stat-item" id="goldenStat" style="cursor:pointer" onclick="toggleGolden()"><span class="num" id="goldenCount">{}</span><span class="label">📊金债（规模≤6亿+溢价<35%+未破均线）</span></div>'.format(golden_count)

    # 生成筛选栏
    chg_vals = []
    amt_vals = []
    for _, row in df.iterrows():
        try: chg_vals.append(float(row.get(chg_col, 0) or 0))
        except: chg_vals.append(0)
        try:
            a = float(row.get(amt_col, 0) or 0)
            amt_vals.append(a if amt_unit == "亿" else a / 10000)
        except: amt_vals.append(0)
    chg_min, chg_max = min(chg_vals or [-25]), max(chg_vals or [25])
    amt_max_v = max(amt_vals or [100])

    if is_full:
        fb = '<div class="filter-bar">'
        fb += '<button class="btn-golden" id="btnGolden" onclick="toggleGolden()">📊 金债筛选</button>'
        fb += '<div class="filter-sep"></div>'
        fb += '<div class="filter-group"><label>🔍搜索</label><input type="text" id="searchInput" placeholder="转债名称/正股/代码..." oninput="applyFilters()"></div>'
        fb += '<div class="filter-sep"></div>'
        fb += '<div class="filter-group"><label>📈涨幅</label><input type="number" id="chgMin" placeholder="最小%" step="0.5" value="{:.1f}" oninput="applyFilters()"><span>~</span><input type="number" id="chgMax" placeholder="最大%" step="0.5" value="{:.1f}" oninput="applyFilters()"><span style="color:#888;font-size:11px;">%</span></div>'.format(chg_min, chg_max)
        fb += '<div class="filter-sep"></div>'
        fb += '<div class="filter-group"><label>💰成交额</label><input type="number" id="amtMin" placeholder="最小" step="0.1" value="0" oninput="applyFilters()"><span>~</span><input type="number" id="amtMax" placeholder="最大" step="0.1" value="{:.1f}" oninput="applyFilters()"><span style="color:#888;font-size:11px;">亿</span></div>'.format(amt_max_v)
        fb += '<button class="btn-reset" onclick="resetFilters()">重置</button>'
        fb += '<span class="match-count" id="matchCount"></span></div>'
    else:
        fb = '<div class="filter-bar">'
        fb += '<div class="filter-group"><label>🔍搜索</label><input type="text" id="searchInput" placeholder="转债名称/正股/代码..." oninput="applyFilters()"></div>'
        fb += '<div class="filter-sep"></div>'
        fb += '<div class="filter-group"><label>📈涨幅</label><input type="number" id="chgMin" placeholder="最小%" step="0.5" value="{:.1f}" oninput="applyFilters()"><span>~</span><input type="number" id="chgMax" placeholder="最大%" step="0.5" value="{:.1f}" oninput="applyFilters()"><span style="color:#888;font-size:11px;">%</span></div>'.format(chg_min, chg_max)
        fb += '<div class="filter-sep"></div>'
        fb += '<div class="filter-group"><label>💰成交额</label><input type="number" id="amtMin" placeholder="最小" step="0.1" value="0" oninput="applyFilters()"><span>~</span><input type="number" id="amtMax" placeholder="最大" step="0.1" value="{:.1f}" oninput="applyFilters()"><span style="color:#888;font-size:11px;">亿</span></div>'.format(amt_max_v)
        fb += '<button class="btn-reset" onclick="resetFilters()">重置</button>'
        fb += '<span class="match-count" id="matchCount"></span></div>'

    # 生成表格行
    rows_html = ""
    for i, row in df.iterrows():
        if is_full:
            note = str(row.get("金债说明", ""))
            rtag = '<span class="tag-redeem">⚡强赎</span>' if "强赎" in note else ""
            stag = ""
            gv = "true" if str(row.get("是否金债", "")) == "是" else "false"
        else:
            ts = str(row.get("特殊标注", ""))
            note = str(row.get("特殊标注", ""))
            rtag = '<span class="tag-redeem">⚡强赎</span>' if "强赎" in ts else ""
            stag = ""
            gv = "true"

        prem = float(row.get("溢价率(%)", 0) or 0)
        pcls = "prem-high" if prem > 20 else ("prem-neg" if prem < 0 else "")

        scale = 0.0
        if scale_col:
            try: scale = float(row.get(scale_col, 0) or 0)
            except: scale = 0.0
        sclss = "scale-small" if 0 < scale <= 5.5 else ("scale-border" if 5.5 < scale <= 6 else "")

        ms = str(row.get("均线状态", ""))
        if ms in ("", "nan", "None") or pd.isna(ms):
            md, mcls = "-", ""
        else:
            mcls = "ma-ok" if "未破" in ms else "ma-bad"
            md = ms

        av = 0.0
        if amt_col:
            try:
                raw = float(row.get(amt_col, 0) or 0)
                av = raw if amt_unit == "亿" else raw / 10000
            except: av = 0.0
        ah = "{:.4f}".format(av) if av else "-"

        ch, ccls, cf = fmt_chg(row.get(chg_col) if chg_col else None)

        sc = str(row.get("正股代码", "")).zfill(6)
        cc = str(row.get("转债代码", "")).zfill(6)
        mhtml = make_ma_html(str(row.get("均线详情", "")), sc)
        
        # 金债说明tooltip
        note_escaped = str(note).replace('"', '&quot;').replace('<', '&lt;').replace('>', '&gt;')

        rows_html += '<tr data-chg="{:.4f}" data-amt="{:.4f}" data-golden="{}" title="{}">'.format(cf, av, gv, note_escaped)
        rows_html += '<td class="rank">{}</td>'.format(i + 1)
        rows_html += '<td class="code">{}</td>'.format(make_cb_link(cc, str(row.get("转债名称", ""))))
        rows_html += '<td class="name">{}</td>'.format(make_cb_link(cc, str(row.get("转债名称", ""))))
        rows_html += '<td>{}</td>'.format(row.get("最新价", ""))
        rows_html += '<td class="{}">{}</td>'.format(ccls, ch)
        rows_html += '<td class="{}">{:.2f}%</td>'.format(pcls, prem)
        rows_html += '<td class="{}">{}</td>'.format(sclss, "{:.2f}".format(scale) if scale else "-")
        rows_html += '<td class="amt">{}</td>'.format(ah)
        rows_html += '<td class="code">{}</td>'.format(make_stock_link(sc, sc))
        rows_html += '<td>{}</td>'.format(make_stock_link(sc, str(row.get("正股名称", ""))))
        rows_html += '<td class="{}">{}</td>'.format(mcls, md)
        rows_html += '<td class="ma-detail">{}</td>'.format(mhtml)
        rows_html += '<td class="tags">{}{}</td>'.format(rtag, stag)
        rows_html += "</tr>\n"

    # 填充模板
    html = HTML_TEMPLATE
    html = html.replace("__DATE__", date_str)
    html = html.replace("__STATS__", stats)
    html = html.replace("__FILTER_BAR__", fb)
    html = html.replace("__ROWS__", rows_html)
    html = html.replace("__GEN_TIME__", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    subtitle = "全量数据 · 金债条件：剩余规模≤6亿 & 溢价率<35% & 正股未破均线" if is_full else "筛选结果"
    html = html.replace("__SUBTITLE__", subtitle)

    if not output_path:
        output_path = csv_path.replace(".csv", ".html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python gen_html_report.py <csv_file> [output.html]")
        sys.exit(1)
    result = gen(None, sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print("HTML 已生成:", result)
