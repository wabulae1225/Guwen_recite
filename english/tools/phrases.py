#!/usr/bin/env python3
"""
第三步：提取七册课本里的词组、固定搭配和常见动词句型（like to do / like doing 等）。

三个来源：
  1. 课本词表的 Phrases 栏 + 课文旁注里的多词表达（最可靠，全部保留）
  2. 正文 n-gram（2~5 词）按原形匹配 ECDICT 多词词条，再用规则滤掉纯语法组合（如 the world, in this, to be）
  3. 常见动词句型统计（正文里实际出现的 verb + to do / verb + doing / verb + prep 搭配）

产物：
  english/extract/parsed/phrases.json
"""
import csv, json, os, re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARSED = os.path.join(ROOT, "extract", "parsed")
ECDICT_PATH = os.path.join(HERE, "cache", "ecdict.csv")

BOOK_ORDER = ["C1", "C2", "C3", "NC1", "NC2", "NC3", "NC4"]
BOOK_RANK = {b: i for i, b in enumerate(BOOK_ORDER)}

# 纯功能词（用于过滤 ECDICT 里 "the world" / "in this" / "to be" / "a good" 这类非词组噪音）
STOP = {
    "a", "an", "the", "this", "that", "these", "those",
    "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us", "them",
    "my", "your", "his", "its", "our", "their",
    "is", "am", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did",
    "will", "would", "shall", "should", "can", "could", "may", "might", "must",
    "and", "or", "but", "if", "so", "than", "as", "not", "no",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "about", "into", "over", "after", "before", "under", "between", "through", "up", "down", "out", "off",
    "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
    "there", "here", "then", "also", "just", "very", "more", "most", "some", "any", "all", "each", "every", "both", "many", "much", "other", "another", "such", "own",
}

# 明确排除的伪词组（虽在 ECDICT 里有条目，但只是普通语法组合）
NOISE_PHRASES = {
    "to be", "to do", "there are", "there is", "have been", "would be", "will be", "can be", "may be", "must be", "should be", "could be",
    "the world", "the same", "the way", "the last", "the first", "the most", "the best", "the other", "the next", "the end", "the time", "the past", "the future",
    "in this", "in the", "of the", "on the", "to the", "for the", "at the", "by the", "from the", "with the", "and then", "all the", "one of", "part of", "a good", "a new", "a great", "a big", "a small", "a long", "a little", "a few",
    "work in", "want to", "going to", "like to", "need to", "have to", "how to", "why not", "able to", "try to", "used to", "get to", "go to", "come to", "back to",
    "it is", "this is", "that is", "you are", "we are", "they are", "he is", "she is", "i am", "i have", "you have", "we have", "they have",
    "do you", "are you", "can you", "have you", "did you", "will you", "would you", "could you", "if you", "when you", "as you", "for you", "with you", "to you",
    "in a", "on a", "for a", "as a", "of a", "with a", "at a", "to a", "from a", "by a", "is a", "was a", "be a", "has a", "have a",
    "of his", "in his", "to his", "with his", "on his", "of her", "in her", "of their", "in their", "of our", "in our", "of my", "in my", "of your", "in your",
    "more than", "less than", "other than", "rather than", "better than", "so that", "such that", "even if", "as if", "only if", "if not", "or not", "not only", "as well",
    "at all", "after all", "above all", "first of all", "in fact", "of course", "for example", "such as", "a lot", "a lot of", "lot of", "kind of", "sort of", "out of",
}
# 上面最后一行其实是很实用的高中词组，把真正有用的从噪音里移出来：
KEEP_HIGH_VALUE = {
    "used to", "be able to", "more than", "rather than", "so that", "even if", "as if", "not only", "as well", "as well as",
    "at all", "after all", "above all", "first of all", "in fact", "of course", "for example", "such as", "a lot of", "kind of", "sort of", "out of",
    "in pairs", "in groups", "work in pairs", "work in groups", "according to", "based on", "focus on", "talk about", "think of", "listen to", "look at", "look for", "look forward to",
    "take part in", "over the moon", "be over the moon", "down in the dumps", "in common", "in other words", "no matter", "even though", "pay for", "care about", "worried about", "afraid of", "proud of", "ashamed of", "keen on", "talk back", "get up", "send in", "make into",
}
NOISE_PHRASES -= KEEP_HIGH_VALUE

# 常见动词搭配句型（高中核心：to do vs doing，结合课文实测统计）
VERB_PATTERNS = [
    ("like to do / like doing", "like", "喜欢做某事（to do 偏一次性选择，doing 偏习惯爱好）"),
    ("love to do / love doing", "love", "热爱做某事"),
    ("remember to do / remember doing", "remember", "记得去做（未做）/ 记得做过（已做）"),
    ("forget to do / forget doing", "forget", "忘记去做（未做）/ 忘记做过（已做）"),
    ("stop to do / stop doing", "stop", "停下来去做另一件事 / 停止正在做的事"),
    ("try to do / try doing", "try", "尽力做某事 / 尝试做某事"),
    ("mean to do / mean doing", "mean", "打算做某事 / 意味着做某事"),
    ("regret to do / regret doing", "regret", "遗憾地去做（常接 say/tell）/ 后悔做过"),
    ("go on to do / go on doing", "go", "接着做另一件事 / 继续做同一件事"),
    ("used to do / be used to doing", "use", "过去常常做 / 习惯于做"),
    ("decide to do", "decide", "决定做某事"),
    ("manage to do", "manage", "设法做成某事"),
    ("refuse to do", "refuse", "拒绝做某事"),
    ("afford to do", "afford", "负担得起做某事"),
    ("fail to do", "fail", "未能做某事"),
    ("tend to do", "tend", "往往会；倾向于做某事"),
    ("pretend to do", "pretend", "假装做某事"),
    ("offer to do", "offer", "主动提出做某事"),
    ("promise to do", "promise", "承诺做某事"),
    ("expect to do", "expect", "期待；预计做某事"),
    ("encourage sb to do", "encourage", "鼓励某人做某事"),
    ("allow sb to do / allow doing", "allow", "允许某人做 / 允许做"),
    ("advise sb to do / advise doing", "advise", "建议某人做 / 建议做"),
    ("enjoy doing", "enjoy", "享受；喜欢做某事"),
    ("avoid doing", "avoid", "避免做某事"),
    ("finish doing", "finish", "完成做某事"),
    ("keep doing", "keep", "一直做某事"),
    ("mind doing", "mind", "介意做某事"),
    ("suggest doing", "suggest", "建议做某事"),
    ("consider doing", "consider", "考虑做某事"),
    ("admit doing", "admit", "承认做过某事"),
    ("imagine doing", "imagine", "想象做某事"),
    ("practise doing", "practise", "练习做某事"),
    ("risk doing", "risk", "冒险做某事"),
    ("can't help doing", "help", "情不自禁做某事"),
    ("look forward to doing", "look", "期待做某事（to 是介词，后接动名词）"),
    ("be worth doing", "worth", "值得做某事（主动表被动）"),
    ("have difficulty (in) doing", "difficulty", "做某事有困难"),
    ("spend time (in) doing", "spend", "花时间做某事"),
    ("prevent sb (from) doing", "prevent", "阻止某人做某事"),
]


def load_ecdict_lemmas():
    """ECDICT 仅在后台用于课文词形归原形（页面不展示任何 ECDICT 词条或释义）。"""
    lemma_map = {}
    with open(ECDICT_PATH, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lw = r["word"].strip().lower()
            if " " in lw:
                continue
            ex = r["exchange"]
            if ex:
                for part in ex.split("/"):
                    if part.startswith("0:"):
                        base = part[2:].lower()
                        if base and base != lw:
                            lemma_map.setdefault(lw, base)
    return lemma_map


PHRASE_OVERRIDES = {
    "based on": ("基于；以……为基础", "using something as the foundation or starting point"),
    "end result": ("最终结果；结局", "a result of a series of events or a long process"),
}


def pick_anchor(phrase, lemma_map=None, word_set=None):
    """为词组挑一个核心锚点词（优先归回原形且命中词表），确保点击词组能跳到对应词卡。"""
    toks = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", phrase.lower())
    skip = STOP | {"sb", "sth", "somebody", "something", "someone", "one", "one's", "oneself", "do", "doing"}
    content = [t for t in toks if t not in skip]
    cands = content + [t for t in toks if t not in content]
    if word_set:
        for t in cands:
            if t in word_set:
                return t
            lm = lemma_map.get(t, t) if lemma_map else t
            if lm in word_set:
                return lm
            # 常见规则词尾尝试（based -> base, times -> time, things -> thing, going -> go）
            for suf in ("s", "es", "ed", "d", "ing"):
                if t.endswith(suf) and len(t) > len(suf) + 2:
                    stem = t[:-len(suf)]
                    if stem in word_set:
                        return stem
                    if (stem + "e") in word_set:
                        return stem + "e"
    if content:
        t0 = content[0]
        return lemma_map.get(t0, t0) if lemma_map else t0
    return toks[0] if toks else ""


def is_good_oald_phrase(g):
    if g in KEEP_HIGH_VALUE:
        return True
    if g in NOISE_PHRASES or g in {"wi fi", "i go"}:
        return False
    toks = g.split()
    if len(toks) < 2 or len(toks) > 5:
        return False
    # 排除练习选项字母误匹配（c a / d a / e g / p m / e learning / t shirt 等含非 a/i 的单字母词）
    if any(len(t) == 1 and t not in ("a", "i") for t in toks):
        return False
    if len(toks) == 2 and all(t in STOP for t in toks):
        return False
    if len(toks) == 2 and toks[0] in {"the", "a", "an", "this", "that", "my", "your", "his", "her", "our", "their", "its", "some", "any", "each", "every"}:
        return False
    if len(toks) == 2 and toks[0] == "be" and toks[1] in STOP:
        return False
    return True


def main():
    import sys
    sys.path.insert(0, HERE)
    from oald import OALDDict

    lemma_map = load_ecdict_lemmas()
    od = OALDDict()
    oald_multi = od.all_multiword_keys()
    oald_multi |= set(PHRASE_OVERRIDES.keys())
    print(f"牛津多词词头候选：{len(oald_multi)} 条")

    body = json.load(open(os.path.join(PARSED, "body.json"), encoding="utf-8"))
    vocab = json.load(open(os.path.join(PARSED, "vocab.json"), encoding="utf-8"))
    glosses = json.load(open(os.path.join(PARSED, "glosses.json"), encoding="utf-8"))
    word_stats = json.load(open(os.path.join(PARSED, "word_stats.json"), encoding="utf-8"))
    word_set = {x["word"] for x in word_stats}

    phrases = {}  # key: lower phrase

    def add_phrase(ph, zh, source, en="", book="", unit=0, count=0):
        ph_clean = re.sub(r"\s+", " ", ph.strip())
        if ph_clean == "Generation Z Z":
            ph_clean = "Generation Z"
            if zh.startswith("世代"):
                zh = "Z " + zh
        k = ph_clean.lower()
        if not k or " " not in k:
            return
        if k not in phrases:
            phrases[k] = {
                "phrase": ph_clean,
                "zh": zh,
                "en": en,
                "source": source,
                "anchor": pick_anchor(k, lemma_map, word_set),
                "count": count,
                "units": set(),
                "examples": [],
            }
        rec = phrases[k]
        if book and unit:
            rec["units"].add(f"{book}-U{unit}")
        # 优先级：课本词表 > 课本旁注 > 动词句型 > 牛津高阶
        prio = {"课本词表": 4, "课本旁注": 3, "动词句型": 2, "牛津高阶": 1}
        if prio.get(source, 0) > prio.get(rec["source"], 0):
            rec["source"] = source
            if zh:
                rec["zh"] = zh
            if en:
                rec["en"] = en
        elif not rec["en"] and en:
            rec["en"] = en

    # 来源 1a：课本词表 Phrases + 词表里的多词词条
    for p in vocab["phrases"]:
        add_phrase(p["phrase"], p["zh"], "课本词表", en=p.get("en", ""), book=p["book"], unit=p["unit"])
    for w in vocab["words"]:
        if " " in w["word"].strip():
            add_phrase(w["word"], w["zh"], "课本词表", en=w.get("en", ""), book=w["book"], unit=w["unit"])

    # 来源 1b：课文旁注里的多词表达
    for g in glosses:
        if " " in g["word"].strip():
            add_phrase(g["word"], g["zh"], "课本旁注", book=g["book"], unit=g["unit"])

    # 为课内词组补充牛津英文释义（如课本只给了中文）
    for k, rec in phrases.items():
        if not rec["en"]:
            info = od.lookup_phrase(k)
            if info and info.get("en"):
                rec["en"] = info["en"]

    # 来源 2：正文 n-gram 按原形匹配牛津高阶多词条目（习语 / 短语动词 / 固定短语）
    hits = defaultdict(int)
    hit_units = defaultdict(set)
    hit_sents = defaultdict(list)

    for page in body:
        bk, u, pg = page["book"], page["unit"], page["page"]
        u_tag = f"{bk}-U{u}"
        for p_obj in page["paras"]:
            para = p_obj["text"] if isinstance(p_obj, dict) else p_obj
            is_rd = p_obj.get("reading", page["is_reading"]) if isinstance(p_obj, dict) else page["is_reading"]
            sents = re.split(r"(?<=[.!?])\s+", para)
            for sent in sents:
                if len(sent) < 16 or len(sent) > 260 or not re.search(r"[.!?\"”]$", sent.strip()):
                    continue
                raw_toks = re.findall(r"(?<![0-9])[A-Za-z]+(?:['’][A-Za-z]+)?", sent.replace("’", "'"))
                low_toks = [t.lower() for t in raw_toks]
                lem_toks = [lemma_map.get(t, t) for t in low_toks]
                n_tok = len(low_toks)
                for n in range(2, 6):
                    for i in range(n_tok - n + 1):
                        g_raw = " ".join(low_toks[i:i + n])
                        g_lem = " ".join(lem_toks[i:i + n])
                        matched = None
                        if g_raw in oald_multi:
                            matched = g_raw
                        elif g_lem in oald_multi:
                            matched = g_lem
                        elif n >= 2 and lem_toks[i] != low_toks[i]:
                            g_head = lem_toks[i] + " " + " ".join(low_toks[i + 1:i + n])
                            if g_head in oald_multi:
                                matched = g_head
                        if matched and is_good_oald_phrase(matched):
                            hits[matched] += 1
                            hit_units[matched].add(u_tag)
                            if len(hit_sents[matched]) < 2 and sent not in [x["en"] for x in hit_sents[matched]]:
                                hit_sents[matched].append({"en": sent, "loc": f"{u_tag} p.{pg}", "reading": is_rd})

    oald_added = 0
    for g, cnt in hits.items():
        toks = g.split()
        if cnt >= 2 or len(toks) >= 3 or g in KEEP_HIGH_VALUE or g in phrases:
            if g in PHRASE_OVERRIDES:
                zh_tr, en_tr = PHRASE_OVERRIDES[g]
            else:
                info = od.lookup_phrase(g)
                if not info or not info.get("zh"):
                    continue
                zh_tr, en_tr = info["zh"], info.get("en", "")
            add_phrase(g, zh_tr, "牛津高阶", en=en_tr, count=cnt)
            phrases[g]["count"] = max(phrases[g]["count"], cnt)
            phrases[g]["units"].update(hit_units[g])
            if not phrases[g]["examples"]:
                phrases[g]["examples"] = hit_sents[g]
            oald_added += 1

    # 来源 3：常见动词句型
    for pat, anchor, zh in VERB_PATTERNS:
        k = pat.lower()
        phrases[k] = {
            "phrase": pat,
            "zh": zh,
            "en": "",
            "source": "动词句型",
            "anchor": anchor,
            "count": 0,
            "units": set(),
            "examples": [],
        }

    od.close()

    # 输出排序（按字母序）
    out = []
    src_cnt = defaultdict(int)
    for k in sorted(phrases.keys()):
        rec = phrases[k]
        rec["units"] = sorted(rec["units"], key=lambda s: (BOOK_RANK[s.split("-")[0]], int(s.split("U")[1])))
        src_cnt[rec["source"]] += 1
        out.append(rec)

    json.dump(out, open(os.path.join(PARSED, "phrases.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"词组与搭配合计：{len(out)} 条，来源分布：{dict(src_cnt)}")
    for q in ["be over the moon", "over the moon", "down in the dumps", "look forward to", "take part in", "based on"]:
        hit = next((x for x in out if x["phrase"].lower() == q), None)
        print(f"  抽查 {q:20s} ->", (hit["source"] + " | " + hit["zh"][:40]) if hit else "未命中")


if __name__ == "__main__":
    main()
