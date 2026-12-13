#!/usr/bin/env python3
"""
第二步：用哈希表统计七册正文里出现的所有不同单词，归回原形，并和课本词表/旁注/专名表/ECDICT 对齐。
已排除数字粘连的序数词后缀（20th/1st/2nd/3rd）和无效双字母碎片。

产物：
  english/extract/parsed/word_stats.json
  english/extract/parsed/unknown_review.json
"""
import csv, json, os, re, urllib.request
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARSED = os.path.join(ROOT, "extract", "parsed")
CACHE = os.path.join(HERE, "cache")
ECDICT_PATH = os.path.join(CACHE, "ecdict.csv")
ECDICT_URL = "https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv"

BOOK_ORDER = ["C1", "C2", "C3", "NC1", "NC2", "NC3", "NC4"]
BOOK_RANK = {b: i for i, b in enumerate(BOOK_ORDER)}

## 合法的 1~2 字母英文词与常用缩写白名单（剔除艺术字/后缀/元素符号误匹配，如 th/nd/rd/st/da/fe/lu/ur/er/es/ma）
VALID_SHORT_WORDS = {
    "a", "i",
    "ad", "ah", "am", "an", "ar", "as", "at", "be", "by", "cd", "cv", "do",
    "dr", "gm", "go", "he", "hi", "id", "if", "in", "is", "it", "kg", "km",
    "me", "mr", "ms", "my", "no", "of", "oh", "ok", "on", "or", "qi",
    "so", "to", "tv", "uk", "up", "us", "vs", "we",
}

CONTRACTIONS = {
    "i'm": ["i", "be"], "you're": ["you", "be"], "we're": ["we", "be"], "they're": ["they", "be"],
    "he's": ["he", "be"], "she's": ["she", "be"], "it's": ["it", "be"], "that's": ["that", "be"],
    "there's": ["there", "be"], "here's": ["here", "be"], "what's": ["what", "be"],
    "who's": ["who", "be"], "where's": ["where", "be"], "let's": ["let", "us"],
    "i've": ["i", "have"], "you've": ["you", "have"], "we've": ["we", "have"], "they've": ["they", "have"],
    "would've": ["would", "have"], "could've": ["could", "have"], "should've": ["should", "have"],
    "i'll": ["i", "will"], "you'll": ["you", "will"], "he'll": ["he", "will"], "she'll": ["she", "will"],
    "it'll": ["it", "will"], "we'll": ["we", "will"], "they'll": ["they", "will"], "there'll": ["there", "will"],
    "i'd": ["i", "would"], "you'd": ["you", "would"], "he'd": ["he", "would"], "she'd": ["she", "would"],
    "it'd": ["it", "would"], "we'd": ["we", "would"], "they'd": ["they", "would"], "there'd": ["there", "would"],
    "don't": ["do", "not"], "doesn't": ["do", "not"], "didn't": ["do", "not"],
    "isn't": ["be", "not"], "aren't": ["be", "not"], "wasn't": ["be", "not"], "weren't": ["be", "not"],
    "haven't": ["have", "not"], "hasn't": ["have", "not"], "hadn't": ["have", "not"],
    "won't": ["will", "not"], "wouldn't": ["will", "not"], "can't": ["can", "not"], "cannot": ["can", "not"],
    "couldn't": ["could", "not"], "shouldn't": ["should", "not"], "mustn't": ["must", "not"],
    "mightn't": ["might", "not"], "needn't": ["need", "not"], "shan't": ["shall", "not"],
}

# 人工复核过的白名单：中国文化词（拼音）
CULTURE_WORDS = {
    "qi": ("n.", "气（太极与中国传统哲学中的「气」，vital energy）", "课本+补充"),
    "qingtuan": ("n.", "青团（清明节传统绿色糯米团子，有甜咸馅）", "课本+补充"),
    "jiaozi": ("n.", "饺子", "补充"),
    "zongzi": ("n.", "粽子", "补充"),
    "yuanxiao": ("n.", "元宵；汤圆", "补充"),
    "xiaolongbao": ("n.", "小笼包", "补充"),
    "hanfu": ("n.", "汉服", "补充"),
    "xiangsheng": ("n.", "相声", "补充"),
    "beidou": ("n.", "北斗（中国北斗卫星导航系统）", "课本+补充"),
    "yutu": ("n.", "玉兔（月球车 / 神话中的玉兔）", "课本+补充"),
    "queqiao": ("n.", "鹊桥（中继卫星 / 七夕鹊桥）", "课本+补充"),
    "chang'e": ("n.", "嫦娥（探月工程 / 中国神话人物）", "课本+补充"),
    "mogao": ("n.", "莫高（敦煌莫高窟）", "课本+补充"),
    "qomolangma": ("n.", "珠穆朗玛峰（也叫 Mount Everest）", "课本+补充"),
    "qingming": ("n.", "清明（节）", "课本+补充"),
    "hongcun": ("n.", "宏村（安徽古村落）", "课本+补充"),
    "chang'an": ("n.", "长安（西安古称）", "课本+补充"),
    "hanshi": ("n.", "寒食（节）", "课本+补充"),
    "mozi": ("n.", "墨子", "课本+补充"),
    "jinshi": ("n.", "进士（古代科举功名）", "课本+补充"),
    "chongming": ("n.", "崇明（上海崇明岛）", "课本+补充"),
    "kunshan": ("n.", "昆山（江苏地名，昆曲发源地）", "课本+补充"),
    "taxkorgan": ("n.", "塔什库尔干（新疆地名）", "课本+补充"),
    "nanhu": ("n.", "南湖", "课本+补充"),
    "nanning": ("n.", "南宁（广西壮族自治区首府）", "课本+补充"),
    "longping": ("n.", "隆平（袁隆平 Yuan Longping，杂交水稻之父）", "课本+补充"),
    "luogeng": ("n.", "罗庚（华罗庚 Hua Luogeng，著名数学家）", "课本+补充"),
    "cixin": ("n.", "慈欣（刘慈欣 Liu Cixin，科幻作家）", "课本+补充"),
    "xianzu": ("n.", "显祖（汤显祖 Tang Xianzu，明代剧作家）", "课本+补充"),
    "shangyin": ("n.", "商隐（李商隐 Li Shangyin，唐代诗人）", "课本+补充"),
    "zitui": ("n.", "子推（介子推 Jie Zitui，春秋时期人物，寒食节由来）", "课本+补充"),
    "xinghua": ("n.", "杏花（杏花楼 Xinghua Lou，上海老字号）", "课本+补充"),
    "peijian": ("n.", "培建（叶培建 Ye Peijian，中国探月工程总设计师）", "课本+补充"),
    "chezi": ("n.", "车子（课本汉语构词例词）", "课本+补充"),
    "fangzi": ("n.", "房子（课本汉语构词例词）", "课本+补充"),
    "lunzi": ("n.", "轮子（课本汉语构词例词）", "课本+补充"),
    "renmin": ("n.", "人民（课本例词）", "课本+补充"),
}

# 已知课本/常见新词（ECDICT 未收，但正经英语词或课本专名）
EXTRA_ENGLISH = {
    "kleftiko": ("n.", "希腊慢烤羊肉（课本饮食文化词）"),
    "d'orsay": ("n.", "奥赛（巴黎奥赛博物馆 Musée d'Orsay）"),
    "musée": ("n.", "博物馆（法语，见于巴黎奥赛博物馆 Musée d'Orsay）"),
    "málaga": ("n.", "马拉加（西班牙城市，毕加索出生地）"),
    "lumière": ("n.", "卢米埃尔（法国电影先驱卢米埃尔兄弟 the Lumière Brothers）"),
    "remarkables": ("n.", "卓越山脉（新西兰 The Remarkables）"),
    "shotover": ("n.", "沙特欧瓦河（新西兰 Shotover River）"),
    "cyberbully": ("n. / v.", "网络霸凌者；进行网络霸凌"),
    "cyberbullies": ("n. / v.", "cyberbully 的复数 / 第三人称单数"),
    "flashmob": ("n.", "快闪活动"),
    "flashmobs": ("n.", "flashmob 的复数"),
    "flashmobber": ("n.", "快闪参与者"),
    "flashmobbers": ("n.", "flashmobber 的复数"),
    "flashmobbing": ("n. / v.", "参加快闪活动"),
    "staycation": ("n.", "居家度假；本地度假"),
    "staycationer": ("n.", "居家度假者"),
    "staycationers": ("n.", "staycationer 的复数"),
    "smartwatch": ("n.", "智能手表"),
    "screenager": ("n.", "屏幕一代（沉迷电子屏幕的青少年）"),
    "screenagers": ("n.", "screenager 的复数"),
    "dreamcatcher": ("n.", "捕梦网"),
    "dreamcatchers": ("n.", "dreamcatcher 的复数"),
    "sportspeople": ("n.", "运动员（复数，单数 sportsperson）"),
    "multitouch": ("adj. / n.", "多点触控（的）"),
    "multitasked": ("v.", "multitask 的过去式/过去分词（多任务处理）"),
    "supersizing": ("v. / n.", "（把食物等）加大份量"),
    "depeople": ("v.", "使人口减少；使荒无人烟（古语，课本旁注）"),
    "depeopled": ("v.", "depeople 的过去式/过去分词"),
    "embiggen": ("v.", "使变大；扩大（幽默造词）"),
    "unfarmed": ("adj.", "未耕种的"),
}

# 明确排除的语法缩写/标签噪音（如正文讲解里的 adj./adv./prep.）
SKIP_NOISE_WORDS = {"adj", "adv", "prep", "conj", "pron", "interj", "abbr", "etc", "eg", "ie", "p", "pp", "bds", "lápiz"}

# 绝不让 ECDICT 词形还原误切尾字母的专名、固定复数与独立形容词（避免 Archimedes->archimede, Dumas->duma, Ernest->erne, Mars->mar, Wales->wale, Nanning->nan, Xmas->xma 等）
DO_NOT_LEMMATIZE = {
    "archimedes", "bowers", "carlos", "carterets", "charles", "cummins",
    "davies", "demoiselles", "dumas", "ernest", "evans", "fels", "hans",
    "hutchins", "hymers", "james", "mars", "martins", "nanning", "olympics",
    "rubens", "simpsons", "thomas", "wales", "xmas",
    "overjoyed", "underdeveloped", "unmanned", "grey-haired",
    "bearded", "songlines", "icefalls",
}


def ensure_ecdict():
    if os.path.exists(ECDICT_PATH):
        return
    os.makedirs(CACHE, exist_ok=True)
    print("正在下载 ECDICT（66 MB）到 english/tools/cache/ecdict.csv ...")
    urllib.request.urlretrieve(ECDICT_URL, ECDICT_PATH)


def load_ecdict():
    ensure_ecdict()
    D = {}
    lemma_map = {}
    with open(ECDICT_PATH, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            w = r["word"]
            lw = w.lower()
            if lw not in D or w == lw:
                D[lw] = r
            ex = r["exchange"]
            if ex:
                for part in ex.split("/"):
                    if part.startswith("0:"):
                        base = part[2:].lower()
                        if base and base != lw:
                            lemma_map.setdefault(lw, base)
    return D, lemma_map


def is_proper_in_ecdict(r):
    tr = r["translation"] or ""
    if any(k in tr for k in ("男子名", "女子名", "人名", "姓氏", "教名")):
        return "人名"
    if r["word"][0].isupper() and r["word"].lower() != r["word"]:
        if any(k in tr for k in ("国名", "首都", "城市", "州名", "省名", "岛", "海", "河", "山", "洲", "组织", "简称")):
            return "地名/专名"
    return None


def main():
    D, lemma_map = load_ecdict()
    body = json.load(open(os.path.join(PARSED, "body.json"), encoding="utf-8"))
    vocab = json.load(open(os.path.join(PARSED, "vocab.json"), encoding="utf-8"))
    glosses = json.load(open(os.path.join(PARSED, "glosses.json"), encoding="utf-8"))
    proper = json.load(open(os.path.join(PARSED, "proper_nouns.json"), encoding="utf-8"))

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
        for tok in re.findall(r"[A-Za-zÀ-ÿ]+(?:['’-][A-Za-zÀ-ÿ]+)*", nm.replace("’", "'")):
            tl = tok.lower()
            if len(tl) >= 3 and tl not in {"the", "of", "and", "in", "on", "at", "for", "to", "new", "north", "south", "east", "west", "old", "great", "mrs", "day"}:
                proper_parts.setdefault(tl, p)

    raw_counts = defaultdict(int)
    raw_first = {}
    raw_units = defaultdict(set)
    raw_caps = defaultdict(lambda: [0, 0])
    raw_mid_case = defaultdict(lambda: defaultdict(int))
    raw_all_case = defaultdict(lambda: defaultdict(int))
    total_tokens = 0

    for page in body:
        bk, u, pg = page["book"], page["unit"], page["page"]
        loc = (BOOK_RANK[bk], u, pg)
        for p_obj in page["paras"]:
            para = p_obj["text"] if isinstance(p_obj, dict) else p_obj
            norm = para.replace("’", "'").replace("‘", "'")
            # 跳过明显倒排/竖排艺术字行（如 'lis t he re! ur yo ke Ma' / 'ea s h er e! id ur yo te Wri'）
            if re.search(r"\bur yo\b", norm):
                continue
            # 先把紧贴正文词前的段落/注脚数字（如 5Maggie / 4Kelvin / 8dying / 2Their）拆开，同时完整保护序数词与单位（20th/1st/2nd/3rd/3D/50p）
            norm = re.sub(
                r"(?<![A-Za-zÀ-ÿ0-9])(\d+)(?!(?:st|nd|rd|th)\b)([A-Za-zÀ-ÿ]{3,})",
                r"\1 \2",
                norm,
                flags=re.I,
            )
            # (?<![0-9A-Za-zÀ-ÿ]) 确保既不从 20th/1st/2nd/3rd/3D/50p 切出残片，也不切掉任何词的首字母
            for m in re.finditer(r"(?<![0-9A-Za-zÀ-ÿ])[A-Za-zÀ-ÿ]+(?:['-][A-Za-zÀ-ÿ]+)*", norm):
                tok = m.group(0)
                lw = tok.lower()
                if lw.endswith("'s") and lw not in CONTRACTIONS:
                    lw = lw[:-2]
                    tok = tok[:-2]
                if not lw or lw in SKIP_NOISE_WORDS:
                    continue
                if len(lw) <= 2 and lw not in VALID_SHORT_WORDS:
                    continue
                before = norm[:m.start()].rstrip()
                is_sent_start = (not before) or before[-1] in ".!?:;\"“‘(\n—–" or before.endswith("...")
                if lw in CONTRACTIONS:
                    pieces = CONTRACTIONS[lw]
                    raw_toks = [tok if p_t == lw else (p_t.upper() if p_t == "i" else p_t) for p_t in pieces]
                else:
                    pieces = [lw]
                    raw_toks = [tok]
                for p_tok, orig_tok in zip(pieces, raw_toks):
                    if len(p_tok) <= 2 and p_tok not in VALID_SHORT_WORDS:
                        continue
                    total_tokens += 1
                    raw_counts[p_tok] += 1
                    raw_all_case[p_tok][orig_tok] += 1
                    if not is_sent_start:
                        raw_mid_case[p_tok][orig_tok] += 1
                    if orig_tok[0].isupper():
                        raw_caps[p_tok][1] += 1
                    else:
                        raw_caps[p_tok][0] += 1
                    if p_tok not in raw_first or loc < raw_first[p_tok][0]:
                        raw_first[p_tok] = (loc, bk, u, pg)
                    raw_units[p_tok].add(f"{bk}-U{u}")

    extra_lemma = {
        "cyberbullies": "cyberbully", "flashmobs": "flashmob",
        "flashmobbers": "flashmobber", "staycationers": "staycationer",
        "screenagers": "screenager", "dreamcatchers": "dreamcatcher",
        "multitasked": "multitask", "supersizing": "supersize",
        "depeopled": "depeople",
        "panicked": "panic", "ruined": "ruin", "sharpest": "sharp",
        "tvs": "tv", "cafés": "café",
        "cloning": "clone", "cloned": "clone", "clones": "clone",
    }

    def get_lemma(w):
        if w in vocab_idx or w in DO_NOT_LEMMATIZE or w in CULTURE_WORDS:
            return w
        if w in extra_lemma:
            return extra_lemma[w]
        if w in lemma_map:
            base = lemma_map[w]
            if base in D and (len(base) > 2 or base in VALID_SHORT_WORDS):
                return base
        return w

    lemmas = {}
    unknowns = []

    for tok, cnt in raw_counts.items():
        in_dict = tok in D
        in_vocab = tok in vocab_idx
        in_gloss = tok in gloss_idx
        in_culture = tok in CULTURE_WORDS
        in_extra = tok in EXTRA_ENGLISH
        in_proper = (tok in proper_full) or (tok in proper_parts)
        is_hyphen_ok = ("-" in tok and all((p in D or p in CULTURE_WORDS) for p in tok.split("-")))

        if not (in_dict or in_vocab or in_gloss or in_culture or in_extra or in_proper or is_hyphen_ok):
            unknowns.append({
                "word": tok, "count": cnt,
                "first": f"{raw_first[tok][1]}-U{raw_first[tok][2]} p.{raw_first[tok][3]}",
                "upper_ratio": round(raw_caps[tok][1] / cnt, 2),
            })
            continue

        lm = get_lemma(tok)
        if lm not in lemmas:
            lemmas[lm] = {
                "word": lm,
                "count": 0,
                "forms_seen": defaultdict(int),
                "mid_case": defaultdict(int),
                "all_case": defaultdict(int),
                "first_loc": None,
                "first": None,
                "units": set(),
            }
        rec = lemmas[lm]
        rec["count"] += cnt
        rec["forms_seen"][tok] += cnt
        # 仅当 tok 本身就是原形时记录精确大小写分布，避免复数/词尾干扰原形大小写判断
        if tok == lm:
            for k_c, v_c in raw_mid_case[tok].items():
                rec["mid_case"][k_c] += v_c
            for k_c, v_c in raw_all_case[tok].items():
                rec["all_case"][k_c] += v_c
        loc, bk, u, pg = raw_first[tok]
        if rec["first_loc"] is None or loc < rec["first_loc"]:
            rec["first_loc"] = loc
            rec["first"] = {"book": bk, "unit": u, "page": pg}
        rec["units"].update(raw_units[tok])

    vocab_added = 0
    for lw, v in vocab_idx.items():
        if lw not in lemmas:
            if " " in lw:
                continue
            lemmas[lw] = {
                "word": lw,
                "count": 0,
                "forms_seen": {},
                "mid_case": {},
                "all_case": {},
                "first_loc": (BOOK_RANK[v["book"]], v["unit"], 0),
                "first": {"book": v["book"], "unit": v["unit"], "page": 0},
                "units": {f"{v['book']}-U{v['unit']}"},
            }
            vocab_added += 1

    cat_counts = defaultdict(int)
    out_list = []
    for lm in sorted(lemmas.keys()):
        rec = lemmas[lm]
        r = D.get(lm)
        tags = []
        if lm in vocab_idx:
            tags.append(vocab_idx[lm]["level"])
        elif lm in gloss_idx:
            tags.append("旁注")

        if lm in CULTURE_WORDS:
            tags.append("中国文化")
            tags.append("专有名词")
        elif lm in proper_full or (lm in proper_parts and lm not in D):
            tags.append("专有名词")
        elif r:
            pt = is_proper_in_ecdict(r)
            if pt:
                tags.append(pt)
            ec_tags = (r["tag"] or "").split()
            if "zk" in ec_tags and not any(t in tags for t in ("必修", "选必", "高频", "人名")):
                tags.append("基础")
            elif "gk" in ec_tags and not any(t in tags for t in ("必修", "选必", "高频", "人名")):
                tags.append("高考")

        if not tags:
            tags.append("正文词")

        for t in tags:
            cat_counts[t] += 1

        out_list.append({
            "word": lm,
            "count": rec["count"],
            "forms_seen": dict(sorted(rec["forms_seen"].items(), key=lambda x: -x[1])),
            "mid_case": dict(sorted(rec["mid_case"].items(), key=lambda x: -x[1])),
            "all_case": dict(sorted(rec["all_case"].items(), key=lambda x: -x[1])),
            "first": rec["first"],
            "units": sorted(rec["units"], key=lambda s: (BOOK_RANK[s.split("-")[0]], int(s.split("U")[1]))),
            "tags": tags,
        })

    unknowns.sort(key=lambda x: (-x["count"], x["word"]))

    json.dump(out_list, open(os.path.join(PARSED, "word_stats.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(unknowns, open(os.path.join(PARSED, "unknown_review.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"正文总词次：{total_tokens}")
    print(f"不同写法数：{len(raw_counts)}")
    print(f"归回原形后词数：{len(out_list)}（其中词表补入 {vocab_added}）")
    print(f"待复核未知词：{len(unknowns)} 个")
    print("分类统计：", dict(sorted(cat_counts.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
