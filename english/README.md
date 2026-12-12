# 英语模块 `english/`

从**上海教育出版社普通高中英语教科书**七册 PDF（必修 1–3 `SH_EN_C_1~3.pdf`、选择性必修 1–4 `SH_EN_NC_1~4.pdf`）自动提取并整理的全量词汇手册。

**v0.35（第一轮）已建成**：词汇手册卡片、词组与固定搭配库、不规则动词表，全部离线可用。
第二轮将补齐练习模式（过词 / 会不会用 / 会不会拼 / 不规则动词专项练习）。

---

## 目录结构

```
english/
├── index.html             词汇手册页面（字母顺序翻卡、按册/单元筛选、按变形搜索、词组、不规则动词表）
├── data.js                生成的语料文件（window.EN_DATA），请勿手改
├── README.md              本文件
├── data_structure.md      data.js 字段格式说明
├── SH_EN_C_1~3.pdf        必修 1–3 教材 PDF
├── SH_EN_NC_1~4.pdf       选择性必修 1–4 教材 PDF
├── extract/
│   ├── parsed/            结构化中间稿（body.json / vocab.json / glosses.json / proper_nouns.json / word_stats.json / phrases.json / unknown_review.json）
│   ├── raw/               逐页逐字体段原始提取（.gitignore 忽略，跑 pdfdump.py 重建）
│   └── 复核表.md           字典外未知词人工复核记录
└── tools/
    ├── pdfdump.py         第一步：PDF → raw JSON（保留字体与坐标）
    ├── parse.py           解析正文、书后词表、课文旁注、专有名词表，转码私有音标字体为标准 IPA
    ├── count.py           第二步：哈希表词频统计 + 归回原形 + 分类标签 + 中国文化词/新词白名单
    ├── phrases.py         第三步：三来源提取词组与动词句型（课本词表 / 旁注 / ECDICT 按原形匹配）
    ├── build.py           第四步：汇总释义、课文例句、Tatoeba/WordNet 例句、变形、不规则动词，输出 data.js 并跑四道自检
    └── cache/             词典原始缓存（ECDICT / Tatoeba / WordNet，.gitignore 忽略，脚本自动下载）
```

---

## 重建语料

```bash
python3 english/tools/pdfdump.py   # 仅在更换 PDF 时需要重跑（约 1 分钟）
python3 english/tools/parse.py && python3 english/tools/count.py && python3 english/tools/phrases.py && python3 english/tools/build.py
```

---

## 数据来源与优先级

1. **释义与音标**：课本词表（1561 词）＞ 课文旁注（390 条）＞ 文化词/新词白名单 ＞ 课本专有名词表（380 条）＞ ECDICT（MIT）。
2. **课文例句**：优先主课文阅读页（`Reading and interaction` / `Cultural focus`），覆盖 99.9% 词条。
3. **字典例句**：优先 Tatoeba 英中句对（带中文翻译，适合中译英），未覆盖部分由 Open English WordNet 2026（CC BY 4.0）补充，合计覆盖 82.5%。
4. **词形变化与不规则动词**：来自 ECDICT `exchange` 字段（`p` 过去式、`d` 过去分词、`i` 现在分词、`3` 三单、`s` 复数、`r` 比较级、`t` 最高级）。
