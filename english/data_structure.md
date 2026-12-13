# 英语语料格式 `english/data_structure.md`

v0.38 起英语模块采用**「轻主索引 `english/data.js` + 26 字母牛津分片 `english/oald/a.js`..`z.js`」**双层结构，由 `english/tools/build.py` 从七册课本 PDF 解析稿与 `english/OALDdict/oald.mdx` 自动生成。

```js
// 1. english/data.js（首屏加载，4.19 MB）
window.EN_DATA = {
  meta: { ... },      // 版本（v0.42）、七册代号、覆盖统计
  paras: [ ... ],     // 去重后的课本完整自然段表（1559 段），每项 {t, loc, rd}
  words: [ ... ],     // 按字母顺序排列的全部原形词（5700 条，644 个专名/缩写保留规范大小写）
  phrases: [ ... ],   // 按字母顺序排列的词组与固定搭配（1184 条）
  irregular: [ ... ]  // 按字母顺序排列的不规则动词表（145 条）
};

// 2. english/oald/a.js .. z.js（按首字母按需动态加载，均 393 KB；键名统一为小写词形，全局严格区分大小写）
window.EN_OALD["t"]["tackle"] = {
  s: [ ... ],         // 牛津英汉双解义项（上限 15 条，精简核心标 b:1；英文字段统一半角 ' / "，零重复义项与零宽字符）
  ex: [ ... ],        // 牛津双语例句（上限 10 句，按 si 内嵌至对应义项下，机翻标 ai:1）
  infl: [ ... ],      // 牛津官方不规则变形（如 "plural phenomena /fəˈnɒmɪnə/"）
  vfr: [ ... ],       // 牛津官方动词五态（含音标）
  wf: [ ... ],        // 牛津原生 Word Family（仅收官方词族栏）
  idm: [ ... ],       // 牛津习语（k:"idiom"）与短语动词（k:"pv"），合计最多 10 条
  col: [ ... ]        // 牛津搭配词典提示（最多 4 组）
};
```

---

## 一、`words[]` 单条结构（`english/data.js`）

| 字段 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `w` | string | 是 | 单词规范拼写（人名、国名、地名、国籍、语言、月份、星期、缩写与代词 `I` 保留标准大小写，其余小写；前端按 `w.toLowerCase()` 做索引与分片定位，检索与拼写支持重音符折叠） |
| `syl` | string | 否 | 牛津音节拆分（如 `tack·le`） |
| `ipa` | string | 是 | 主音标（牛津英音优先，课本音标兜底） |
| `uk` / `us` | string | 否 | 牛津英音 / 美音 IPA（`us` 与 `uk` 不同时才存储） |
| `ox` | string | 否 | 牛津核心词表：`Ox3000` / `Ox5000` |
| `cefr` | string | 否 | CEFR 等级：`A1` / `A2` / `B1` / `B2` / `C1` / `C2` |
| `pos` | string | 是 | 词性（课本优先，其余取牛津；已剥离括号限定语入中文释义，多词性规范为 `adj. / adv.` 等） |
| `zh` | string | 是 | 简明简体中文摘要（供列表浏览与检索，零繁体/零断字空格/零孤立引号） |
| `src` | string | 是 | 主来源：`课本词表` / `课文旁注` / `牛津高阶` / `中国文化` / `课本专名` / `复合词` / `补充`（零 ECDICT） |
| `tb` | object | 否 | 课内释义块 `{src, pos, zh, en?}`（仅书后词表与课文旁注词存在，已清理乱码音标、词性错位分号与截断条目） |
| `od` | number | 否 | `1` 表示该词在 `english/oald/<首字母>.js` 中有完整牛津条目 |
| `wf` | number | 否 | `1` 表示该词在牛津分片中带官方 Word Family（用于「含牛津词族」筛选） |
| `tags` | string[] | 是 | 分类标签：`必修` / `选必` / `高频` / `旁注` / `高考` / `基础` / `人名` / `中国文化` / `专有名词` / `正文词` |
| `cnt` | number | 是 | 七册正文出现总次数（含变形） |
| `first` | string | 是 | 首次出现位置，如 `C1-U1 p.9` |
| `u` | string[] | 是 | 出现单元列表 |
| `f` | object | 否 | 词形变化映射（`p/d/i/3/s/r/t`，融合牛津官方五态/不规则复数与后台规则变形） |
| `seen` | string[] | 否 | 课本正文实际出现过的变形写法 |
| `xf` | string[] | 否 | 牛津额外变形词形（专供拼写防露底挖空覆盖） |
| `ph` | object[] | 否 | 挂在词卡上的课内/牛津匹配词组（最多 8 条），每项 `{p, zh, en?, src}` |
| `tx` | object[] | 否 | 课本完整自然段 `{pid, s}` 或标题/表格出处 `{ref, loc, kind}` |

---

## 二、`window.EN_OALD[letter][w_lower]` 单条结构（`english/oald/*.js`）

| 字段 | 类型 | 含义 |
|---|---|---|
| `s` | object[] | 义项列表（≤15 条）：`{pos, g?, cf?, lb?, cefr?, en, zh, ai?, b?}`；`b:1` 为默认简要释义（≤6 条） |
| `ex` | object[] | 双语例句（≤10 句）：`{en, zh, si, ai?}`；按 `si` 内嵌在对应义项下方（精简每义 1 句，完整全展开，含全部 Extra Examples 中文译文，`ai:1` 标「机翻」） |
| `infl` | string[] | 牛津官方不规则变形说明（如 `plural phenomena /fəˈnɒmɪnə/`） |
| `vfr` | object[] | 牛津官方动词五态 `[{lab, w, ipa}]` |
| `wf` | object[] | 牛津原生 Word Family `[{w, pos, opp?}]` |
| `idm` | object[] | 牛津习语与短语动词（≤10 条）：`[{p, en, zh, k: "idiom"|"pv", ex?: [en, zh]}]` |
| `col` | object[] | 牛津搭配提示（≤4 组）：`[{cat, items: string[]}]` |

---

## 三、`phrases[]` 与 `irregular[]`

- **`phrases[]`（1184 条）**：来源仅限 `课本词表`（127）/ `课本旁注`（42）/ `动词句型`（40）/ `牛津高阶`（975），有效跳转锚点 1181 条（99.7%），已清除单字重定向错义与单字母练习选项碎片，零 ECDICT。
- **`irregular[]`（145 条）**：`{base, past, pp, ing, s3, zh, tags}`，融合牛津官方动词五态并校准 `be`/`tear`/`slide` 等动词中文释义且去重，已剔除全部误判。
