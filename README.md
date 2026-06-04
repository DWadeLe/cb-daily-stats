# A股可转债每日金债统计 Skill

WorkBuddy Skill — A股可转债每日金债统计，输入日期自动抓取全量可转债数据，筛选金债并生成可视化 HTML 报告。

## 金债筛选条件

- **剩余规模 < 6亿**
- **溢价率 < 35%**
- **正股未破均线**（MA5/MA10/MA20）

## 功能特点

- 全量可转债数据抓取（过滤未上市/已退市）
- 金债一键筛选，HTML 报告支持金债/全量切换
- 成交额/涨幅范围筛选
- 均线详情可点击跳转东方财富K线图
- ⚡强赎公告自动标注
- 默认统计前一个交易日

## 使用方式

在 WorkBuddy 中输入触发词：`可转债统计`、`每日金债`、`转债筛选`、`CB统计`、`金债表格`

或直接运行脚本：

```bash
# 获取数据并生成CSV
python scripts/fetch_cb_data.py 20260604

# 生成HTML可视化报告
python scripts/gen_html_report.py cb_stats_20260604_all.csv
```

## 依赖

- Python 3.10+
- akshare
- pandas
- rich

```bash
pip install akshare pandas rich
```

## 文件结构

```
cb-daily-stats/
├── SKILL.md              # Skill 配置文件
├── README.md             # 本文件
├── .gitignore
├── scripts/
│   ├── fetch_cb_data.py  # 数据抓取与金债筛选
│   └── gen_html_report.py # HTML报告生成
├── references/
│   └── cb_data_reference.md  # API参考文档
└── assets/               # 资源文件
```

## 数据来源

- 东方财富（akshare `bond_zh_cov`）
- 集思录（akshare `bond_cb_jsl`）
- 强赎公告（akshare `bond_cb_redeem_jsl`）

## License

MIT
