# 英语模块 `english/`

从**上海教育出版社普通高中英语教科书**七册 PDF（必修 1–3 `SH_EN_C_1~3.pdf`、选择性必修 1–4 `SH_EN_NC_1~4.pdf`）自动提取并整理的全量词汇手册。

**v0.37**：在 v0.36 七册主课文逐篇精校语料基础上，新增**「会不会拼」拼写练习模式**（默认音标/朗读/词性/简体释义 + 防露底挖空原文与例句，按需点「加点提示」显首尾字母与词长并渐进提示，提交后逐字母纠错并揭晓完整单词卡片，内置错题本与 JSON 备份）。后续再补齐「过词」与「会不会用」。

---

## 目录结构

```
english/
├── index.html             词汇手册 + 「会不会拼」拼写练习 + 词组与搭配 + 不规则动词表（含拼写错题本）
├── data.js                生成的语料文件（window.EN_DATA，含 paras/words/phrases/irregular），请勿手改
├── README.md              本文件
├── data_structure.md      data.js 字段格式说明
├── SH_EN_C_1~3.pdf        必修 1–3 教材 PDF
├── SH_EN_NC_1~4.pdf       选择性必修 1–4 教材 PDF
├── extract/
│   ├── parsed/            结构化中间稿（body/vocab/glosses/proper_nouns/word_stats/phrases/unknown_review）
│   ├── passages/          七册主课文通读校对稿（C1.md ~ NC4.md，共 374 个主课文自然段）
│   ├── raw/               逐页逐字体段原始提取（.gitignore 忽略，跑 pdfdump.py 重建）
│   └── 复核表.md           字典外未知词人工复核记录
└── tools/
    ├── pdfdump.py         第一步：PDF → raw JSON（保留字体与坐标）
    ├── parse.py           坐标感知解析（同行去重、角标断行缝合、分栏、跨页自然段缝合、去艺术字、IPA 解码）
    ├── count.py           第二步：哈希表词频统计 + 归回原形 + 分类标签（排除序数词后缀与双字母废词）
    ├── phrases.py         第三步：三来源提取词组与动词句型（课本词表 / 旁注 / ECDICT 按原形匹配）
    ├── fetch_wiktionary.py 从 Kaikki.org (English Wiktionary, CC BY-SA 4.0) 流式抽取目标词英文释义与完整例句
    ├── build.py           第四步：OpenCC 繁转简、去重自然段表、释义精校、不规则动词表，输出 data.js 并跑六道自检
    └── cache/             词典与繁简表缓存（ECDICT / Tatoeba / OpenCC / Wiktionary 子集，.gitignore 忽略）
```

---

## 重建语料

```bash
python3 english/tools/pdfdump.py          # 仅在更换 PDF 时需要重跑
python3 english/tools/fetch_wiktionary.py # 仅在需刷新 Wiktionary 缓存时运行
python3 english/tools/parse.py && python3 english/tools/count.py && python3 english/tools/phrases.py && python3 english/tools/build.py
```

---

## 数据来源与优先级

1. **中文释义**：精校释义 / 课本词表（1561 词）＞ 课文旁注（378 条）＞ 中国文化词白名单 ＞ 课本专有名词表（380 条）＞ 清洗后的 ECDICT（全部经 OpenCC 统一为简体，清除 `\r` 与 `[计]/[经]/[医]/[法]` 黑话）。
2. **英文释义**：课本自带牛津系释义 ＞ English Wiktionary（Kaikki, CC BY-SA 4.0，补齐 3967 词）。
3. **课本原文自然段**：1562 个去重完整自然段（优先主课文 374 段），卡片仿语文模块高亮展示；仅见于标题/表格的词（如 `tadpole` 出自《小蝌蚪找妈妈》）如实标注。
4. **字典例句**：Tatoeba 英中句对经 OpenCC 繁转简统一为**全简体**（4285 词）+ Wiktionary 完整英文例句（700 词），合计覆盖 87.0%。

