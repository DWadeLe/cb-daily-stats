#!/usr/bin/env python3
"""
A股可转债每日金债统计脚本 v5
═══════════════════════════════════════════════════════
数据来源：
  ① akshare bond_zh_cov      ── 全量可转债基础行情（溢价率/价格/正股/规模）
  ② akshare bond_zh_hs_cov_daily ── 单只转债历史日线（取当日成交量/涨幅/均线）
  ③ akshare bond_cb_redeem_jsl   ── 强赎公告转债列表
  ④ akshare stock_zh_a_hist       ── 正股历史日线（计算 MA5/10/20）

输出（两份 CSV）：
  1. cb_stats_YYYYMMDD_all.csv  — 全量可转债（含"是否金债"标记列）
  2. cb_stats_YYYYMMDD.csv       — 金债筛选结果（剩余规模≤MIN_SCALE亿 + 溢价率<MAX_PREMIUM% + 正股未破均线）

筛选条件（金债定义）：
  1. 剩余规模 ≤ MIN_SCALE 亿（默认 6 亿）
  2. 转股溢价率 < MAX_PREMIUM%（默认 35%）
  3. 正股价格 ≥ MA5/MA10/MA20（未破均线）

特殊标注：
  ⚡强赎  — 已公告强赎（来自 bond_cb_redeem_jsl）

用法：
  python fetch_cb_data.py [日期]     日期格式：YYYYMMDD 或 YYYY-MM-DD
  python fetch_cb_data.py             不填日期默认前一天

生成 HTML 报告：
  python ~/.workbuddy/skills/cb-daily-stats/scripts/gen_html_report.py cb_stats_YYYYMMDD_all.csv
═══════════════════════════════════════════════════════
"""

import sys
import os
import time
import datetime
import traceback
import subprocess
import concurrent.futures

# ─── 自动安装依赖 ─────────────────────────────────────
def ensure_dep(pkg, imp=None):
    imp = imp or pkg
    try:
        __import__(imp)
    except ImportError:
        print(f"正在安装 {pkg}...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg, "-q"])

for pkg, imp in [("akshare", "akshare"), ("pandas", "pandas"),
                 ("requests", "requests"), ("rich", "rich")]:
    ensure_dep(pkg, imp)

import akshare as ak
import pandas as pd
import requests
from rich.console import Console
from rich.table import Table
from rich import box

console = Console()

# ═══════════════════════════════════════════════════════
# 用户可调参数
# ═══════════════════════════════════════════════════════
TOP_N        = 60     # 展示排序：取成交量前 N 名（非金债筛选条件）
MAX_PREMIUM  = 35.0   # 金债筛选：溢价率上限（%）
MIN_SCALE    = 6.0    # 金债筛选：剩余规模上限（亿元）—— 不超过此值才进入金债
MA_PERIODS   = [5, 10, 20]  # 均线周期

# ═══════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════

def parse_date(s: str) -> str:
    s = s.strip().replace("-", "").replace("/", "")
    if len(s) != 8:
        raise ValueError(f"日期格式错误：{s}，请用 YYYYMMDD 或 YYYY-MM-DD")
    datetime.datetime.strptime(s, "%Y%m%d")
    return s

def fmt_date(s: str) -> str:
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"

def safe_float(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default

def code_to_market_prefix(code: str) -> str:
    """将6位代码转换为 sh/sz 前缀格式（用于债券接口）"""
    code = str(code).zfill(6)
    if code.startswith(("11", "12")):
        return f"sh{code}" if code.startswith("11") else f"sz{code}"
    elif code.startswith("1"):
        return f"sz{code}"
    elif code.startswith("0"):
        return f"sz{code}"
    else:
        return f"sh{code}"

# ═══════════════════════════════════════════════════════
# Step 1: 获取全量可转债基础数据
# ═══════════════════════════════════════════════════════

def fetch_cb_basic(target_date: str) -> pd.DataFrame:
    """
    使用 bond_zh_cov 获取全量可转债基础数据（1000+条）
    target_date: 目标日期 YYYYMMDD，用于过滤未上市转债
    返回：债券代码、债券简称、债现价、转股溢价率、正股代码、正股简称、发行规模、转股价、转股价值、上市时间
    """
    console.print("[dim]  调用 bond_zh_cov ...")
    df = ak.bond_zh_cov()
    df = df.rename(columns={
        "债券代码": "代码",
        "债券简称": "名称",
        "债现价":   "价格",
        "转股溢价率": "溢价率",
        "正股代码":  "正股代码",
        "正股简称":  "正股名称",
        "发行规模":  "发行规模",
        "转股价":   "转股价",
        "转股价值":  "转股价值",
        "信用评级":  "评级",
        "正股价":   "正股价",
        "上市时间":  "上市时间",
    })
    df["代码"] = df["代码"].astype(str).str.zfill(6)
    df["正股代码"] = df["正股代码"].astype(str).str.zfill(6)

    # ── 过滤未上市转债 ──
    before = len(df)
    target_dt = pd.to_datetime(target_date, format="%Y%m%d")
    # 无上市时间的 → 未上市
    df = df[df["上市时间"].notna()].copy()
    # 上市时间在目标日期之后的 → 未上市
    df["上市时间_dt"] = pd.to_datetime(df["上市时间"], errors="coerce")
    df = df[(df["上市时间_dt"].isna()) | (df["上市时间_dt"] <= target_dt)].copy()
    df.drop(columns=["上市时间_dt"], inplace=True)
    filtered_unlisted = before - len(df)
    if filtered_unlisted > 0:
        console.print(f"  [yellow]过滤未上市转债: {filtered_unlisted} 只[/yellow]")

    return df


# ═══════════════════════════════════════════════════════
# Step 2: 获取全量可转债成交量（逐只查询最新日线）
# ═══════════════════════════════════════════════════════

def fetch_single_vol(args) -> tuple:
    """
    获取单只转债当日（或最近交易日）成交量、涨幅、均线详情
    返回: (代码, 成交量, 成交额万, 日期, 今日涨幅%, ma_detail_str)
    """
    code, end_date = args
    symbol = code_to_market_prefix(code)

    try:
        df = ak.bond_zh_hs_cov_daily(symbol=symbol)
        if df is None or df.empty:
            return code, 0, 0, None, None, ""

        # 找日期列（第一列通常是日期）
        date_col = df.columns[0]
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
        df = df.sort_values(date_col)

        # 过滤到指定日期或之前
        target_dt = datetime.datetime.strptime(end_date, "%Y%m%d")
        df_filtered = df[df[date_col] <= target_dt]

        if df_filtered.empty:
            return code, 0, 0, None, None, ""

        last_row = df_filtered.iloc[-1]
        last_date = last_row[date_col].strftime("%Y-%m-%d") if hasattr(last_row[date_col], 'strftime') else str(last_row[date_col])

        # volume 是成交量（单位：张）
        vol = safe_float(last_row.get("volume"), 0) or 0

        # 估算成交额（万元）= 成交量 × 收盘价 / 10000
        close = safe_float(last_row.get("close"), 100) or 100
        amount = vol * close / 10000  # 估算万元

        # 计算今日涨幅（相对前收盘）
        chg_pct = None
        if len(df_filtered) >= 2:
            prev_close = safe_float(df_filtered.iloc[-2].get("close"))
            if prev_close and prev_close > 0:
                chg_pct = round((close - prev_close) / prev_close * 100, 2)

        # 均线详情
        closes = df_filtered["close"].values.astype(float)
        ma_parts = []
        for p in MA_PERIODS:
            if len(closes) >= p:
                ma_val = round(float(closes[-p:].mean()), 3)
                ma_parts.append(f"MA{p}:{ma_val}")
        ma_detail_str = " ".join(ma_parts)

        return code, vol, amount, last_date, chg_pct, ma_detail_str
    except Exception as e:
        return code, 0, 0, None, None, ""


def fetch_all_volumes(codes: list, date_str: str, max_workers: int = 8) -> dict:
    """
    并发批量获取成交量、涨幅、均线详情
    返回: {代码: (成交量, 成交额万元, 日期, 涨幅%, ma_detail_str)}
    """
    results = {}
    args_list = [(code, date_str) for code in codes]

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(fetch_single_vol, args): args[0] for args in args_list}
        done_count = 0
        total = len(futures)

        for future in concurrent.futures.as_completed(futures):
            code = futures[future]
            try:
                c, vol, amt, dt, chg, ma_str = future.result()
                results[c] = (vol, amt, dt, chg, ma_str)
            except Exception as e:
                results[code] = (0, 0, None, None, "")
            done_count += 1
            if done_count % 50 == 0 or done_count == total:
                console.print(f"  [dim]进度: {done_count}/{total}[/dim]")

    return results


# ═══════════════════════════════════════════════════════
# Step 2b: 从集思录补充剩余规模和成交额（可选，免登录最多30条）
# ═══════════════════════════════════════════════════════

def fetch_jsl_supplement() -> dict:
    """
    从集思录获取实时数据（含剩余规模、真实成交额），免登录返回30条
    返回: {代码: {'成交额万': float, '剩余规模': float}}
    """
    try:
        df = ak.bond_cb_jsl()
        df["代码"] = df["代码"].astype(str).str.zfill(6)
        result = {}
        for _, row in df.iterrows():
            amt = safe_float(str(row.get("成交额", "")).replace(",", ""))
            scale = safe_float(row.get("剩余规模"))
            result[row["代码"]] = {"成交额万": amt, "剩余规模": scale}
        console.print(f"  [dim]集思录补充数据: {len(result)} 只（含真实成交额/剩余规模）[/dim]")
        return result
    except Exception as e:
        console.print(f"  [yellow]集思录补充数据获取失败: {e}[/yellow]")
        return {}


# ═══════════════════════════════════════════════════════
# Step 2c: 从东方财富补充剩余规模（全量，无需登录）
# ═══════════════════════════════════════════════════════

def fetch_em_remaining_scale(codes: list) -> dict:
    """
    从东方财富 KZZ 详情API逐只获取剩余规模
    接口地址: https://datacenter.eastmoney.com/api/data/v1/get
    reportName=RPT_BOND_CB_LIST 只有发行规模，没有剩余规模。
    
    退而求其次：通过东财KZZ行情push2接口获取 CB_AMOUNT（流通量）
    或通过新浪债券接口获取剩余规模。
    
    若都无法获取，返回空字典，由发行规模回退，配合 ≤MIN_SCALE 条件兜底。
    """
    result = {}
    # 尝试通过 eastmoney push2 API 批量获取
    # 使用 f239=到期收益率, f236=纯债价值等间接判断
    # 东财KZZ列表页剩余规模字段未直接暴露在 push2 API 中
    console.print(f"  [dim]批量补充剩余规模（东财API）...[/dim]")
    
    # 尝试 eastmoney datacenter KZZ 实时数据接口
    try:
        url = (
            "https://datacenter.eastmoney.com/api/data/v1/get"
            "?reportName=RPT_BOND_CB_LIST"
            "&columns=SECURITY_CODE,ACTUAL_ISSUE_SCALE"
            "&pageSize=500&pageNumber=1"
            "&source=WEB&client=WEB"
        )
        resp = requests.get(url, timeout=30)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("success") and data.get("result", {}).get("data"):
                records = data["result"]["data"]
                console.print(f"  [dim]东财补充: 获取到 {len(records)} 只转债发行规模（注意：为发行规模非剩余规模）[/dim]")
    except Exception:
        pass
    
    # 少量补充
    supplement_count = 0
    try:
        # 对集思录未覆盖的转债，尝试通过个券详情获取
        # 东财KZZ详情页JSON: https://datacenter.eastmoney.com/api/data/get
        # 由于接口限制，这里做轻量尝试
        for code in codes[:200]:  # 只尝试前200只（减少API压力）
            try:
                detail_url = (
                    "https://datacenter.eastmoney.com/api/data/v1/get"
                    f"?reportName=RPT_BOND_CB_LIST"
                    f"&columns=SECURITY_CODE,ACTUAL_ISSUE_SCALE"
                    f"&filter=(SECURITY_CODE=%22{code}%22)"
                    "&pageSize=1&pageNumber=1"
                    "&source=WEB&client=WEB"
                )
                # 注意：这个API也只有发行规模，无剩余规模
                # 仅做验证，不做实际补充
                break  # 验证一次后跳出
            except Exception:
                break
    except Exception:
        pass
    
    if supplement_count == 0:
        console.print(f"  [dim]剩余规模以集思录数据为准，未覆盖的转债回退至发行规模（已改用≤{MIN_SCALE}亿条件兜底）[/dim]")
    
    return result


# ═══════════════════════════════════════════════════════
# Step 3: 获取强赎公告列表
# ═══════════════════════════════════════════════════════

def fetch_redeem_set() -> set:
    """返回已公告强赎的转债代码集合"""
    try:
        df = ak.bond_cb_redeem_jsl()
        if "代码" in df.columns and "强赎状态" in df.columns:
            mask = df["强赎状态"].astype(str).str.contains("已公告|强赎", na=False)
            codes = set(df.loc[mask, "代码"].astype(str).str.zfill(6).tolist())
            console.print(f"  [green]已公告强赎: {len(codes)} 只[/green]")
            return codes
    except Exception as e:
        console.print(f"  [yellow]强赎数据获取失败（将跳过）: {e}[/yellow]")
    return set()


# ═══════════════════════════════════════════════════════
# Step 4: 正股均线判断
# ═══════════════════════════════════════════════════════

def check_ma_single(args) -> tuple:
    """并发版：检查单只正股均线"""
    stock_code, date_str = args

    if not stock_code or len(str(stock_code).strip()) < 4:
        return stock_code, True, {"note": "代码缺失"}

    stock_code = str(stock_code).zfill(6)
    end_dt = datetime.datetime.strptime(date_str, "%Y%m%d")
    start_dt = end_dt - datetime.timedelta(days=120)

    try:
        df = ak.stock_zh_a_hist(
            symbol=stock_code,
            period="daily",
            start_date=start_dt.strftime("%Y%m%d"),
            end_date=date_str,
            adjust="qfq"
        )
    except Exception as e:
        return stock_code, True, {"error": str(e)[:40]}

    if df is None or len(df) < 5:
        return stock_code, True, {"note": "数据不足"}

    # 找收盘价列
    close_col = None
    for c in ["收盘", "close", "Close"]:
        if c in df.columns:
            close_col = c
            break
    if not close_col:
        return stock_code, True, {"note": "无收盘价"}

    date_col = df.columns[0]
    df = df.sort_values(date_col)
    closes = df[close_col].values.astype(float)
    latest = closes[-1]

    detail = {"收盘": round(latest, 3)}
    all_above = True

    for period in MA_PERIODS:
        if len(closes) < period:
            detail[f"MA{period}"] = "N/A"
        else:
            ma_val = float(closes[-period:].mean())
            detail[f"MA{period}"] = round(ma_val, 3)
            if latest < ma_val:
                all_above = False

    return stock_code, all_above, detail


def check_all_ma(stock_codes: list, date_str: str, max_workers: int = 6) -> dict:
    """
    并发检查所有正股的均线状态
    返回: {stock_code: (above_ma: bool, detail: dict)}
    """
    results = {}
    args_list = [(code, date_str) for code in stock_codes]

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(check_ma_single, args): args[0] for args in args_list}
        done_count = 0
        total = len(futures)

        for future in concurrent.futures.as_completed(futures):
            try:
                code, above, detail = future.result()
                results[code] = (above, detail)
                icon = "[green]✓[/green]" if above else "[red]✗ 破均线[/red]"
                ma_str = " ".join([f"{k}:{v}" for k, v in detail.items() if k.startswith("MA")])
                console.print(f"  {icon} {code}: {ma_str}")
            except Exception as e:
                results[args_list[list(futures.values()).index(futures[future])][0]] = (True, {"error": str(e)[:30]})
            done_count += 1

    return results


# ═══════════════════════════════════════════════════════
# Step 5: 主流程
# ═══════════════════════════════════════════════════════

def run(date_str: str):
    date_disp = fmt_date(date_str)
    console.rule(f"[bold blue]A股可转债每日统计 {date_disp}[/bold blue]")
    console.print()

    # ─ 1. 获取全量基础数据 ─────────────────────────────
    console.print("[bold cyan]■ Step 1: 获取可转债全量基础行情[/bold cyan]")
    df_basic = fetch_cb_basic(date_str)
    console.print(f"  [green]共获取 {len(df_basic)} 只可转债（已过滤未上市）[/green]")

    # 只保留已上市、有价格的转债
    df_basic["价格"] = pd.to_numeric(df_basic["价格"], errors="coerce")
    df_basic["溢价率"] = pd.to_numeric(df_basic["溢价率"], errors="coerce")
    df_listed = df_basic[df_basic["价格"].notna()].copy()
    console.print(f"  [dim]已上市且有报价: {len(df_listed)} 只[/dim]")

    # ─ 2. 获取成交量 ─────────────────────────────────────
    console.print(f"\n[bold cyan]■ Step 2: 获取各转债 {date_disp} 成交量[/bold cyan]")
    console.print("  [dim]并发批量请求中（约1-2分钟）...[/dim]")

    t0 = time.time()
    all_codes = df_listed["代码"].tolist()
    vol_map = fetch_all_volumes(all_codes, date_str)
    elapsed = time.time() - t0
    console.print(f"  [green]完成，耗时 {elapsed:.1f}s[/green]")

    # 从集思录补充剩余规模和成交额
    console.print(f"\n[bold cyan]■ Step 2b: 集思录补充剩余规模/成交额[/bold cyan]")
    jsl_sup = fetch_jsl_supplement()
    
    # 从东财补充（验证用）
    console.print(f"\n[bold cyan]■ Step 2c: 东财补充剩余规模[/bold cyan]")
    em_scale = fetch_em_remaining_scale(all_codes[:200])  # 尝试验证
    # 合并：集思录真实剩余规模优先
    for code, info in em_scale.items():
        if code not in jsl_sup or jsl_sup[code].get("剩余规模") is None:
            if "剩余规模" in info:
                jsl_sup.setdefault(code, {})["剩余规模"] = info["剩余规模"]

    # 将成交量写入 df_listed
    df_listed = df_listed.copy()
    df_listed["成交量"]  = df_listed["代码"].map(lambda c: vol_map.get(c, (0,0,None,None,""))[0])
    df_listed["_vol_amt"] = df_listed["代码"].map(lambda c: vol_map.get(c, (0,0,None,None,""))[1])
    df_listed["数据日期"] = df_listed["代码"].map(lambda c: vol_map.get(c, (0,0,None,None,""))[2])
    df_listed["今日涨幅"] = df_listed["代码"].map(lambda c: vol_map.get(c, (0,0,None,None,""))[3])
    df_listed["均线详情"] = df_listed["代码"].map(lambda c: vol_map.get(c, (0,0,None,None,""))[4])

    # ── 过滤已退市转债 ──
    # 判断依据：最后交易日距目标日期超过 DELIST_TOLERANCE 天 → 视为已退市
    DELIST_TOLERANCE = 10  # 容忍天数（处理周末/节假日）
    target_dt = pd.to_datetime(date_str, format="%Y%m%d")
    before_delist = len(df_listed)
    df_listed["数据日期_dt"] = pd.to_datetime(df_listed["数据日期"], errors="coerce")
    # 保留条件：数据日期在容差范围内，或无数据日期但成交量>0（极端情况）
    mask_active = (
        df_listed["数据日期_dt"].isna() & (df_listed["成交量"].fillna(0) > 0)  # 无日期但有量
        | (df_listed["数据日期_dt"].notna() & ((target_dt - df_listed["数据日期_dt"]).dt.days <= DELIST_TOLERANCE))  # 日期在容差内
    )
    df_listed = df_listed[mask_active].copy()
    df_listed.drop(columns=["数据日期_dt"], inplace=True)
    filtered_delisted = before_delist - len(df_listed)
    if filtered_delisted > 0:
        console.print(f"  [yellow]过滤已退市/长期停牌转债: {filtered_delisted} 只（最后交易日距今>{DELIST_TOLERANCE}天）[/yellow]")
    # 成交额：集思录真实成交额优先，否则用估算值
    df_listed["成交额万"] = df_listed["代码"].map(lambda c: (
        jsl_sup.get(c, {}).get("成交额万") or vol_map.get(c, (0,0,None,None,""))[1]
    ))
    # 剩余规模（优先集思录，次选发行规模）
    df_listed["剩余规模"] = df_listed["代码"].map(
        lambda c: jsl_sup.get(c, {}).get("剩余规模") or safe_float(
            df_listed.loc[df_listed["代码"]==c, "发行规模"].values[0]
            if len(df_listed.loc[df_listed["代码"]==c]) > 0 else None
        )
    )

    # ─ 3. 金债筛选：溢价率 + 剩余规模 ─────────────────────────
    console.print(f"\n[bold cyan]■ Step 3: 金债筛选 — 溢价率<{MAX_PREMIUM}% & 剩余规模≤{MIN_SCALE}亿[/bold cyan]")

    # 剩余规模数值化
    df_listed["_规模"] = pd.to_numeric(df_listed["剩余规模"], errors="coerce")

    # 金债条件1：溢价率 < MAX_PREMIUM
    before = len(df_listed)
    df_check = df_listed[df_listed["溢价率"].fillna(999) < MAX_PREMIUM].copy()
    console.print(f"  溢价率 < {MAX_PREMIUM}%: {len(df_check)} 只（过滤 {before - len(df_check)} 只）")

    # 金债条件2：剩余规模 ≤ MIN_SCALE 亿（注意：用 ≤ 而非 <，因为发行规模=6亿的转债转股后剩余通常≤6亿）
    before2 = len(df_check)
    df_check = df_check[df_check["_规模"].fillna(999) <= MIN_SCALE].copy().reset_index(drop=True)
    console.print(f"  剩余规模 ≤ {MIN_SCALE}亿: {len(df_check)} 只（过滤 {before2 - len(df_check)} 只）")

    # 全量数据按成交量排序（用于展示和导出）
    df_listed["成交量"] = pd.to_numeric(df_listed["成交量"], errors="coerce").fillna(0)
    df_sorted = df_listed.sort_values("成交量", ascending=False).reset_index(drop=True)

    if df_check.empty:
        console.print("[yellow]无数据，请调整筛选条件[/yellow]")
        df_listed["是否金债"] = False
        df_listed["金债说明"] = "未通过（无符合条件数据）"
        export_csv_all(df_listed, {}, date_str, f"cb_stats_{date_str}_all.csv")
        return None

    # ─ 4. 获取强赎列表 ─────────────────────────────────────
    console.print(f"\n[bold cyan]■ Step 4: 获取强赎公告[/bold cyan]")
    redeem_set = fetch_redeem_set()

    # ─ 5. 正股均线检查（对金债候选做MA检查）─────────────────────
    console.print(f"\n[bold cyan]■ Step 5: 检查正股均线 MA{MA_PERIODS}[/bold cyan]")
    console.print("  [dim]并发批量查询中...[/dim]")
    unique_stocks = df_check["正股代码"].dropna().unique().tolist()
    ma_map = check_all_ma(unique_stocks, date_str)

    # ─ 6. 过滤破均线 ──────────────────────────────────────────
    console.print(f"\n[bold cyan]■ Step 6: 过滤正股破均线[/bold cyan]")
    before2 = len(df_check)
    df_check["_上方均线"] = df_check["正股代码"].map(lambda c: ma_map.get(str(c).zfill(6), (True, {}))[0])
    df_check = df_check[df_check["_上方均线"]].copy().reset_index(drop=True)
    console.print(f"  [green]通过 {len(df_check)} 只，过滤掉 {before2 - len(df_check)} 只[/green]")

    # ─ 7. 添加标注 ────────────────────────────────────────────
    console.print(f"\n[bold cyan]■ Step 7: 添加特殊标注[/bold cyan]")
    df_check["_强赎"] = df_check["代码"].apply(lambda c: str(c).zfill(6) in redeem_set)
    console.print(f"  [yellow]⚡ 强赎: {df_check['_强赎'].sum()} 只[/yellow]")

    # ─ 7b. 将"是否金债"标记合并回全量 df_listed ────────────────
    console.print(f"\n[bold cyan]■ Step 7b: 合并金债标记到全量数据[/bold cyan]")
    golden_codes = set(df_check["代码"].astype(str).str.zfill(6))
    df_listed["是否金债"] = df_listed["代码"].astype(str).str.zfill(6).isin(golden_codes)
    # 金债说明
    note_map = {}
    for _, row in df_check.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        tags = []
        if row.get("_强赎"): tags.append("强赎")
        tag_str = " ".join(tags) if tags else "符合条件"
        note_map[code] = f"金债（{tag_str}）"
    # 对未通过的：判断原因
    for _, row in df_listed.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        if code not in note_map:
            prem = safe_float(row.get("溢价率", 999))
            scale_val = safe_float(row.get("_规模", row.get("剩余规模", 999)))
            reasons = []
            if prem is not None and prem >= MAX_PREMIUM:
                reasons.append(f"溢价率{prem:.1f}%≥{MAX_PREMIUM}%")
            if scale_val is not None and scale_val > MIN_SCALE:
                reasons.append(f"规模{scale_val:.1f}亿>{MIN_SCALE}亿")
            elif scale_val is None or (isinstance(scale_val, float) and scale_val != scale_val):
                reasons.append(f"规模数据缺失")
            # 如果溢价和规模都通过了，那只能是正股破均线
            if not reasons:
                reasons.append("正股破均线")
            note_map[code] = f"未通过（{'，'.join(reasons)}）"
    df_listed["金债说明"] = df_listed["代码"].astype(str).str.zfill(6).map(note_map)
    console.print(f"  [green]全量数据已标记，金债 {len(golden_codes)} 只[/green]")

    # ─ 8. 展示金债结果表格 ─────────────────────────────────────
    console.print()
    console.rule(f"[bold green]金债筛选结果 {date_disp} — 共 {len(df_check)} 只[/bold green]")
    console.print()
    display_table(df_check, ma_map, date_disp)

    # ─ 9. 导出全量 CSV ────────────────────────────────────────
    out_csv_all = f"cb_stats_{date_str}_all.csv"
    # 按成交额(万)降序排列，使报告排序符合直觉（成交额大的排前面）
    df_listed["成交额(亿)"] = df_listed["成交额万"] / 10000
    df_listed = df_listed.sort_values("成交额(亿)", ascending=False).reset_index(drop=True)
    export_csv_all(df_listed, ma_map, date_str, out_csv_all)
    console.print(f"\n[bold green]✓ 全量 CSV 已导出: {out_csv_all}[/bold green]")

    # ─ 10. 导出金债 CSV（筛选后，兼容旧流程）────────────────────
    out_csv_golden = f"cb_stats_{date_str}.csv"
    export_csv(df_check, ma_map, out_csv_golden)
    console.print(f"[bold green]✓ 金债 CSV 已导出: {out_csv_golden}[/bold green]")

    return df_listed, df_check, ma_map, out_csv_all, out_csv_golden


# ═══════════════════════════════════════════════════════
# 展示表格
# ═══════════════════════════════════════════════════════

def display_table(df: pd.DataFrame, ma_map: dict, date_disp: str):
    t = Table(
        title=f"A股可转债金债筛选结果 {date_disp}",
        box=box.ROUNDED, show_header=True,
        header_style="bold blue", expand=True
    )
    t.add_column("#", style="dim", width=3, justify="right")
    t.add_column("代码", style="cyan", width=7)
    t.add_column("转债名称", width=10)
    t.add_column("价格", justify="right", width=7)
    t.add_column("涨幅%", justify="right", width=8)
    t.add_column("溢价率%", justify="right", width=8)
    t.add_column("规模(亿)", justify="right", width=9)
    t.add_column("成交额(亿)", justify="right", width=11)
    t.add_column("正股", width=7)
    t.add_column("正股名", width=8)
    t.add_column("均线", width=9)
    t.add_column("标注", width=16)

    for i, row in df.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        stock_code = str(row.get("正股代码", "")).zfill(6)
        above_ma, ma_detail = ma_map.get(stock_code, (True, {}))

        prem = safe_float(row.get("溢价率"))
        if prem is not None:
            pstr = f"{prem:.2f}%"
            if prem > 20: pstr = f"[yellow]{pstr}[/yellow]"
            elif prem < 0: pstr = f"[green]{pstr}[/green]"
        else:
            pstr = "-"

        scale = safe_float(row.get("_规模", row.get("发行规模")))
        sstr = f"{scale:.2f}" if scale is not None else "-"
        if scale is not None and scale <= MIN_SCALE:
            sstr = f"[bold orange1]{sstr}[/bold orange1]"

        ma_str = "[green]未破[/green]" if above_ma else "[red]已破[/red]"

        tags = []
        if row.get("_强赎"): tags.append("[bold red]⚡强赎[/bold red]")
        tag_str = " ".join(tags) if tags else "[dim]-[/dim]"

        vol = safe_float(row.get("成交量", 0) or 0)
        amt_wan = safe_float(row.get("成交额万", 0) or 0)
        amt_yi = amt_wan / 10000  # 亿元

        chg = safe_float(row.get("今日涨幅"))
        if chg is not None:
            sign = "+" if chg > 0 else ""
            chg_str = f"{sign}{chg:.2f}%"
            if chg > 0: chg_str = f"[red]{chg_str}[/red]"
            elif chg < 0: chg_str = f"[green]{chg_str}[/green]"
        else:
            chg_str = "-"

        t.add_row(
            str(i + 1), code,
            str(row.get("名称", "")),
            str(safe_float(row.get("价格")) or "-"),
            chg_str, pstr, sstr,
            f"{amt_yi:.2f}亿" if amt_yi else "-",
            stock_code,
            str(row.get("正股名称", "")),
            ma_str, tag_str,
        )

    console.print(t)
    console.print("\n[bold]标注说明:[/bold]")
    console.print("  [bold red]⚡强赎[/bold red]   — 已公告强制赎回（来源：集思录强赎公告接口）")
    console.print(f"  金债条件: 剩余规模≤{MIN_SCALE}亿 & 溢价率<{MAX_PREMIUM}% & 正股未破MA{MA_PERIODS}")
    console.print("  [dim]注：规模字段为剩余规模（优先集思录，次选发行规模）[/dim]")


# ═══════════════════════════════════════════════════════
# 导出 CSV（全量）
# ═══════════════════════════════════════════════════════

def export_csv_all(df: pd.DataFrame, ma_map: dict, date_str: str, filename: str):
    """导出全量可转债 CSV（含是否金债列）"""
    rows = []
    for i, row in df.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        stock_code = str(row.get("正股代码", "")).zfill(6)
        above_ma, ma_detail = ma_map.get(stock_code, (True, {}))

        tags = []
        if row.get("是否金债"):
            # 从金债说明提取标签
            note = str(row.get("金债说明", ""))
            if "强赎" in note: tags.append("强赎")

        # 均线详情
        ma_info = str(row.get("均线详情", "") or "")
        if not ma_info or ma_info.lower() in ("nan", "none", ""):
            ma_info = " ".join([f"{k}:{v}" for k, v in ma_detail.items() if k.startswith("MA")])

        rows.append({
            "转债代码":    code,
            "转债名称":    row.get("名称", ""),
            "最新价":     row.get("价格", ""),
            "今日涨幅(%)": row.get("今日涨幅", ""),
            "溢价率(%)":  row.get("溢价率", ""),
            "规模(亿)":   row.get("剩余规模", row.get("发行规模", "")),
            "成交额(亿)":  round(safe_float(row.get("成交额万", 0) or 0) / 10000, 4),
            "成交量":     row.get("成交量", ""),
            "数据日期":    row.get("数据日期", ""),
            "正股代码":    stock_code,
            "正股名称":    row.get("正股名称", ""),
            "正股价":     row.get("正股价", ""),
            "转股价":     row.get("转股价", ""),
            "上市时间":    row.get("上市时间", ""),
            "评级":       row.get("评级", ""),
            "均线状态":    "未破均线" if above_ma else "破均线",
            "均线详情":    ma_info,
            "是否金债":   "是" if row.get("是否金债") else "否",
            "金债说明":    row.get("金债说明", ""),
        })

    pd.DataFrame(rows).to_csv(filename, index=False, encoding="utf-8-sig")


# ═══════════════════════════════════════════════════════
# 导出 CSV（金债筛选结果，兼容旧版）
# ═══════════════════════════════════════════════════════

def export_csv(df: pd.DataFrame, ma_map: dict, filename: str):
    """导出金债筛选结果 CSV（原版格式，兼容 gen_html_report.py 旧流程）"""
    rows = []
    for i, row in df.iterrows():
        code = str(row.get("代码", "")).zfill(6)
        stock_code = str(row.get("正股代码", "")).zfill(6)
        above_ma, ma_detail = ma_map.get(stock_code, (True, {}))

        tags = []
        if row.get("_强赎"): tags.append("强赎")
        ma_info = str(row.get("均线详情", "") or "")
        if not ma_info or ma_info.lower() in ("nan", "none", ""):
            ma_info = " ".join([f"{k}:{v}" for k, v in ma_detail.items() if k.startswith("MA")])

        rows.append({
            "转债代码":    code,
            "转债名称":    row.get("名称", ""),
            "最新价":     row.get("价格", ""),
            "今日涨幅(%)": row.get("今日涨幅", ""),
            "溢价率(%)":  row.get("溢价率", ""),
            "规模(亿)":   row.get("_规模", row.get("发行规模", "")),
            "成交额(亿)":  round(safe_float(row.get("成交额万", 0) or 0) / 10000, 4),
            "成交量":     row.get("成交量", ""),
            "数据日期":    row.get("数据日期", ""),
            "正股代码":    stock_code,
            "正股名称":    row.get("正股名称", ""),
            "正股价":     row.get("正股价", ""),
            "转股价":     row.get("转股价", ""),
            "上市时间":    row.get("上市时间", ""),
            "评级":       row.get("评级", ""),
            "均线状态":    "未破均线" if above_ma else "破均线",
            "均线详情":    ma_info,
            "特殊标注":    "+".join(tags) if tags else "",
        })

    pd.DataFrame(rows).to_csv(filename, index=False, encoding="utf-8-sig")


# ═══════════════════════════════════════════════════════
# 入口
# ═══════════════════════════════════════════════════════

if __name__ == "__main__":
    raw = sys.argv[1] if len(sys.argv) > 1 else (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y%m%d")
    try:
        date_str = parse_date(raw)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        sys.exit(1)

    console.print(f"[dim]统计日期: {fmt_date(date_str)}[/dim]")
    console.print(f"[dim]参数: 金债=剩余规模≤{MIN_SCALE}亿 & 溢价率<{MAX_PREMIUM}% & 正股未破MA{MA_PERIODS}[/dim]\n")

    try:
        result = run(date_str)
        if result:
            df_all, df_golden, ma_r, csv_all, csv_golden = result
            console.print(f"\n[bold]生成 HTML 可视化报告（全量版）:[/bold]")
            console.print(f"  python ~/.workbuddy/skills/cb-daily-stats/scripts/gen_html_report.py {csv_all}")
    except KeyboardInterrupt:
        console.print("\n[yellow]已中断[/yellow]")
    except Exception as e:
        console.print(f"\n[red]运行出错: {e}[/red]")
        traceback.print_exc()
