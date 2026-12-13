# 英语模块 `english/`

从**上海教育出版社普通高中英语教科书**七册 PDF（必修 1–3 `SH_EN_C_1~3.pdf`、选择性必修 1–4 `SH_EN_NC_1~4.pdf`）与用户提供的**牛津高阶英汉双解词典**（`OALDdict/oald.mdx`）构建的全量词汇手册与拼写练习工具。

**v0.40**：完成第二轮深度自查精修——732 个人名/国名/地名/月份/星期/缩写与代词 `I` 规范大写、修复词形还原误切专名（`Archimedes`/`Charles`/`Dumas`/`Ernest`/`James`/`Mars`/`Nanning`/`Wales`/`Xmas` 等）与牛津同形异义词误配（`John`/`Tom`/`China`/`Shanghai`/`ID`/`Ms`/`do`/`an`/`am` 等）、恢复 235 条 Extra Examples 中文译文、剥离词缀/带点缩写捆绑与 54 处复合词性逗号、清除课本词表乱码音标，页面可见来源仅保留**「课内（词表/旁注）+ 牛津高阶」**两项。

---

## 目录结构

```
english/
├── index.html             词汇手册 + 「会不会拼」反推拼写练习 + 词组与搭配 + 不规则动词表
├── data.js                主索引与课本语料（window.EN_DATA，4.24 MB），请勿手改
├── oald/                  按首字母拆分的 26 个结构化牛津双解分片（a.js .. z.js，共 10.05 MB），请勿手改
├── OALDdict/oald.mdx      牛津高阶英汉双解原文件（54 MB，仓库保留源，不发布到网页）
├── README.md              本文件
├── data_structure.md      data.js 与 oald/*.js 字段格式说明
├── SH_EN_C_1~3.pdf        必修 1–3 教材 PDF
├── SH_EN_NC_1~4.pdf       选择性必修 1–4 教材 PDF
├── extract/
│   ├── parsed/            结构化中间稿（body/vocab/glosses/proper_nouns/word_stats/phrases/unknown_review）
│   ├── passages/          七册主课文通读校对稿（C1.md ~ NC4.md，共 374 个主课文自然段）
│   ├── raw/               逐页逐字体段原始提取（.gitignore 忽略，跑 pdfdump.py 重建）
│   └── 复核表.md           未知词人工复核记录
└── tools/
    ├── pdfdump.py         第一步：PDF → raw JSON（保留字体与坐标）
    ├── parse.py           坐标感知解析（同行去重、角标断行缝合、分栏、跨页自然段缝合、去艺术字、IPA 解码）
    ├── count.py           第二步：哈希表词频统计 + 归回原形（防误切专名、支持重音字母）+ 句中大小写统计 + 分类标签
    ├── oald.py            牛津高阶 MDX v2.0 纯标准库解析器（零第三方依赖，剥离脚本/collapse，支持大小写优先与 Extra Examples 译文）
    ├── phrases.py         第三步：三来源提取词组与动词句型（课本词表 / 旁注 / 牛津高阶多词条目匹配）
    ├── build.py           第四步：规范大小写判定、融合课内与牛津、OpenCC 繁转简清零、生成 data.js + oald/a..z.js 并跑十道自检
    └── cache/             后台缓存（ECDICT 仅用于归原形/规则变形 + OpenCC 繁简表，.gitignore 忽略）
```

---

## 重建语料

```bash
python3 english/tools/pdfdump.py          # 仅在更换 PDF 时需要重跑
python3 english/tools/parse.py && python3 english/tools/count.py && python3 english/tools/phrases.py && python3 english/tools/build.py
```

---

## 数据来源与规则（v0.40）

1. **两来源显示**：凡书后词表（1440 词）或课文旁注（378 条）有记录的，卡片顶部独立保留**「课内释义」**；下方接**「牛津高阶双解」**（覆盖 5230 / 5701 词 = 91.7%）。中国文化词（拼音）与专名走课本专名表及精准白名单（通用「人名 / 专名」兜底已清零）。
2. **规范大小写与同形词纠偏**：732 个人名、国家、国籍、语言、城市、月份、星期、节日、缩写与代词 `I` 采用标准大小写展示；分片索引与前端检索/跳转/错题本统一按小写归并，拼写练习不区分大小写判对并在专名/缩写未大写时给出温和提醒。
3. **义项内嵌例句 + 精简/完整切换**：
   - 每条牛津义项正下方直接内嵌属于该义项的双语例句（按 `si` 精准对应，含全部 Extra Examples 中文译文）；
   - 义项默认精简（各词性核心 2–3 条，总计 ≤6 条），点暖黄条切换完整（总计 ≤15 条）；
   - 例句默认精简（每义 1 句），一键展开全部（≤10 句，人工译文优先，`<ai>` 机翻标「机翻」）；
   - 全部中文经 OpenCC 过一遍，清除香港版残留繁体字，全库 **0 繁体**。
4. **官方变形、词族与习语搭配**：吸纳牛津官方不规则变形（如 `phenomenon → phenomena` 含音标）、动词五态、牛津原生 Word Family（100 词族，不猜测）、牛津习语与短语动词（单卡最多 10 条）及牛津搭配提示。
5. **后台边界**：`ecdict.csv` 仅在构建期后台用于词形归原形与规则变形表补全，页面不展示任何 ECDICT 释义、例句或词组。
