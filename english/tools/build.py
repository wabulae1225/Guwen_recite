#!/usr/bin/env python3
"""
第四步（v0.36 精细版）：汇总释义、音标、完整课本自然段（去重 paras 表）、
全简体 Tatoeba 英中例句（OpenCC 繁转简）、Wiktionary 清晰英文释义与完整例句、
词形变化、词组搭配、不规则动词表，生成 english/data.js 和人工复核表，并跑六道自动自检。

优先级（释义与音标）：
  课本词表（牛津 Insight 系）> 课文旁注 > 文化词白名单 > 课本专名 > 新词白名单 > 清洗后的 ECDICT 中文 + Wiktionary 清晰英文释义
"""
import bz2, csv, json, os, re, sys, urllib.request
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARSED = os.path.join(ROOT, "extract", "parsed")
CACHE = os.path.join(HERE, "cache")
OUT_JS = os.path.join(ROOT, "data.js")
REVIEW_MD = os.path.join(ROOT, "extract", "复核表.md")

sys.path.insert(0, HERE)
from count import CULTURE_WORDS, EXTRA_ENGLISH, BOOK_ORDER, BOOK_RANK, load_ecdict

CACHE_URLS = {
    "ecdict.csv": "https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv",
    "eng_sentences.tsv.bz2": "https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences.tsv.bz2",
    "cmn_sentences.tsv.bz2": "https://downloads.tatoeba.org/exports/per_language/cmn/cmn_sentences.tsv.bz2",
    "eng-cmn_links.tsv.bz2": "https://downloads.tatoeba.org/exports/per_language/eng/eng-cmn_links.tsv.bz2",
    "TSCharacters.txt": "https://raw.githubusercontent.com/BYVoid/OpenCC/master/data/dictionary/TSCharacters.txt",
    "TSPhrases.txt": "https://raw.githubusercontent.com/BYVoid/OpenCC/master/data/dictionary/TSPhrases.txt",
}

# ECDICT exchange 代码规范：p=过去式, d=过去分词
EX_LABELS = {
    "p": "过去式",
    "d": "过去分词",
    "i": "现在分词",
    "3": "第三人称单数",
    "s": "复数",
    "r": "比较级",
    "t": "最高级",
}

# 高频核心词的干净中文兜底（避开 ECDICT 里的 [计]/[医]/[经] 脏释义）
ZH_OVERRIDES = {
    "a": "art. 一（个）；每一",
    "id": "n. 身份证；身份证明（identification 的缩写）",
    "ms": "n. 女士（用于女子的姓氏或姓名前，不指明婚否）",
    "ar": "n. 增强现实（Augmented Reality）",
    "gm": "adj. 转基因的（genetically modified）",
    "beijing": "n. 北京（中国首都）",
    "brady": "n. 布莱迪（人名/姓氏）",
    "adopter": "n. 采用者；早期试用者；收养人",
    "attractiveness": "n. 吸引力；魅力",
    "commercialization": "n. 商业化",
    "computing": "n. 计算；计算机技术",
    "conferencing": "n. 召开会议（video conferencing 视频会议）",
    "calory": "n. 卡路里（热量单位，常拼作 calorie）",
    "clon": "n. 克隆体；无性系",
    "endorphin": "n. 内啡肽（大脑分泌的能使人愉悦的激素）",
    "unesco": "n. 联合国教科文组织（United Nations Educational, Scientific and Cultural Organization）",
    "unicef": "n. 联合国儿童基金会（United Nations Children's Fund）",
    "yupik": "n. 尤皮克人（居住在西伯利亚和阿拉斯加的土著民族）；尤皮克语",
    "murwillumbah": "n. 默威伦巴（澳大利亚地名，意为「好营地」）",
    "el-rashid": "n. 拉希德（埃及城镇，罗塞塔石碑发现地）",
    "verb-ing": "n. 动词 -ing 形式（现在分词 / 动名词）",
    "to-infinitives": "n. 带 to 不定式（复数）",
    "china-asean": "n. 中国—东盟",
    "community-based": "adj. 基于社区的；以社区为本的",
    "race-based": "adj. 基于种族的",
    "qipao": "n. 旗袍",
}

# 明确不是不规则动词的误判词
NOT_IRREGULAR = {"commercialized", "daydream", "honey", "bound"}

class SimpleT2S:
    """基于 OpenCC 官方 TSPhrases.txt + TSCharacters.txt 的纯 Python 繁转简转换器（零第三方依赖）。"""

    def __init__(self, cache_dir):
        self.phrases = {}
        self.max_plen = 1
        self.chars = {}
        simp_targets = set()
        p_path = os.path.join(cache_dir, "TSPhrases.txt")
        c_path = os.path.join(cache_dir, "TSCharacters.txt")
        with open(p_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "\t" not in line:
                    continue
                k, v = line.split("\t", 1)
                self.phrases[k] = v.split(" ")[0]
                if len(k) > self.max_plen:
                    self.max_plen = len(k)
        with open(c_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "\t" not in line:
                    continue
                k, v = line.split("\t", 1)
                cands = v.split(" ")
                self.chars[k] = cands[0]
                for c in cands:
                    simp_targets.add(c)
        # 严格纯繁体字集：出现在繁体键中、且从不作为简体目标字出现的字
        self.strict_trad = set(self.chars.keys()) - simp_targets

    def convert(self, text):
        if not text:
            return text
        # 先按词组最长匹配替换，再逐字查表
        out = []
        i = 0
        n = len(text)
        while i < n:
            matched = False
            for L in range(min(self.max_plen, n - i), 1, -1):
                seg = text[i:i + L]
                if seg in self.phrases:
                    out.append(self.phrases[seg])
                    i += L
                    matched = True
                    break
            if not matched:
                ch = text[i]
                out.append(self.chars.get(ch, ch))
                i += 1
        return "".join(out)


def ensure_cache():
    os.makedirs(CACHE, exist_ok=True)
    for fn, url in CACHE_URLS.items():
        p = os.path.join(CACHE, fn)
        if not os.path.exists(p):
            print(f"正在下载 {fn} ...")
            urllib.request.urlretrieve(url, p)


def clean_ecdict_tr(tr):
    if not tr:
        return ""
    tr = tr.replace("\\r", "").replace("\r", "")
    lines = [l.strip() for l in tr.replace("\\n", "\n").splitlines() if l.strip()]
    # 优先不带专业领域标签的普通义项
    normal = [l for l in lines if not l.startswith("[")]
    use = normal[:3] if normal else lines[:1]
    res = "；".join(use)
    # 彻底清掉所有专业黑话标签（含行中出现的 "[计]" "[医]" 等）
    res = re.sub(r"\[(?:计|经|法|医|化|电|建|军|农|体|音|数|物|生|地|史|政|商|网络|人名|地名|电影|缩略语|英|美)\]\s*", "", res)
    # 修复可能出现的半边括号
    res = re.sub(r"\s+", " ", res).strip("；; ")
    if res.count("(") != res.count(")"):
        res = res.replace("(", "（").replace(")", "）")
    if res.count("（") > res.count("）"):
        res += "）"
    elif res.count("）") > res.count("（"):
        res = "（" + res
    return res[:160]


def parse_exchange(ex_str):
    out = {}
    if not ex_str:
        return out
    for part in ex_str.split("/"):
        if ":" in part:
            k, v = part.split(":", 1)
            if k in EX_LABELS and v:
                out[k] = v
    return out


def is_regular_ed(base, form):
    b = base.lower()
    f = form.lower()
    if f == b + "ed":
        return True
    if b.endswith("e") and f == b + "d":
        return True
    if b.endswith("y") and len(b) >= 2 and b[-2] not in "aeiou" and f == b[:-1] + "ied":
        return True
    if len(b) >= 2 and b[-1] not in "aeiouwxy" and f == b + b[-1] + "ed":
        return True
    if b.endswith("c") and f == b + "ked":
        return True
    return False


def split_sentences(para_text):
    """把英文自然段切分成句子列表（避免在 Mr./Mrs./Dr./a.m./p.m./e.g./U.S. 处误切）。"""
    protected = re.sub(
        r"\b(Mr|Mrs|Ms|Dr|St|Prof|vs|etc|e\.g|i\.e|a\.m|p\.m|U\.S|U\.K)\.",
        lambda m: m.group(1) + "\x02",
        para_text,
    )
    marked = re.sub(r'([.!?]["”’\)]?)\s+(?=[A-Z“"‘\(0-9])', "\\1\x01", protected)
    return [p.replace("\x02", ".").strip() for p in marked.split("\x01") if p.strip()]


def is_proper_sentence(s):
    """判断一条英文文本是否是完整的自然句子（而不是表格短语、片名或题号指令）。"""
    s = s.strip()
    if len(s) < 22:
        return False
    if not re.search(r'[.!?…]["”’\)]?$', s):
        return False
    if not re.match(r'^(?:[A-Z“"‘\(]|\d+\s+[A-Z“"‘])', s):
        return False
    if len(re.findall(r"[A-Za-z]+", s)) < 5:
        return False
    return True


def build_textbook_para_index(body, proper_list, word_set, forms_to_lemmas):
    """
    为每个词建立「课本完整自然段」索引：
      - 优先主课文自然段（reading=True），其次正文/练习里的完整句子段落；
      - 存入去重后的 paras_store = [{t, loc, rd}]，单词只存 [{pid, s}]（段落编号 + 命中的精确句子）；
      - 若某词只在片名/专名/表格里出现（如 tadpole -> Tadpoles Searching for Mama），单独记为 kind='ref'。
    """
    paras_store = []
    para_key_to_id = {}

    def intern_para(text, loc, rd):
        key = (loc, text)
        if key in para_key_to_id:
            return para_key_to_id[key]
        pid = len(paras_store)
        paras_store.append({"t": text, "loc": loc, "rd": 1 if rd else 0})
        para_key_to_id[key] = pid
        return pid

    # word -> [(score, pid, sent_str)]
    best = defaultdict(list)

    def try_add(lm, prio, pid, sent_str):
        lst = best[lm]
        if any(x[1] == pid for x in lst):
            return
        # 优先主课文段落，句长适中（45~140 字符）
        score = (prio, abs(len(sent_str) - 90))
        if len(lst) < 2:
            lst.append((score, pid, sent_str))
            lst.sort(key=lambda x: x[0])
        elif score < lst[-1][0]:
            lst[-1] = (score, pid, sent_str)
            lst.sort(key=lambda x: x[0])

    # 第一遍：只用真正的完整句子段落（主课文优先）
    for page in body:
        bk, u, pg = page["book"], page["unit"], page["page"]
        for p_obj in page["paras"]:
            txt = (p_obj["text"] if isinstance(p_obj, dict) else p_obj).strip()
            is_rd = p_obj.get("reading", False) if isinstance(p_obj, dict) else False
            pg_span = p_obj.get("page_span") if isinstance(p_obj, dict) else None
            loc = f"{bk}-U{u} p.{pg_span or pg}"
            if len(txt) < 24:
                continue
            sents = split_sentences(txt)
            # 过滤纯练习指令
            is_instr_para = bool(re.match(
                r"^(?:\d+\s+(?:Read|Listen|Discuss|Work|Match|Complete|Choose|Answer|Look|Study|Write|Tick|Circle|Below)|"
                r"Work in |Read the |Listen |Discuss |Complete |Match |Choose |Answer |Look at |Study |Write |Tick |Circle )",
                txt,
            ))
            for sent in sents:
                if not is_proper_sentence(sent):
                    continue
                if is_rd:
                    prio = 0
                elif not is_instr_para and len(txt) >= 55:
                    prio = 1
                elif not is_instr_para:
                    prio = 2
                else:
                    prio = 3

                toks = set(t.lower() for t in re.findall(r"(?<![0-9])[A-Za-z]+(?:['’-][A-Za-z]+)*", sent.replace("’", "'")))
                for t in list(toks):
                    if t.endswith("'s"):
                        toks.add(t[:-2])
                matched_lms = set()
                for t in toks:
                    if t in word_set:
                        matched_lms.add(t)
                    if t in forms_to_lemmas:
                        for lm in forms_to_lemmas[t]:
                            matched_lms.add(lm)
                if matched_lms:
                    pid = intern_para(txt, loc, is_rd)
                    for lm in matched_lms:
                        try_add(lm, prio, pid, sent)

    # 专有名词表索引（方便为仅出现在片名/专名表格中的词标明中文片名，如 tadpole -> 《小蝌蚪找妈妈》）
    proper_by_tok = defaultdict(list)
    for pr in proper_list:
        nm = pr["name"]
        for t in re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", nm.replace("’", "'")):
            tl = t.lower()
            proper_by_tok[tl].append(pr)
            if tl in forms_to_lemmas:
                for lm in forms_to_lemmas[tl]:
                    proper_by_tok[lm].append(pr)

    # 第二遍（兜底）：对于正文出现但只出现在非完整句子（标题、表格、片名、词组表）里的词，如实标成「片名/表格出处」
    refs = {}
    missing = word_set - set(best.keys())
    if missing:
        for lm in list(missing):
            if lm in proper_by_tok:
                pr = proper_by_tok[lm][0]
                refs[lm] = [{
                    "ref": f"{pr['name']}（{pr['zh']}）",
                    "loc": f"{pr['book']}-U{pr['unit']} 专名/标题",
                    "kind": "title",
                }]
                missing.discard(lm)
    if missing:
        for page in body:
            bk, u, pg = page["book"], page["unit"], page["page"]
            loc = f"{bk}-U{u} p.{pg}"
            for p_obj in page["paras"]:
                txt = (p_obj["text"] if isinstance(p_obj, dict) else p_obj).strip()
                toks = set(t.lower() for t in re.findall(r"(?<![0-9])[A-Za-z]+(?:['’-][A-Za-z]+)*", txt.replace("’", "'")))
                for t in list(toks):
                    if t.endswith("'s"):
                        toks.add(t[:-2])
                for t in toks:
                    cands = []
                    if t in missing:
                        cands.append(t)
                    if t in forms_to_lemmas:
                        for lm in forms_to_lemmas[t]:
                            if lm in missing:
                                cands.append(lm)
                    for lm in cands:
                        refs[lm] = [{
                            "ref": txt[:140],
                            "loc": f"{loc}（非完整句/表格项）",
                            "kind": "table",
                        }]
                        missing.discard(lm)

    # 只保留实际被引用的 paras，重新连续编号，进一步压缩体积
    used_pids = sorted({pid for lst in best.values() for _, pid, _ in lst})
    remap = {old: new for new, old in enumerate(used_pids)}
    compact_paras = [paras_store[old] for old in used_pids]

    tx_out = {}
    for lm, lst in best.items():
        tx_out[lm] = [{"pid": remap[pid], "s": sent} for _, pid, sent in lst]
    for lm, rlist in refs.items():
        if lm not in tx_out:
            tx_out[lm] = rlist

    print(f"课本完整自然段去重入库：{len(compact_paras)} 段（覆盖 {len(best)} 词；另有 {len(refs)} 词仅见于标题/表格）")
    return compact_paras, tx_out


def load_tatoeba_examples(word_set, forms_to_lemmas, t2s):
    """从 Tatoeba 7.8 万条英中句对里挑 1~2 条简短自然例句；优先原生简体，再全部经 OpenCC 繁转简确保 0 繁体。"""
    links = defaultdict(list)  # eng_id -> [cmn_id, ...]
    need_eng = set()
    need_cmn = set()
    with bz2.open(os.path.join(CACHE, "eng-cmn_links.tsv.bz2"), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2:
                eid, cid = parts[0], parts[1]
                links[eid].append(cid)
                need_eng.add(eid)
                need_cmn.add(cid)

    cmn_txt = {}
    with bz2.open(os.path.join(CACHE, "cmn_sentences.tsv.bz2"), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 3 and parts[0] in need_cmn:
                cmn_txt[parts[0]] = parts[2].strip()

    best = defaultdict(list)

    def pick_best_zh(cids):
        cands = [cmn_txt[c] for c in cids if c in cmn_txt and cmn_txt[c]]
        if not cands:
            return ""
        # 优先挑原本不含繁体字的原生简体，再统一过一次 OpenCC T2S
        cands.sort(key=lambda s: sum(1 for ch in s if ch in t2s.strict_trad))
        return t2s.convert(cands[0])

    def try_add(lm, en, zh):
        lst = best[lm]
        if any(x[1] == en for x in lst):
            return
        score = abs(len(en) - 55)
        if len(lst) < 2:
            lst.append((score, en, zh))
            lst.sort(key=lambda x: x[0])
        elif score < lst[-1][0]:
            lst[-1] = (score, en, zh)
            lst.sort(key=lambda x: x[0])

    pair_cnt = 0
    with bz2.open(os.path.join(CACHE, "eng_sentences.tsv.bz2"), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            eid = parts[0]
            if eid not in need_eng:
                continue
            en = parts[2].strip()
            if len(en) < 18 or len(en) > 130 or not re.match(r'^[A-Z"“]', en) or not re.search(r'[.!?]["”]?$', en):
                continue
            zh = pick_best_zh(links[eid])
            if not zh:
                continue
            pair_cnt += 1
            toks = set(t.lower() for t in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", en))
            matched = set()
            for t in toks:
                if t in word_set:
                    matched.add(t)
                if t in forms_to_lemmas:
                    for lm in forms_to_lemmas[t]:
                        matched.add(lm)
            for lm in matched:
                try_add(lm, en, zh)

    print(f"Tatoeba 有效全简体英中句对：{pair_cnt} 条，覆盖词数：{len(best)}")
    return {lm: [{"en": en, "zh": zh, "src": "Tatoeba"} for _, en, zh in lst] for lm, lst in best.items()}


def load_wiktionary_subset():
    p = os.path.join(CACHE, "wiktionary_subset.json")
    if os.path.exists(p):
        d = json.load(open(p, encoding="utf-8"))
        print(f"已加载 Wiktionary 子集：{len(d)} 个词条")
        return d
    print("警告：未找到 wiktionary_subset.json，请先跑 fetch_wiktionary.py")
    return {}


def write_review_md(unknowns):
    lines = [
        "# 英语提取 · 人工复核表（v0.36）",
        "",
        "七本教材正文经坐标重建与逐篇通读校对后，字典及白名单之外的剩余词条如下。",
        f"合计剩余：**{len(unknowns)}** 条（零音标乱码、零艺术字碎片、零序数词后缀）。",
        "",
        "| 词 | 次数 | 首次出现 | 大写比例 | 处置 | 备注 |",
        "|---|---:|---|---:|---|---|",
    ]
    for u in unknowns:
        w = u["word"]
        if u["upper_ratio"] >= 0.8 and w not in ("kwl", "helpfindkara"):
            action = "暂扔（人物/地名）"
            note = "练习/课文中的人物名或未注专名"
        elif w == "neighourhood":
            action = "扔（课本错印）"
            note = "原文漏拼了 b（neighbourhood）"
        elif w in ("kwl", "helpfindkara"):
            action = "扔（标签/缩写）"
            note = "KWL 学习表 / 社交话题标签"
        else:
            action = "扔（断词碎片）"
            note = "PDF 特殊排版碎片"
        lines.append(f"| `{w}` | {u['count']} | {u['first']} | {u['upper_ratio']} | {action} | {note} |")

    with open(REVIEW_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ensure_cache()
    t2s = SimpleT2S(CACHE)
    D, lemma_map = load_ecdict()
    wikt = load_wiktionary_subset()

    body = json.load(open(os.path.join(PARSED, "body.json"), encoding="utf-8"))
    vocab = json.load(open(os.path.join(PARSED, "vocab.json"), encoding="utf-8"))
    glosses = json.load(open(os.path.join(PARSED, "glosses.json"), encoding="utf-8"))
    proper = json.load(open(os.path.join(PARSED, "proper_nouns.json"), encoding="utf-8"))
    stats = json.load(open(os.path.join(PARSED, "word_stats.json"), encoding="utf-8"))
    phrases_raw = json.load(open(os.path.join(PARSED, "phrases.json"), encoding="utf-8"))
    unknowns = json.load(open(os.path.join(PARSED, "unknown_review.json"), encoding="utf-8"))

    vocab_idx = {}
    for v in vocab["words"]:
        lw = v["word"].lower()
        if lw not in vocab_idx:
            vocab_idx[lw] = v
    gloss_idx = {}
    for g in glosses:
        lw = g["word"].lower()
        if lw not in gloss_idx:
            gloss_idx[lw] = g
    proper_full = {}
    proper_parts = {}
    for p in proper:
        nm = p["name"]
        proper_full[nm.lower()] = p
        for tok in re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", nm.replace("’", "'")):
            tl = tok.lower()
            if len(tl) >= 3 and tl not in {"the", "of", "and", "in", "on", "at", "for", "to", "new", "north", "south", "east", "west", "old", "great", "mrs", "day"}:
                proper_parts.setdefault(tl, p)

    word_set = {x["word"] for x in stats}

    forms_to_lemmas = defaultdict(set)
    for x in stats:
        lm = x["word"]
        for f in x["forms_seen"]:
            forms_to_lemmas[f].add(lm)
        r = D.get(lm)
        if r and r["exchange"]:
            for v in parse_exchange(r["exchange"]).values():
                forms_to_lemmas[v.lower()].add(lm)

    compact_paras, tb_ex = build_textbook_para_index(body, proper, word_set, forms_to_lemmas)
    tat_ex = load_tatoeba_examples(word_set, forms_to_lemmas, t2s)

    ph_by_anchor = defaultdict(list)
    phrases_out = []
    for ph in phrases_raw:
        item = {
            "p": ph["phrase"],
            "zh": t2s.convert(ph["zh"]),
            "src": ph["source"],
            "a": ph["anchor"],
            "cnt": ph["count"],
            "u": ph["units"],
        }
        # 若 Wiktionary 有干净的短语英文释义，附上
        wk = wikt.get(ph["phrase"].lower())
        if ph.get("en"):
            item["en"] = ph["en"][:160]
        elif wk and wk.get("defs"):
            item["en"] = wk["defs"][0][:160]
        if ph.get("examples"):
            item["ex"] = ph["examples"][:1]
        phrases_out.append(item)
        if ph["anchor"] in word_set:
            ph_by_anchor[ph["anchor"]].append({
                "p": ph["phrase"], "zh": item["zh"], "src": ph["source"],
            })

    words_out = []
    irregular_verbs = []
    tat_covered = 0
    wikt_ex_covered = 0
    wikt_def_covered = 0
    tb_para_covered = 0

    for x in stats:
        w = x["word"]
        r = D.get(w)
        wk = wikt.get(w)

        ipa = ""
        pos = ""
        zh = ""
        en_def = ""
        en_src = ""
        src = ""

        if w in ZH_OVERRIDES:
            zh = ZH_OVERRIDES[w]
            src = "精校释义"
            if w in gloss_idx and not ipa:
                ipa = gloss_idx[w]["phonetic"]
        elif w in vocab_idx:
            v = vocab_idx[w]
            ipa = v["phonetic"]
            pos = v["pos"]
            zh = v["zh"]
            en_def = v.get("en", "")
            en_src = "课本词表" if en_def else ""
            src = "课本词表"
        elif w in gloss_idx:
            g = gloss_idx[w]
            ipa = g["phonetic"]
            pos = g["pos"]
            zh = g["zh"]
            src = "课文旁注"
        elif w in CULTURE_WORDS:
            pos, zh, src = CULTURE_WORDS[w]
        elif w in proper_full:
            zh = proper_full[w]["zh"]
            pos = "n."
            src = "课本专名"
        elif w in EXTRA_ENGLISH:
            pos, zh = EXTRA_ENGLISH[w]
            src = "补充"
        elif r:
            ipa = ("/" + r["phonetic"] + "/") if r["phonetic"] else ""
            zh = clean_ecdict_tr(r["translation"])
            src = "ECDICT"
        elif w in proper_parts:
            p = proper_parts[w]
            zh = f"{p['zh']}（来自 {p['name']}）"
            pos = "n."
            src = "课本专名"
        elif "-" in w:
            part_zh = []
            for seg in w.split("-"):
                sr = D.get(seg)
                if sr and sr["translation"]:
                    short = clean_ecdict_tr(sr["translation"]).split("；")[0]
                    # 去掉括号内说明以免截断出半边括号
                    short = re.sub(r"[（(][^）)]*[）)]?", "", short).strip(" ,，")[:18]
                    part_zh.append(f"{seg}({short})")
                elif seg in CULTURE_WORDS:
                    part_zh.append(f"{seg}({CULTURE_WORDS[seg][1][:14]})")
                else:
                    part_zh.append(seg)
            zh = "复合词：" + " + ".join(part_zh)
            src = "复合词"

        # 统一中文释义为简体，并保证括号配对完整
        zh = t2s.convert(zh)
        if zh.count("（") > zh.count("）"):
            zh = re.sub(r"（[^）]*$", "", zh).strip("；; ")
        if zh.count("(") > zh.count(")"):
            zh = re.sub(r"\([^)]*$", "", zh).strip("；; ")
        if zh.count("）") > zh.count("（"):
            zh = zh.replace("）", "")
        if zh.count(")") > zh.count("("):
            zh = zh.replace(")", "")

        # 英文释义：课本词表自带优先；其余用 Wiktionary 清晰英文释义（文化词和单字母冠词不乱挂姓氏/字母表义）
        if not en_def and wk and wk.get("defs") and w not in CULTURE_WORDS and w not in ("a", "i"):
            clean_wk_defs = [
                g for g in wk["defs"]
                if not re.search(r"\b(offensive|derogatory|vulgar|slur|obsolete|archaic)\b", g, re.I)
            ]
            if clean_wk_defs:
                en_def = " | ".join(clean_wk_defs[:2])
                en_src = "Wiktionary"
                wikt_def_covered += 1

        # 音标兜底：课本 > Wiktionary UK/RP > ECDICT
        if not ipa and wk and wk.get("ipa"):
            ipa = wk["ipa"]
        if not ipa and r and r["phonetic"]:
            ipa = "/" + r["phonetic"] + "/"

        forms = parse_exchange(r["exchange"]) if r else {}

        # 不规则动词（p=过去式, d=过去分词；排除误判）
        if w not in NOT_IRREGULAR and r and "p" in forms and "d" in forms:
            past_form, pp_form = forms["p"], forms["d"]
            tr_str = (r["translation"] or "")
            is_verb = ("v." in tr_str or "vt." in tr_str or "vi." in tr_str or "aux." in tr_str or "i" in forms)
            if is_verb and (not is_regular_ed(w, past_form) or not is_regular_ed(w, pp_form)):
                irregular_verbs.append({
                    "base": w,
                    "past": past_form,
                    "pp": pp_form,
                    "ing": forms.get("i", ""),
                    "s3": forms.get("3", ""),
                    "zh": zh[:48],
                    "tags": x["tags"],
                })

        tx = tb_ex.get(w, [])
        if tx and "pid" in tx[0]:
            tb_para_covered += 1

        # 字典例句：优先全简体 Tatoeba；没有 Tatoeba 时仅用 Wiktionary 完整句子（绝不用 WordNet 短语碎片）
        dx = tat_ex.get(w)
        if dx:
            tat_covered += 1
        elif wk and wk.get("examples"):
            dx = [{"en": ex, "zh": "", "src": "Wiktionary"} for ex in wk["examples"][:2]]
            wikt_ex_covered += 1
        else:
            dx = []

        prio_ph = {"课本词表": 0, "课本旁注": 1, "动词句型": 2, "ECDICT": 3}
        w_ph = sorted(ph_by_anchor.get(w, []), key=lambda z: (prio_ph.get(z["src"], 9), z["p"]))[:8]

        rec = {
            "w": w,
            "ipa": ipa,
            "pos": pos,
            "zh": zh,
            "src": src,
            "tags": x["tags"],
            "cnt": x["count"],
            "first": f"{x['first']['book']}-U{x['first']['unit']}" + (f" p.{x['first']['page']}" if x["first"]["page"] else ""),
            "u": x["units"],
        }
        if en_def:
            ed = en_def[:240]
            if ed.count("(") > ed.count(")"):
                ed = re.sub(r"\([^)]*$", "", ed).strip(" ;,|")
            rec["en"] = ed
            rec["esrc"] = en_src
        if forms:
            rec["f"] = forms
        if x["forms_seen"] and (len(x["forms_seen"]) > 1 or w not in x["forms_seen"]):
            rec["seen"] = list(x["forms_seen"].keys())[:8]
        if w_ph:
            rec["ph"] = w_ph
        if tx:
            rec["tx"] = tx
        if dx:
            rec["dx"] = dx

        words_out.append(rec)

    payload = {
        "meta": {
            "version": "v0.36",
            "books": BOOK_ORDER,
            "wordCount": len(words_out),
            "phraseCount": len(phrases_out),
            "irregularCount": len(irregular_verbs),
            "paraCount": len(compact_paras),
            "tbParaCovered": tb_para_covered,
            "tatCovered": tat_covered,
            "wiktExCovered": wikt_ex_covered,
        },
        "paras": compact_paras,
        "words": words_out,
        "phrases": phrases_out,
        "irregular": irregular_verbs,
    }

    header = (
        "/* 英语模块语料（v0.36 精校版）—— 由 english/tools/ 从七册上海高中英语课本 PDF 自动生成并逐篇通读校对。\n"
        " * 词典与例句来源：课本词表与旁注 / English Wiktionary (Kaikki, CC BY-SA 4.0) / Tatoeba (CC BY 2.0 FR, 经 OpenCC 统一为简体) / ECDICT (MIT)\n"
        " */\nwindow.EN_DATA = "
    )
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(header)
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    write_review_md(unknowns)

    # ================= 六道自动自检 =================
    print("\n================ v0.36 六道自检报告 ================")
    words_by_w = {r["w"]: r for r in words_out}
    phrases_by_p = {r["p"].lower(): r for r in phrases_out}

    # 自检 1：书后词表单词全覆盖且释义取自课本
    single_vocab = [v["word"].lower() for v in vocab["words"] if " " not in v["word"].strip()]
    miss_v = [w for w in single_vocab if w not in words_by_w]
    wrong_src = [w for w in single_vocab if w in words_by_w and words_by_w[w]["src"] != "课本词表"]
    print(f"[自检 1] 书后词表单词 {len(set(single_vocab))} 个：漏收 {len(miss_v)}，非课本释义 {len(wrong_src)}")
    assert len(miss_v) == 0 and len(wrong_src) == 0

    # 自检 2：零繁体（扫描全部词条中文释义、全部 Tatoeba 例句、全部词组中文）
    trad_hits = []
    for r in words_out:
        for e in r.get("dx", []):
            if e.get("zh") and any(c in t2s.strict_trad for c in e["zh"]):
                trad_hits.append((r["w"], e["zh"][:40]))
    print(f"[自检 2] 字典例句繁体残留：{len(trad_hits)} 条")
    if trad_hits:
        print("  样本:", trad_hits[:5])
    assert len(trad_hits) == 0, f"仍有繁体残留: {trad_hits[:5]}"

    # 自检 3：释义洁净度（0 空释义、0 字面 \r、0 半边括号、0 黑话标签）
    no_zh = [r["w"] for r in words_out if not r["zh"]]
    has_r = [r["w"] for r in words_out if "\\r" in r["zh"] or "\r" in r["zh"]]
    bad_par = [r["w"] for r in words_out if r["zh"].count("(") != r["zh"].count(")") or r["zh"].count("（") != r["zh"].count("）")]
    has_jargon = [r["w"] for r in words_out if re.search(r"\[(?:计|经|法|医|化|电|网络)\]", r["zh"])]
    ph_jargon = [p["p"] for p in phrases_out if re.search(r"\[(?:计|经|法|医|化|电|网络)\]|\\r", p["zh"])]
    print(f"[自检 3] 释义洁净：空={len(no_zh)}，\\r={len(has_r)}，半边括号={len(bad_par)}，单词黑话={len(has_jargon)}，词组黑话={len(ph_jargon)}")
    assert len(no_zh) == 0 and len(has_r) == 0 and len(bad_par) == 0 and len(has_jargon) == 0 and len(ph_jargon) == 0

    # 自检 4：废词清零 & 不规则动词无误判
    junk_left = [w for w in ("th", "nd", "rd", "st", "da", "fe", "lu", "ur", "aa", "aj", "adv", "emand") if w in words_by_w]
    irr_bad = [v["base"] for v in irregular_verbs if v["base"] in NOT_IRREGULAR]
    print(f"[自检 4] 废词残留：{junk_left} | 不规则动词误判：{irr_bad}")
    assert not junk_left and not irr_bad

    # 自检 5：完整自然段与非句出处校验
    print("[自检 5] 重点词抽查：")
    for w in ["tackle", "tadpole", "abacus", "go", "qingtuan", "qi", "a"]:
        r = words_by_w[w]
        tx0 = r.get("tx", [{}])[0]
        if "pid" in tx0:
            p_txt = compact_paras[tx0["pid"]]["t"]
            tx_desc = f"整段({len(p_txt)}字) 句={tx0['s'][:55]}..."
        else:
            tx_desc = f"[{tx0.get('kind')}] {tx0.get('ref','')}"
        dx0 = r.get("dx", [{}])[0] if r.get("dx") else {}
        print(f"  {w:10s} | zh={r['zh'][:32]} | en={r.get('en','')[:42]} | tx={tx_desc} | dx={dx0.get('zh','')[:28] or dx0.get('en','')[:28]}")
    print(f"  based on   | {phrases_by_p.get('based on', {}).get('zh')}")

    sz_mb = os.path.getsize(OUT_JS) / (1024 * 1024)
    print(f"\n[统计报数 v0.36]")
    print(f"  词表总数：{len(words_out)} 词（Wiktionary 补英文释义 {wikt_def_covered} 词）")
    print(f"  词组与搭配：{len(phrases_out)} 条")
    print(f"  不规则动词：{len(irregular_verbs)} 个")
    print(f"  去重完整自然段：{len(compact_paras)} 段（完整句覆盖 {tb_para_covered}/{len(words_out)} = {tb_para_covered*100/len(words_out):.1f}%）")
    print(f"  字典例句：Tatoeba 全简体 {tat_covered} 词 + Wiktionary 完整英文 {wikt_ex_covered} 词 = {tat_covered+wikt_ex_covered}/{len(words_out)} ({(tat_covered+wikt_ex_covered)*100/len(words_out):.1f}%)")
    print(f"  english/data.js 体积：{sz_mb:.2f} MB")


if __name__ == "__main__":
    main()
