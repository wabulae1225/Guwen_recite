# 英语模块 `english/`

从**上海教育出版社普通高中英语教科书**七册 PDF（必修 1–3 `SH_EN_C_1~3.pdf`、选择性必修 1–4 `SH_EN_NC_1~4.pdf`）与用户提供的**牛津高阶英汉双解词典**（`OALDdict/oald.mdx`）构建的全量词汇手册与拼写练习工具。

**v0.42**：完成第四轮全库与交互深度排雷——修复 [`oald.py`](tools/oald.py) `lookup_phrase()` 55+ 条词组单字重定向错义（`mobile phone` 曾误显「细胞」、`in case of emergency` 误显「冰」、`summer camp` 误显「营地」、`giving up`/`broke down`/`grew up` 误显基词第一义），优先命中连字符独立词条及习语/缩写子条目并剔除假词组；补全 `depeople` 被 PDF 截断的旁注全文、清 `premier` 孤立前引号与 `AR` 音标粘连；将 13 处课本旁注词性后的括号限定说明移入中文释义；剥离 7 处双栏专名粘连（`Daming`/`QUESS` 等）并清零中文断字空格与 33 处 `\u200b` 零宽字符；救回 `Renaissance` 牛津完整词条、补全 `Cooper` 漏词 `Mini Cooper`、合并 `depend`/`rely` 重复义项、修全 6 条复合词提示；前端检索与拼写支持重音符折叠（`cafe` ↔ `café`、`malaga` ↔ `Málaga`）。

---

## 目录结构

```
english/
├── index.html             词汇手册 + 「会不会拼」反推拼写练习 + 词组与搭配 + 不规则动词表
├── data.js                主索引与课本语料（window.EN_DATA，4.19 MB），请勿手改
├── oald/                  按首字母拆分的 26 个结构化牛津双解分片（a.js .. z.js，共 9.99 MB），请勿手改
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
    ├── oald.py            牛津高阶 MDX v2.0 纯标准库解析器（零第三方依赖，全局严格大小写隔离、英文半角引号与零宽字符清理、词组连字符/子条目精准匹配、支持 Extra Examples 译文）
    ├── phrases.py         第三步：三来源提取词组与动词句型（课本词表 / 旁注 / 牛津高阶多词条目匹配，过滤单字母练习选项碎片）
    ├── build.py           第四步：规范大小写判定、融合课内与牛津、OpenCC 繁转简清零、生成 data.js + oald/a..z.js 并跑十一道自检
    └── cache/             后台缓存（ECDICT 仅用于归原形/规则变形 + OpenCC 繁简表，.gitignore 忽略）
```

---

## 重建语料

```bash
python3 english/tools/pdfdump.py          # 仅在更换 PDF 时需要重跑
python3 english/tools/parse.py && python3 english/tools/count.py && python3 english/tools/phrases.py && python3 english/tools/build.py
```

---

## 数据来源与规则（v0.42）

1. **两来源显示**：凡书后词表（1440 词）或课文旁注（378 条）有记录的，卡片顶部独立保留**「课内释义」**；下方接**「牛津高阶双解」**（覆盖 5225 / 5700 词 = 91.7%）。中国文化词（拼音）与专名走课本专名表及精准白名单（通用「人名 / 专名」兜底已清零）。
2. **规范大小写与全局严格隔离**：644 个人名、国家、国籍、语言、城市、月份、星期、节日、缩写与代词 `I` 采用标准大小写展示，零普通词误大写；牛津解析全局按词条规范大小写严格隔离（`pace` 绝不混入 `PACE`，`China` 绝不混入 `china`）；分片索引与前端检索/跳转/错题本统一按小写归并，拼写练习不区分大小写判对并在专名/缩写未大写时给出温和提醒。
3. **义项内嵌例句 + 精简/完整切换 + 英文排版洁净**：
   - 全量英文字段统一半角 `'`/`"` 并配 CSS 拉丁优先字体栈 `--en-sans`，彻底避免中文字体宽引号间隙；
   - 每条牛津义项正下方直接内嵌属于该义项的双语例句（按 `si` 精准对应，含全部 Extra Examples 中文译文）；
   - 义项默认精简（各词性核心 2–3 条，总计 ≤6 条），点暖黄条切换完整（总计 ≤15 条）；
   - 例句默认精简（每义 1 句），一键展开全部（≤10 句，人工译文优先，`<ai>` 机翻标「机翻」）；
   - 全部中文经 OpenCC 过一遍，清除香港版残留繁体字，全库 **0 繁体**。
4. **官方变形、词族与习语搭配**：吸纳牛津官方不规则变形（如 `phenomenon → phenomena` 含音标）、动词五态、牛津原生 Word Family（100 词族，不猜测）、牛津习语与短语动词（单卡最多 10 条）及牛津搭配提示。
5. **后台边界**：`ecdict.csv` 仅在构建期后台用于词形归原形与规则变形表补全，页面不展示任何 ECDICT 释义、例句或词组。
