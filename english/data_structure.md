# 英语语料格式 `english/data_structure.md`

`english/data.js` 挂在全局 `window.EN_DATA` 上，由 `english/tools/build.py` 生成。顶层包含四个键：

```js
window.EN_DATA = {
  meta: { ... },      // 版本、七册代号、统计数字
  paras: [ ... ],     // 去重后的课本完整自然段表（1562 段），每项 {t, loc, rd}
  words: [ ... ],     // 按字母顺序排列的全部原形词（5730 条）
  phrases: [ ... ],   // 按字母顺序排列的词组与固定搭配（1804 条）
  irregular: [ ... ]  // 按字母顺序排列的不规则动词表（152 条）
};
```

---

## 一、`words[]` 单条结构

| 字段 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `w` | string | 是 | 单词原形（小写） |
| `ipa` | string | 是 | 标准国际音标（如 `/ˈdɪdʒɪtl/`），可能为空字符串 |
| `pos` | string | 是 | 词性（课本词表/旁注优先） |
| `zh` | string | 是 | 简明简体中文释义（非空，零繁体/黑话/半边括号） |
| `en` | string | 否 | 英文释义（课本牛津系释义优先，其余取自 English Wiktionary） |
| `esrc` | string | 否 | 英文释义来源：`课本词表` / `Wiktionary` |
| `src` | string | 是 | 中文释义来源：`课本词表` / `课文旁注` / `精校释义` / `课本+补充` / `课本专名` / `补充` / `复合词` / `ECDICT` |
| `tags` | string[] | 是 | 标签：`必修` / `选必` / `高频` / `旁注` / `高考` / `基础` / `人名` / `地名/专名` / `中国文化` / `专有名词` / `正文词` |
| `cnt` | number | 是 | 在七册正文中的出现总次数（含变形） |
| `first` | string | 是 | 首次出现位置，如 `C1-U1 p.9` |
| `u` | string[] | 是 | 出现过的单元列表，如 `["C1-U1", "C2-U3"]` |
| `f` | object | 否 | 词形变化映射：`p` 过去式、`d` 过去分词、`i` 现在分词、`3` 三单、`s` 复数、`r` 比较级、`t` 最高级 |
| `seen` | string[] | 否 | 课本正文实际出现过的变形写法（当与原形不同时记录） |
| `ph` | object[] | 否 | 挂在该词卡片上的词组（最多 8 条），每项 `{p, zh, src}` |
| `tx` | object[] | 否 | 课本原文出处：完整自然段 `{pid, s}`（`pid` 指向 `paras[pid]`，`s` 为包含该词的精确句子）；或仅见于标题/表格时 `{ref, loc, kind}` |
| `dx` | object[] | 否 | 字典例句（最多 2 条），每项 `{en, zh, src}`（`Tatoeba` 经 OpenCC 统一为简体中文，`Wiktionary` 为纯英文完整句） |

---

## 二、`phrases[]` 单条结构

| 字段 | 类型 | 含义 |
|---|---|---|
| `p` | string | 词组或动词句型（如 `look forward to`、`like to do / like doing`） |
| `zh` | string | 中文释义 |
| `src` | string | 来源：`课本词表` / `课本旁注` / `动词句型` / `ECDICT` |
| `a` | string | 锚点核心词（用于挂到对应单词卡片，点击可跳转） |
| `cnt` | number | 正文命中次数 |
| `u` | string[] | 出现单元列表 |
| `ex` | object[] | 可选，课文例句 `[{en, loc, reading}]` |

---

## 三、`irregular[]` 单条结构

| 字段 | 类型 | 含义 |
|---|---|---|
| `base` | string | 动词原形（如 `go`） |
| `past` | string | 过去式（如 `went`） |
| `pp` | string | 过去分词（如 `gone`） |
| `ing` | string | 现在分词（如 `going`） |
| `s3` | string | 第三人称单数（如 `goes`） |
| `zh` | string | 简明中文释义 |
| `tags` | string[] | 沿用该词的分类标签 |
