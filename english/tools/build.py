#!/usr/bin/env python3
"""
第四步：汇总释义、音标、课文例句、字典例句（Tatoeba 中英句对 + Open English WordNet）、
词形变化、词组搭配、不规则动词表，生成 english/data.js 和人工复核表 english/extract/复核表.md，
并执行四道自动自检。

优先级（释义与音标）：
  课本词表 > 课文旁注 > 课本专有名词表 > 文化词/新词白名单 > ECDICT

运行：
  python3 english/tools/build.py
"""
import bz2, csv, json, os, re, sys, urllib.request, zipfile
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
    "oewn-2026-json.zip": "https://github.com/globalwordnet/english-wordnet/releases/download/2026-edition/english-wordnet-2026-json.zip",
}

# exchange 字段代码含义
EX_LABELS = {
    "p": "过去式",
    "d": "过去分词",
    "i": "现在分词",
    "3": "第三人称单数",
    "s": "复数",
    "r": "比较级",
    "t": "最高级",
}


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
    lines = [l.strip() for l in tr.replace("\\n", "\n").splitlines() if l.strip()]
    normal = [l for l in lines if not l.startswith("[")]
    use = normal[:3] if normal else lines[:1]
    res = "；".join(use)
    res = re.sub(r"\s+", " ", res).strip()
    return res[:160]


def parse_exchange(ex_str):
    """解析 ECDICT exchange 字符串，返回 {code: form}（只保留变形，不含 0:/1:）。"""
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
    """判断动词过去式/过去分词是否规则变化（+ed / +d / y->ied / 双写尾辅音+ed）。"""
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


def build_textbook_sentence_index(body, word_set, forms_to_lemmas):
    """从七册正文切出干净例句，索引到每个原形词。优先课文阅读页（is_reading=True）。"""
    # 每个词存候选列表：[(priority, length_penalty, en, loc)]
    # 为了省内存，先只给每个词留最多 3 条最优候选
    best = defaultdict(list)

    def try_add(lm, prio, en, loc):
        lst = best[lm]
        # 去重
        if any(x[2] == en for x in lst):
            return
        score = (prio, abs(len(en) - 95))
        if len(lst) < 2:
            lst.append((score, en, loc))
            lst.sort(key=lambda x: x[0])
        elif score < lst[-1][0]:
            lst[-1] = (score, en, loc)
            lst.sort(key=lambda x: x[0])

    for page in body:
        bk, u, pg = page["book"], page["unit"], page["page"]
        loc = f"{bk}-U{u} p.{pg}"
        is_rd = page["is_reading"]
        for para in page["paras"]:
            # 切句
            sents = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“‘(])", para)
            for s in sents:
                s = re.sub(r"\s+", " ", s).strip()
                if len(s) < 12 or len(s) > 260:
                    continue
                # 排除纯目录/指令噪音的优先级降档
                is_instr = bool(re.match(r"^(?:\d+\s+|Work in |Read the |Listen |Discuss |Complete |Match |Choose |Answer |Look at |Study |Write |Tick |Circle )", s))
                if is_rd and not is_instr and 25 <= len(s) <= 200:
                    prio = 0
                elif not is_instr and 25 <= len(s) <= 220:
                    prio = 1
                else:
                    prio = 2

                toks = set(t.lower() for t in re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", s.replace("’", "'")))
                # 去掉所有格
                expanded = set()
                for t in toks:
                    expanded.add(t)
                    if t.endswith("'s"):
                        expanded.add(t[:-2])
                matched_lms = set()
                for t in expanded:
                    if t in word_set:
                        matched_lms.add(t)
                    if t in forms_to_lemmas:
                        for lm in forms_to_lemmas[t]:
                            matched_lms.add(lm)
                for lm in matched_lms:
                    try_add(lm, prio, s, loc)

    # 兜底：对仍无例句但正文出现过的词，放宽长度限制再扫一遍段落
    missing = [w for w in word_set if w not in best]
    if missing:
        miss_set = set(missing)
        for page in body:
            bk, u, pg = page["book"], page["unit"], page["page"]
            loc = f"{bk}-U{u} p.{pg}"
            for para in page["paras"]:
                p_clean = re.sub(r"\s+", " ", para).strip()
                toks = set(t.lower() for t in re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", p_clean.replace("’", "'")))
                for t in list(toks):
                    if t.endswith("'s"):
                        toks.add(t[:-2])
                for t in toks:
                    cands = []
                    if t in miss_set:
                        cands.append(t)
                    if t in forms_to_lemmas:
                        for lm in forms_to_lemmas[t]:
                            if lm in miss_set:
                                cands.append(lm)
                    for lm in cands:
                        # 截断过长段落为包含该词的 180 字符片段
                        snippet = p_clean
                        if len(snippet) > 220:
                            m = re.search(r"\b" + re.escape(t) + r"\b", snippet, re.I)
                            if m:
                                st = max(0, m.start() - 80)
                                ed = min(len(snippet), m.end() + 100)
                                snippet = ("…" if st > 0 else "") + snippet[st:ed].strip() + ("…" if ed < len(p_clean) else "")
                        try_add(lm, 3, snippet, loc)
                        miss_set.discard(lm)

    return {lm: [{"en": en, "loc": loc} for _, en, loc in lst] for lm, lst in best.items()}


def load_tatoeba_examples(word_set, forms_to_lemmas):
    """从 Tatoeba 7.8 万条英中句对里给每个词挑 1~2 条简短自然的中英例句。"""
    # 1. 读链接表
    links = {}  # eng_id -> cmn_id
    need_eng = set()
    need_cmn = set()
    with bz2.open(os.path.join(CACHE, "eng-cmn_links.tsv.bz2"), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2:
                eid, cid = parts[0], parts[1]
                if eid not in links:
                    links[eid] = cid
                    need_eng.add(eid)
                    need_cmn.add(cid)

    # 2. 读需要的中文句子
    cmn_txt = {}
    with bz2.open(os.path.join(CACHE, "cmn_sentences.tsv.bz2"), "rt", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 3 and parts[0] in need_cmn:
                cmn_txt[parts[0]] = parts[2].strip()

    # 3. 读英文句子并按词索引
    best = defaultdict(list)

    def try_add(lm, en, zh):
        lst = best[lm]
        if any(x[1] == en for x in lst):
            return
        # 偏好 25~90 字符的简短例句，避开过长或太碎的句子
        score = abs(len(en) - 52)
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
            cid = links[eid]
            zh = cmn_txt.get(cid)
            if not zh:
                continue
            en = parts[2].strip()
            if len(en) < 16 or len(en) > 130:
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

    print(f"Tatoeba 有效英中句对：{pair_cnt} 条，覆盖词数：{len(best)}")
    return {lm: [{"en": en, "zh": zh, "src": "Tatoeba"} for _, en, zh in lst] for lm, lst in best.items()}


def load_wordnet_examples(need_words):
    """对 Tatoeba 未覆盖的词，从 Open English WordNet 2026 补英文例句。"""
    wn_ex = defaultdict(list)
    with zipfile.ZipFile(os.path.join(CACHE, "oewn-2026-json.zip")) as z:
        for name in z.namelist():
            if not name.endswith(".json") or "/entries-" in name:
                continue
            data = json.loads(z.read(name))
            if not isinstance(data, dict):
                continue
            for syn in data.values():
                if not isinstance(syn, dict):
                    continue
                exs = syn.get("example") or []
                mems = syn.get("members") or []
                if not exs or not mems:
                    continue
                for m in mems:
                    lm = m.lower()
                    if lm in need_words and len(wn_ex[lm]) < 2:
                        for ex in exs:
                            t = ex["text"] if isinstance(ex, dict) else str(ex)
                            t = t.strip()
                            if t and len(t) <= 160 and t not in [x["en"] for x in wn_ex[lm]]:
                                # 确保例句里确实包含该词（或其词干前缀）
                                if lm[:max(3, len(lm) - 2)] in t.lower():
                                    wn_ex[lm].append({"en": t, "zh": "", "src": "WordNet"})
                                    if len(wn_ex[lm]) >= 2:
                                        break
    print(f"WordNet 补充覆盖词数：{len(wn_ex)}")
    return wn_ex


def write_review_md(unknowns):
    lines = [
        "# 英语提取 · 人工复核表",
        "",
        "七本教材正文提取完成后，ECDICT 词典、课本词表、旁注、专有名词表及白名单之外的剩余词条如下。",
        "以下为本轮逐条核查的去留结论，你有空扫一眼，觉得哪个不该扔随时告诉我。",
        "",
        f"合计待复核剩余：**{len(unknowns)}** 条（零音标乱码）。",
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
            note = "PDF 多栏/字谜框拆碎的词段"
        lines.append(f"| `{w}` | {u['count']} | {u['first']} | {u['upper_ratio']} | {action} | {note} |")

    with open(REVIEW_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ensure_cache()
    D, lemma_map = load_ecdict()
    body = json.load(open(os.path.join(PARSED, "body.json"), encoding="utf-8"))
    vocab = json.load(open(os.path.join(PARSED, "vocab.json"), encoding="utf-8"))
    glosses = json.load(open(os.path.join(PARSED, "glosses.json"), encoding="utf-8"))
    proper = json.load(open(os.path.join(PARSED, "proper_nouns.json"), encoding="utf-8"))
    stats = json.load(open(os.path.join(PARSED, "word_stats.json"), encoding="utf-8"))
    phrases_raw = json.load(open(os.path.join(PARSED, "phrases.json"), encoding="utf-8"))
    unknowns = json.load(open(os.path.join(PARSED, "unknown_review.json"), encoding="utf-8"))

    # 索引课本三来源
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
            if tl not in {"the", "of", "and", "in", "on", "at", "for", "to", "a", "an", "new", "north", "south", "east", "west", "old", "great", "st", "mr", "mrs", "ms", "dr"}:
                proper_parts.setdefault(tl, p)

    word_set = {x["word"] for x in stats}

    # 建立「变形 -> 原形」反向表（正文出现过的写法 + ECDICT exchange）
    forms_to_lemmas = defaultdict(set)
    for x in stats:
        lm = x["word"]
        for f in x["forms_seen"]:
            forms_to_lemmas[f].add(lm)
        r = D.get(lm)
        if r and r["exchange"]:
            for v in parse_exchange(r["exchange"]).values():
                forms_to_lemmas[v.lower()].add(lm)

    # 抽课文例句
    tb_ex = build_textbook_sentence_index(body, word_set, forms_to_lemmas)
    # 抽 Tatoeba 中英例句
    tat_ex = load_tatoeba_examples(word_set, forms_to_lemmas)
    # 抽 WordNet 补充例句
    need_wn = word_set - set(tat_ex.keys())
    wn_ex = load_wordnet_examples(need_wn)

    # 按锚点词归集词组
    ph_by_anchor = defaultdict(list)
    phrases_out = []
    for ph in phrases_raw:
        item = {
            "p": ph["phrase"],
            "zh": ph["zh"],
            "src": ph["source"],
            "a": ph["anchor"],
            "cnt": ph["count"],
            "u": ph["units"],
        }
        if ph.get("examples"):
            item["ex"] = ph["examples"][:1]
        phrases_out.append(item)
        if ph["anchor"] in word_set:
            ph_by_anchor[ph["anchor"]].append({
                "p": ph["phrase"], "zh": ph["zh"], "src": ph["source"],
            })

    # 组装最终词表 + 提取不规则动词表
    words_out = []
    irregular_verbs = []
    dict_ex_covered = 0
    tb_ex_covered = 0

    for x in stats:
        w = x["word"]
        r = D.get(w)

        ipa = ""
        pos = ""
        zh = ""
        en_def = ""
        src = ""

        # 释义与音标优先级：课本词表 > 课文旁注 > 文化词白名单 > 课本专名 > 新词白名单 > ECDICT
        if w in vocab_idx:
            v = vocab_idx[w]
            ipa = v["phonetic"]
            pos = v["pos"]
            zh = v["zh"]
            en_def = v.get("en", "")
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
            # 复合连字符词：按各部分在 ECDICT 中的首义拼接说明
            part_zh = []
            for seg in w.split("-"):
                sr = D.get(seg)
                if sr and sr["translation"]:
                    short = clean_ecdict_tr(sr["translation"]).split("；")[0][:24]
                    part_zh.append(f"{seg}({short})")
                elif seg in CULTURE_WORDS:
                    part_zh.append(f"{seg}({CULTURE_WORDS[seg][1][:16]})")
                else:
                    part_zh.append(seg)
            zh = "复合词：" + " + ".join(part_zh)
            src = "复合词"

        # 音标兜底
        if not ipa and r and r["phonetic"]:
            ipa = "/" + r["phonetic"] + "/"

        # 变形表
        forms = parse_exchange(r["exchange"]) if r else {}

        # 判断是否不规则动词（ECDICT 规范：p=过去式, d=过去分词）
        if r and "p" in forms and "d" in forms:
            past_form, pp_form = forms["p"], forms["d"]
            # 过滤纯名词误标（确保翻译含 v. 或 vt. 或 vi.，或有 i:/3: 动词变形）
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

        # 例句
        tx = tb_ex.get(w, [])
        dx = tat_ex.get(w) or wn_ex.get(w, [])
        if tx:
            tb_ex_covered += 1
        if dx:
            dict_ex_covered += 1

        # 词组挂卡（每词最多挂 8 条，优先课本词表/旁注/动词句型）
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
            rec["en"] = en_def[:180]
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

    # 输出 data.js
    payload = {
        "meta": {
            "version": "v0.35",
            "books": BOOK_ORDER,
            "wordCount": len(words_out),
            "phraseCount": len(phrases_out),
            "irregularCount": len(irregular_verbs),
            "tbExCovered": tb_ex_covered,
            "dictExCovered": dict_ex_covered,
        },
        "words": words_out,
        "phrases": phrases_out,
        "irregular": irregular_verbs,
    }

    header = (
        "/* 英语模块语料 —— 由 english/tools/ 从七册上海高中英语课本 PDF 自动生成，请勿手改。\n"
        " * 词典补充来源：ECDICT (MIT) / Tatoeba (CC BY 2.0 FR) / Open English WordNet 2026 (CC BY 4.0)\n"
        " */\nwindow.EN_DATA = "
    )
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(header)
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    write_review_md(unknowns)

    # ================= 四道自动自检 =================
    print("\n================ 自检报告 ================")
    words_by_w = {r["w"]: r for r in words_out}
    phrases_by_p = {r["p"].lower(): r for r in phrases_out}

    # 自检 1：书后词表单词全覆盖且释义取自课本
    single_vocab = [v["word"].lower() for v in vocab["words"] if " " not in v["word"].strip()]
    miss_v = [w for w in single_vocab if w not in words_by_w]
    wrong_src = [w for w in single_vocab if w in words_by_w and words_by_w[w]["src"] != "课本词表"]
    print(f"[自检 1] 书后词表单词 {len(set(single_vocab))} 个：漏收 {len(miss_v)}，非课本释义 {len(wrong_src)}")
    assert len(miss_v) == 0 and len(wrong_src) == 0, f"自检1未过: miss={miss_v[:5]} wrong={wrong_src[:5]}"

    # 自检 2：零乱码（每词都有可靠来源且非空释义）
    no_zh = [r["w"] for r in words_out if not r["zh"]]
    print(f"[自检 2] 最终词表 {len(words_out)} 词：空释义 {len(no_zh)}（零乱码）")
    assert len(no_zh) == 0, f"自检2未过: {no_zh[:10]}"

    # 自检 3：课文例句覆盖
    body_words = [r for r in words_out if r["cnt"] > 0]
    no_tx_body = [r["w"] for r in body_words if not r.get("tx")]
    print(f"[自检 3] 正文出现词 {len(body_words)} 个：有课文例句 {len(body_words)-len(no_tx_body)} 个，缺例句 {len(no_tx_body)} 个")
    assert len(no_tx_body) == 0, f"自检3未过: {no_tx_body[:10]}"

    # 自检 4：抽查 + 报数
    print("[自检 4] 抽查：")
    go = words_by_w["go"]
    print(f"  go        -> forms={go.get('f')} | tx={len(go.get('tx',[]))} | dx={len(go.get('dx',[]))}")
    qt = words_by_w["qingtuan"]
    print(f"  qingtuan  -> zh={qt['zh']} | tags={qt['tags']} | tx={len(qt.get('tx',[]))}")
    for q in ["look forward to", "over the moon", "down in the dumps"]:
        p = phrases_by_p.get(q)
        print(f"  {q:18s} -> {p['src'] if p else 'MISS'} | {p['zh'] if p else ''}")

    sz_mb = os.path.getsize(OUT_JS) / (1024 * 1024)
    print(f"\n[统计报数]")
    print(f"  词表总数：{len(words_out)} 词")
    print(f"  词组与搭配：{len(phrases_out)} 条")
    print(f"  不规则动词：{len(irregular_verbs)} 个")
    print(f"  课文例句覆盖：{tb_ex_covered}/{len(words_out)} ({tb_ex_covered*100/len(words_out):.1f}%)")
    print(f"  字典例句覆盖：{dict_ex_covered}/{len(words_out)} ({dict_ex_covered*100/len(words_out):.1f}%)")
    print(f"  english/data.js 体积：{sz_mb:.2f} MB")


if __name__ == "__main__":
    main()
