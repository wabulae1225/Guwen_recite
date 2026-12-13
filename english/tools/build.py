#!/usr/bin/env python3
"""
第四步（v0.38 牛津高阶双解版）：
  - 页面可见数据仅保留两个来源：课内（课本词表/课文旁注） + 牛津高阶英汉双解（english/OALDdict/oald.mdx）
  - 中国文化词（拼音）与课本专名走课本专名表 + 白名单兜底
  - ECDICT 仅在后台用于补全规则词形变化表（f）与不规则动词判定，页面不展示任何 ECDICT 释义、例句或词组
  - 彻底移除 Wiktionary 与 Tatoeba

输出：
  - english/data.js               主索引、课内释义、去重完整课本自然段（paras[]）、词组搭配、不规则动词
  - english/oald/a.js .. z.js     按首字母拆分的 26 个结构化牛津双解分片（支持线上按需加载与本地双击 file://）
  - english/extract/复核表.md      未知词人工复核记录
"""
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARSED = os.path.join(ROOT, "extract", "parsed")
CACHE = os.path.join(HERE, "cache")
OUT_JS = os.path.join(ROOT, "data.js")
OALD_DIR = os.path.join(ROOT, "oald")
REVIEW_MD = os.path.join(ROOT, "extract", "复核表.md")

sys.path.insert(0, HERE)
from count import CULTURE_WORDS, EXTRA_ENGLISH, BOOK_ORDER, BOOK_RANK, load_ecdict
from oald import OALDDict

CACHE_URLS = {
    "ecdict.csv": "https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv",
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

# 明确不是不规则动词的误判词
NOT_IRREGULAR = {"commercialized", "daydream", "honey", "bound", "carter", "details", "ok", "grave"}

# 牛津未收（或纯交叉引用）的课本专名、地名、省区、文化词与少量派生/缩写词的干净中文兜底（绝不回退 ECDICT 脏释义）
KNOWN_FALLBACK_ZH = {
    "a": ("art.", "一（个）；每一", "课本词表"),
    "these": ("det. / pron.", "这些（this 的复数）", "牛津高阶"),
    "those": ("det. / pron.", "那些（that 的复数）", "牛津高阶"),
    "was": ("v.", "是（be 的第一、三人称单数过去式）", "牛津高阶"),
    "bitten": ("v.", "咬（bite 的过去分词）", "牛津高阶"),
    "id": ("n.", "身份证；身份证明", "补充"),
    "ms": ("n.", "女士（用于女子姓氏或姓名前，不指明婚否）", "补充"),
    "ar": ("n.", "增强现实（Augmented Reality）", "补充"),
    "gm": ("adj.", "转基因的（genetically modified）", "补充"),
    "ppt": ("n.", "演示文稿（PowerPoint）", "补充"),
    "floordrobe": ("n.", "「地板衣柜」（把脱下来的衣服堆在地板上，floor + wardrobe 造词）", "补充"),
    "quo": ("n.", "现状（多用于拉丁语词组 status quo 维持现状）", "补充"),
    "kung": ("n.", "功夫（kung fu）", "中国文化"),
    "unesco": ("n.", "联合国教科文组织", "课本专名"),
    "unicef": ("n.", "联合国儿童基金会", "课本专名"),
    "yupik": ("n.", "尤皮克人；尤皮克语", "课本专名"),
    "murwillumbah": ("n.", "默威伦巴（澳大利亚地名）", "课本专名"),
    "el-rashid": ("n.", "拉希德（埃及城镇，罗塞塔石碑发现地）", "课本专名"),
    "verb-ing": ("n.", "动词 -ing 形式（现在分词 / 动名词）", "补充"),
    "to-infinitives": ("n.", "带 to 不定式（复数）", "补充"),
    "china-asean": ("n.", "中国—东盟", "课本专名"),
    "china-us": ("n.", "中美（中国—美国）", "课本专名"),
    "qipao": ("n.", "旗袍", "中国文化"),
    "mooncake": ("n.", "月饼", "中国文化"),
    "laba": ("n.", "腊八（节）", "中国文化"),
    "chongyang": ("n.", "重阳（节）", "中国文化"),
    "miao": ("n.", "苗族", "中国文化"),
    "tai": ("n.", "太极（Tai Chi）", "中国文化"),
    "tui": ("n.", "推拿（Tuina）", "中国文化"),
    "shou": ("n.", "手（汉语构词例词）", "中国文化"),
    "shanghainese": ("n. / adj.", "上海人；上海话；上海的", "中国文化"),
    "beijing": ("n.", "北京", "课本专名"),
    "chengdu": ("n.", "成都", "课本专名"),
    "changjiang": ("n.", "长江", "课本专名"),
    "dunhuang": ("n.", "敦煌", "课本专名"),
    "gansu": ("n.", "甘肃", "课本专名"),
    "guangxi": ("n.", "广西", "课本专名"),
    "guizhou": ("n.", "贵州", "课本专名"),
    "hainan": ("n.", "海南", "课本专名"),
    "hubei": ("n.", "湖北", "课本专名"),
    "hunan": ("n.", "湖南", "课本专名"),
    "ningbo": ("n.", "宁波", "课本专名"),
    "sichuan": ("n.", "四川", "课本专名"),
    "suzhou": ("n.", "苏州", "课本专名"),
    "tsinghua": ("n.", "清华（清华大学）", "课本专名"),
    "xi'an": ("n.", "西安", "课本专名"),
    "xinjiang": ("n.", "新疆", "课本专名"),
    "zhejiang": ("n.", "浙江", "课本专名"),
    "zhengzhou": ("n.", "郑州", "课本专名"),
    "zhongshan": ("n.", "中山", "课本专名"),
    "confucius": ("n.", "孔子", "课本专名"),
    "shakespeare": ("n.", "莎士比亚（英国剧作家）", "课本专名"),
    "picasso": ("n.", "毕加索（西班牙画家）", "课本专名"),
    "mozart": ("n.", "莫扎特（奥地利作曲家）", "课本专名"),
    "amadeus": ("n.", "阿玛迪乌斯（莫扎特中间名）", "课本专名"),
    "wolfgang": ("n.", "沃尔夫冈（莫扎特名）", "课本专名"),
    "einstein": ("n.", "爱因斯坦（物理学家）", "课本专名"),
    "mandela": ("n.", "曼德拉（南非前总统）", "课本专名"),
    "planck": ("n.", "普朗克（德国物理学家）", "课本专名"),
    "nobel": ("n.", "诺贝尔（诺贝尔奖）", "课本专名"),
    "napoleon": ("n.", "拿破仑", "课本专名"),
    "archimede": ("n.", "阿基米德（古希腊数学家）", "课本专名"),
    "fleming": ("n.", "弗莱明（发现青霉素的科学家）", "课本专名"),
    "hawthorne": ("n.", "霍桑（美国作家）", "课本专名"),
    "wordsworth": ("n.", "华兹华斯（英国诗人）", "课本专名"),
    "shelley": ("n.", "雪莱（英国诗人）", "课本专名"),
    "austen": ("n.", "奥斯汀（英国作家简·奥斯汀）", "课本专名"),
    "asimov": ("n.", "阿西莫夫（科幻作家）", "课本专名"),
    "rowling": ("n.", "罗琳（《哈利·波特》作者）", "课本专名"),
    "leonardo": ("n.", "列奥纳多（达·芬奇）", "课本专名"),
    "vinci": ("n.", "芬奇（达·芬奇 Leonardo da Vinci）", "课本专名"),
    "amundsen": ("n.", "阿蒙森（挪威极地探险家）", "课本专名"),
    "roald": ("n.", "罗尔德（人名）", "课本专名"),
    "rosa": ("n.", "罗莎（罗莎·帕克斯 Rosa Parks）", "课本专名"),
    "luther": ("n.", "路德（马丁·路德·金）", "课本专名"),
    "marco": ("n.", "马可（马可·波罗）", "课本专名"),
    "marconi": ("n.", "马可尼（无线电发明家）", "课本专名"),
    "wagner": ("n.", "瓦格纳（德国作曲家）", "课本专名"),
    "braque": ("n.", "布拉克（法国立体派画家）", "课本专名"),
    "pablo": ("n.", "巴勃罗（毕加索名）", "课本专名"),
    "rome": ("n.", "罗马（意大利首都）", "课本专名"),
    "angeles": ("n.", "洛杉矶（Los Angeles）", "课本专名"),
    "athens": ("n.", "雅典（希腊首都）", "课本专名"),
    "cairo": ("n.", "开罗（埃及首都）", "课本专名"),
    "angkor": ("n.", "吴哥（柬埔寨古迹吴哥窟）", "课本专名"),
    "wat": ("n.", "吴哥窟（Angkor Wat）", "课本专名"),
    "bengal": ("n.", "孟加拉", "课本专名"),
    "lanka": ("n.", "斯里兰卡（Sri Lanka）", "课本专名"),
    "papua": ("n.", "巴布亚（巴布亚新几内亚）", "课本专名"),
    "zealand": ("n.", "新西兰（New Zealand）", "课本专名"),
    "bondi": ("n.", "邦代海滩（悉尼）", "课本专名"),
    "rosetta": ("n.", "罗塞塔（罗塞塔石碑）", "课本专名"),
    "trafalgar": ("n.", "特拉法加（伦敦特拉法加广场）", "课本专名"),
    "tate": ("n.", "泰特（伦敦泰特美术馆）", "课本专名"),
    "downton": ("n.", "唐顿（《唐顿庄园》）", "课本专名"),
    "covent": ("n.", "考文特（伦敦考文特花园）", "课本专名"),
    "chawton": ("n.", "乔顿（英国村镇，简·奥斯汀故居）", "课本专名"),
    "salford": ("n.", "索尔福德（英国城市）", "课本专名"),
    "transkei": ("n.", "特兰斯凯（南非地名）", "课本专名"),
    "rivonia": ("n.", "里沃尼亚（南非地名）", "课本专名"),
    "robben": ("n.", "罗本岛（南非）", "课本专名"),
    "duma": ("n.", "杜马（俄罗斯议会）", "课本专名"),
    "aztec": ("n. / adj.", "阿兹特克人；阿兹特克的", "课本专名"),
    "sami": ("n.", "萨米人（北欧原住民）", "课本专名"),
    "parisian": ("adj. / n.", "巴黎的；巴黎人", "补充"),
    "birdlife": ("n.", "鸟类；鸟类生态", "补充"),
    "wishful": ("adj.", "一厢情愿的；渴望的", "补充"),
    "unteachable": ("adj.", "教不会的；不可教的", "补充"),
    "unready": ("adj.", "未准备好的", "补充"),
    "unlighted": ("adj.", "未点亮的；无照明的", "补充"),
    "tandoor": ("n.", "印度泥炉", "补充"),
    "neology": ("n.", "新词造法；新词学", "补充"),
    "don'ts": ("n.", "禁忌；不可做的事（do's and don'ts）", "补充"),
    "picador": ("n.", "斗牛长矛手", "补充"),
    "demoiselle": ("n.", "少女；闺女（法语借词）", "补充"),
    "beadle": ("n.", "教区执事；大学礼仪官", "补充"),
    "endorphin": ("n.", "内啡肽", "补充"),
    "calory": ("n.", "卡路里（同 calorie）", "补充"),
    "adopter": ("n.", "采用者；收养人", "补充"),
    "attractiveness": ("n.", "吸引力；魅力", "补充"),
    "commercialization": ("n.", "商业化", "补充"),
    "computing": ("n.", "计算；计算机技术", "补充"),
    "conferencing": ("n.", "召开会议（如 video conferencing 视频会议）", "补充"),
}

# 明确需要从词表里剔除的 PDF 残破排版碎片（v0.36 因 ECDICT 有奇怪缩略词而残留）
PDF_JUNK_WORDS = {
    "afe", "ame", "caf", "ead", "eas", "eff", "em-and", "erp", "exc", "fel",
    "ight", "lis", "nema", "ome", "oon", "ost", "ould", "panick", "prehension",
    "ruine", "tak", "wri",
}

# 精简中国文化词释义（使用者反馈：拼音中国文化词一看就懂，保持简洁清爽）
CONCISE_CULTURE_ZH = {
    "qi": "气（中国传统哲学与太极概念）",
    "qingtuan": "青团",
    "jiaozi": "饺子",
    "zongzi": "粽子",
    "yuanxiao": "元宵；汤圆",
    "xiaolongbao": "小笼包",
    "hanfu": "汉服",
    "xiangsheng": "相声",
    "beidou": "北斗（卫星导航系统）",
    "yutu": "玉兔（月球车 / 神话）",
    "queqiao": "鹊桥（中继卫星 / 七夕）",
    "chang'e": "嫦娥（探月工程 / 神话）",
    "mogao": "莫高（敦煌莫高窟）",
    "qomolangma": "珠穆朗玛峰",
    "qingming": "清明（节）",
    "hongcun": "宏村",
    "chang'an": "长安",
    "hanshi": "寒食（节）",
    "mozi": "墨子",
    "jinshi": "进士",
    "chongming": "崇明",
    "kunshan": "昆山",
    "taxkorgan": "塔什库尔干",
    "nanhu": "南湖",
    "longping": "隆平（袁隆平）",
    "luogeng": "罗庚（华罗庚）",
    "cixin": "慈欣（刘慈欣）",
    "xianzu": "显祖（汤显祖）",
    "shangyin": "商隐（李商隐）",
    "zitui": "子推（介子推）",
    "xinghua": "杏花（杏花楼）",
    "peijian": "培建（叶培建）",
    "chezi": "车子（汉语构词例词）",
    "fangzi": "房子（汉语构词例词）",
    "lunzi": "轮子（汉语构词例词）",
    "renmin": "人民（汉语例词）",
}


class SimpleT2S:
    """基于 OpenCC 官方 TSPhrases.txt + TSCharacters.txt 的纯 Python 繁转简转换器（零第三方依赖）。"""

    def __init__(self, cache_dir):
        self.phrases = {}
        self.max_plen = 1
        self.chars = {}
        simp_targets = set()
        with open(os.path.join(cache_dir, "TSPhrases.txt"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "\t" not in line:
                    continue
                k, v = line.split("\t", 1)
                self.phrases[k] = v.split(" ")[0]
                if len(k) > self.max_plen:
                    self.max_plen = len(k)
        with open(os.path.join(cache_dir, "TSCharacters.txt"), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "\t" not in line:
                    continue
                k, v = line.split("\t", 1)
                cands = v.split(" ")
                self.chars[k] = cands[0]
                for c in cands:
                    simp_targets.add(c)
        self.strict_trad = set(self.chars.keys()) - simp_targets

    def convert(self, text):
        if not text:
            return text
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
    protected = re.sub(
        r"\b(Mr|Mrs|Ms|Dr|St|Prof|vs|etc|e\.g|i\.e|a\.m|p\.m|U\.S|U\.K)\.",
        lambda m: m.group(1) + "\x02",
        para_text,
    )
    marked = re.sub(r'([.!?]["”’\)]?)\s+(?=[A-Z“"‘\(0-9])', "\\1\x01", protected)
    return [p.replace("\x02", ".").strip() for p in marked.split("\x01") if p.strip()]


def is_proper_sentence(s):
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

    best = defaultdict(list)

    def try_add(lm, prio, pid, sent_str):
        lst = best[lm]
        if any(x[1] == pid for x in lst):
            return
        score = (prio, abs(len(sent_str) - 90))
        if len(lst) < 2:
            lst.append((score, pid, sent_str))
            lst.sort(key=lambda x: x[0])
        elif score < lst[-1][0]:
            lst[-1] = (score, pid, sent_str)
            lst.sort(key=lambda x: x[0])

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

    proper_by_tok = defaultdict(list)
    for pr in proper_list:
        nm = pr["name"]
        for t in re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", nm.replace("’", "'")):
            tl = t.lower()
            proper_by_tok[tl].append(pr)
            if tl in forms_to_lemmas:
                for lm in forms_to_lemmas[tl]:
                    proper_by_tok[lm].append(pr)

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


def shard_bucket(word):
    c = word[0].lower() if word else "a"
    return c if "a" <= c <= "z" else "a"


def write_review_md(unknowns):
    lines = [
        "# 英语提取 · 人工复核表（v0.38）",
        "",
        "七本教材正文经坐标重建与逐篇通读校对后，词典及白名单之外的剩余词条如下。",
        f"合计剩余：**{len(unknowns)}** 条。",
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
    # ECDICT 仅在后台用于补全规则词形变化表（f）与不规则动词判定，绝不输出到任何可见释义/例句/词组
    D, _lemma_map = load_ecdict()
    od = OALDDict()

    body = json.load(open(os.path.join(PARSED, "body.json"), encoding="utf-8"))
    vocab = json.load(open(os.path.join(PARSED, "vocab.json"), encoding="utf-8"))
    glosses = json.load(open(os.path.join(PARSED, "glosses.json"), encoding="utf-8"))
    proper = json.load(open(os.path.join(PARSED, "proper_nouns.json"), encoding="utf-8"))
    stats_all = json.load(open(os.path.join(PARSED, "word_stats.json"), encoding="utf-8"))
    phrases_raw = json.load(open(os.path.join(PARSED, "phrases.json"), encoding="utf-8"))
    unknowns = json.load(open(os.path.join(PARSED, "unknown_review.json"), encoding="utf-8"))

    # 过滤明确 PDF 排版残破碎片（仅保留真正课本词，剔除的词记录在日志）
    stats = [x for x in stats_all if x["word"] not in PDF_JUNK_WORDS]
    removed_junk = [x["word"] for x in stats_all if x["word"] in PDF_JUNK_WORDS]
    print(f"剔除 PDF 残破碎片 {len(removed_junk)} 个：{removed_junk}")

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

    # 第一步：先对全部词条跑 OALD 解析（利用 seen_forms 挽救 overjoyed/underdeveloped 等）
    oald_parsed = {}
    for x in stats:
        w = x["word"]
        if w in CULTURE_WORDS:
            # 中国文化词优先走简洁白名单，不乱挂牛津里偶然重名的英文生僻词（如 qi/beidou）
            continue
        seen_list = list(x.get("forms_seen", {}).keys())
        info = od.parse_word(w, seen_forms=seen_list)
        if info:
            oald_parsed[w] = info

    print(f"牛津高阶（oald.mdx）成功解析：{len(oald_parsed)} / {len(stats)} 词（{len(oald_parsed)*100/len(stats):.1f}%）")

    # 构建全变形 -> 原形索引（合并 ECDICT exchange + OALD 官方不规则变形与动词五态）
    forms_to_lemmas = defaultdict(set)
    for x in stats:
        lm = x["word"]
        for f in x["forms_seen"]:
            forms_to_lemmas[f].add(lm)
        r = D.get(lm)
        if r and r["exchange"]:
            for v in parse_exchange(r["exchange"]).values():
                forms_to_lemmas[v.lower()].add(lm)
        oi = oald_parsed.get(lm)
        if oi:
            for tok in oi.get("infl_tokens", []):
                forms_to_lemmas[tok.lower()].add(lm)

    compact_paras, tb_ex = build_textbook_para_index(body, proper, word_set, forms_to_lemmas)

    # 整理词组与搭配（全为课本词表 / 课本旁注 / 动词句型 / 牛津高阶，零 ECDICT）
    ph_by_anchor = defaultdict(list)
    phrases_out = []
    for ph in phrases_raw:
        if ph["source"] == "ECDICT":
            continue
        item = {
            "p": ph["phrase"],
            "zh": t2s.convert(ph["zh"]),
            "src": ph["source"],
            "a": ph["anchor"],
            "cnt": ph["count"],
            "u": ph["units"],
        }
        if ph.get("en"):
            item["en"] = ph["en"][:200]
        if ph.get("examples"):
            item["ex"] = ph["examples"][:1]
        phrases_out.append(item)
        if ph["anchor"] in word_set:
            ph_by_anchor[ph["anchor"]].append({
                "p": ph["phrase"],
                "zh": item["zh"],
                "en": item.get("en", ""),
                "src": ph["source"],
            })

    # 逐词汇总：主索引 words_out + 按字母分片 shards[a..z]
    shards = {chr(c): {} for c in range(ord("a"), ord("z") + 1)}
    words_out = []
    irregular_verbs = []
    tb_para_covered = 0
    oald_ex_covered = 0
    oald_wf_count = 0
    oald_infl_count = 0
    oald_idm_count = 0
    oald_col_count = 0
    fallback_proper_cnt = 0

    for x in stats:
        w = x["word"]
        r = D.get(w)          # 仅后台用于 exchange 规则变形表与不规则动词判定
        oi = oald_parsed.get(w)

        # ---- 来源 1：课内释义（课本词表 / 课文旁注） ----
        tb_obj = None
        tb_ipa = ""
        if w in vocab_idx:
            v = vocab_idx[w]
            tb_ipa = v["phonetic"]
            tb_obj = {
                "src": "课本词表",
                "pos": v["pos"],
                "zh": t2s.convert(v["zh"]),
            }
            if v.get("en"):
                tb_en = v["en"].strip()
                # 修复课本词表多条英文释义换行合并时缺分号的问题（如 "...to stay to leave..." -> "...to stay; to leave..."）
                if tb_en.startswith("to "):
                    tb_en = re.sub(r"(?<=[a-z\)])\s+(to\s+(?:be|make|have|take|give|get|put|leave|change|start|become|cause|use|do|say|show|keep|find|move|feel|think|know|work|go|come|bring|hold|set|run|turn|play|live|allow|stop|try|help|ask|tell|see|look|hear|speak|write|read|eat|drink|buy|sell|pay|send|build|create|develop|produce|reduce|increase|improve|protect|prevent|provide|include|involve|continue|begin|end|open|close|break|cut|hit|pull|push|carry|wear|win|lose|choose|decide|agree|refuse|offer|accept|receive|reach|enter|join|follow|lead|support|control|manage|handle|deal|treat|consider|describe|explain|express|believe|understand|remember|forget|imagine|expect|hope|wish|want|need|like|love|hate|fear|enjoy|prefer|admire|respect|trust|blame|praise|warn|advise|encourage|persuade|force|order|require|demand|suggest|propose|recommend|claim|state|report|announce|declare|confirm|deny|admit|prove|check|test|measure|calculate|compare|connect|combine|separate|divide|share|exchange|replace|remove|destroy|damage|harm|hurt|kill|save|cure|heal|fix|repair|clean|wash|cook|grow|raise|feed|teach|learn|study|train|practise|practice|perform|present|display|publish|record|print|copy|draw|paint|design|plan|prepare|organize|arrange|collect|gather|store|supply|deliver|transport|travel|visit|stay|return|arrive|depart|escape|hide|search|seek|discover|invent|explore|observe|examine|investigate|analyze|analyse|solve|overcome|avoid|ignore|miss|fail|succeed|achieve|gain|earn|spend|waste|borrow|lend|owe|afford|cost|charge|tax|vote|elect|govern|rule|serve|obey|fight|attack|defend|compete|challenge|oppose|resist|protest|celebrate|honour|honor|welcome|greet|invite|meet|marry|divorce|adopt|adapt|adjust|apply|relate|refer|belong|depend|rely|consist|exist|appear|seem|look|sound|smell|taste|remain|last|happen|occur|take place|arise|emerge|spread|rise|fall|drop|sink|float|fly|swim|walk|climb|jump|fall|sit|stand|lie|sleep|wake|die|born)\b)", r"; \1", tb_en)
                elif tb_en.startswith("the fact of "):
                    tb_en = re.sub(r"(?<=[a-z\)])\s+(the fact of\b)", r"; \1", tb_en)
                tb_obj["en"] = tb_en
        elif w in gloss_idx:
            g = gloss_idx[w]
            tb_ipa = g["phonetic"]
            tb_obj = {
                "src": "课文旁注",
                "pos": g["pos"],
                "zh": t2s.convert(g["zh"]),
            }

        # ---- 来源 2：牛津高阶 / 专名与文化词兜底（零 ECDICT） ----
        pos = ""
        zh = ""
        src = ""
        uk = ""
        us = ""
        syl = ""
        ox = ""
        cefr = ""

        if oi:
            uk = oi["uk"]
            us = oi["us"]
            syl = oi["syl"]
            ox = oi["ox"]
            cefr = oi["cefr"]

        if tb_obj:
            pos = tb_obj["pos"] or (oi["pos"] if oi else "")
            zh = tb_obj["zh"]
            src = tb_obj["src"]
        elif w in CULTURE_WORDS:
            pos = CULTURE_WORDS[w][0]
            zh = CONCISE_CULTURE_ZH.get(w, CULTURE_WORDS[w][1])
            src = "中国文化"
        elif oi and oi["summary_zh"]:
            pos = oi["pos"]
            zh = t2s.convert(oi["summary_zh"])
            src = "牛津高阶"
        elif w in KNOWN_FALLBACK_ZH:
            pos, zh, src = KNOWN_FALLBACK_ZH[w]
        elif w in proper_full:
            pos = "n."
            zh = t2s.convert(proper_full[w]["zh"])
            src = "课本专名"
        elif w in EXTRA_ENGLISH:
            pos, zh = EXTRA_ENGLISH[w]
            src = "补充"
        elif w in proper_parts:
            p = proper_parts[w]
            pos = "n."
            zh = t2s.convert(f"{p['zh']}（来自 {p['name']}）")
            src = "课本专名"
        elif "-" in w:
            # 复合词：用牛津高阶查各组成部分拼出清晰提示（绝不走 ECDICT）
            part_zh = []
            for seg in w.split("-"):
                if seg in CULTURE_WORDS:
                    part_zh.append(f"{seg}({CONCISE_CULTURE_ZH.get(seg, CULTURE_WORDS[seg][1])[:12]})")
                elif seg in KNOWN_FALLBACK_ZH:
                    part_zh.append(f"{seg}({KNOWN_FALLBACK_ZH[seg][1][:12]})")
                else:
                    so = od.parse_word(seg, max_senses=1, max_brief_senses=1, max_examples=0)
                    if so and so.get("summary_zh"):
                        short = re.sub(r"^[a-z./ ]+", "", so["summary_zh"]).split("；")[0].split("，")[0]
                        short = re.sub(r"[（(][^）)]*[）)]?", "", short).strip()[:14]
                        part_zh.append(f"{seg}({short})" if short else seg)
                    else:
                        part_zh.append(seg)
            zh = "复合词：" + " + ".join(part_zh)
            src = "复合词"
        else:
            # 课本中未进专名表的人物名/姓氏/地名（如 aileen, bruno, laurie, lili, tanya）
            pos = "n."
            zh = "人名 / 专名（课本出现）"
            src = "课本专名"
            fallback_proper_cnt += 1

        # 统一清理中文括号
        zh = t2s.convert(zh).replace("\\r", "").replace("\r", "")
        if zh.count("（") > zh.count("）"):
            zh = re.sub(r"（[^）]*$", "", zh).strip("；; ")
        if zh.count("(") > zh.count(")"):
            zh = re.sub(r"\([^)]*$", "", zh).strip("；; ")
        if zh.count("）") > zh.count("（"):
            zh = zh.replace("）", "")
        if zh.count(")") > zh.count("("):
            zh = zh.replace(")", "")

        # 音标：牛津英音优先，课本音标兜底
        ipa = uk or tb_ipa
        if not uk and tb_ipa:
            uk = tb_ipa

        # 合并词形变化表 f：ECDICT 规则变形做底，牛津官方动词五态与不规则复数覆盖增强
        forms = parse_exchange(r["exchange"]) if r else {}
        if oi:
            for k_vf, v_vf in oi.get("vf", {}).items():
                forms[k_vf] = v_vf
            for inf_txt in oi.get("infl", []):
                m_pl = re.search(r"\bplural\s+([a-z'-]+)", inf_txt, re.I)
                if m_pl:
                    forms["s"] = m_pl.group(1)
        # 清理单字母冠词/代词的误判复数（a->As, i->Is）和缩写词的弯撇号动词形态（id->ID’d）
        if len(w) == 1:
            forms.pop("s", None)
        forms = {k: v for k, v in forms.items() if not re.search(r"[‘’]", v)}

        # 不规则动词表（优先展示牛津动词义项的中文，避免 tear 显示「眼泪」、slide 显示「幻灯片」）
        if w not in NOT_IRREGULAR and "p" in forms and "d" in forms:
            past_form = re.split(r"[/,]", forms["p"])[0].strip()
            pp_form = re.split(r"[/,]", forms["d"])[0].strip()
            is_verb = (
                (oi and "v." in oi.get("pos", ""))
                or ("v." in pos or "vt." in pos or "vi." in pos)
                or (r and ("v." in (r["translation"] or "") or "i" in forms))
            )
            if is_verb and (not is_regular_ed(w, past_form) or not is_regular_ed(w, pp_form)):
                irr_zh = zh
                if oi and oi.get("s"):
                    v_zhs = [s_it["zh"] for s_it in oi["s"] if s_it.get("pos") == "v." and s_it.get("zh")]
                    if v_zhs:
                        irr_zh = t2s.convert("；".join(v_zhs[:2]))
                irregular_verbs.append({
                    "base": w,
                    "past": forms["p"],
                    "pp": forms["d"],
                    "ing": forms.get("i", ""),
                    "s3": forms.get("3", ""),
                    "zh": irr_zh[:48],
                    "tags": x["tags"],
                })

        tx = tb_ex.get(w, [])
        if tx and "pid" in tx[0]:
            tb_para_covered += 1

        # 挂在词卡上的课内+牛津匹配词组
        prio_ph = {"课本词表": 0, "课本旁注": 1, "动词句型": 2, "牛津高阶": 3}
        w_ph = sorted(ph_by_anchor.get(w, []), key=lambda z: (prio_ph.get(z["src"], 9), z["p"]))[:8]

        # 构造轻量主索引词条（放入 english/data.js）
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
        if syl:
            rec["syl"] = syl
        if uk:
            rec["uk"] = uk
        if us and us != uk:
            rec["us"] = us
        if ox:
            rec["ox"] = ox
        if cefr:
            rec["cefr"] = cefr
        if tb_obj:
            rec["tb"] = tb_obj
        if forms:
            rec["f"] = forms
        if x["forms_seen"] and (len(x["forms_seen"]) > 1 or w not in x["forms_seen"]):
            rec["seen"] = list(x["forms_seen"].keys())[:8]
        # 额外牛津变形词形（确保拼写模式防露底能遮住所有不规则/派生变体）
        if oi and oi.get("infl_tokens"):
            base_known = {w} | {v.lower() for v in forms.values()} | {s.lower() for s in rec.get("seen", [])}
            extra_inf = [t for t in oi["infl_tokens"] if t not in base_known and not (len(w) == 1 and t in ("as", "is"))]
            if extra_inf:
                rec["xf"] = extra_inf[:12]
        if w_ph:
            rec["ph"] = w_ph
        if tx:
            rec["tx"] = tx

        # 写入对应字母的完整牛津分片（english/oald/<bucket>.js），并统一经 OpenCC 转简体清除香港版残留繁体字
        if oi and (oi["s"] or oi["ex"] or oi["infl"] or oi["wf"] or oi["idm"] or oi["col"]):
            rec["od"] = 1
            shard_rec = {}
            if oi["s"]:
                for s_item in oi["s"]:
                    if s_item.get("zh"):
                        s_item["zh"] = t2s.convert(s_item["zh"])
                shard_rec["s"] = oi["s"]
            if oi["ex"]:
                for e_item in oi["ex"]:
                    if e_item.get("zh"):
                        e_item["zh"] = t2s.convert(e_item["zh"])
                shard_rec["ex"] = oi["ex"]
                oald_ex_covered += 1
            if oi["infl"]:
                shard_rec["infl"] = oi["infl"]
                oald_infl_count += 1
            if oi["vfr"]:
                shard_rec["vfr"] = oi["vfr"]
            if oi["wf"]:
                shard_rec["wf"] = oi["wf"]
                rec["wf"] = 1
                oald_wf_count += 1
            if oi["idm"]:
                for im in oi["idm"]:
                    if im.get("zh"):
                        im["zh"] = t2s.convert(im["zh"])
                    if im.get("ex") and len(im["ex"]) > 1 and im["ex"][1]:
                        im["ex"][1] = t2s.convert(im["ex"][1])
                shard_rec["idm"] = oi["idm"]
                oald_idm_count += 1
            if oi["col"]:
                shard_rec["col"] = oi["col"]
                oald_col_count += 1
            shards[shard_bucket(w)][w] = shard_rec

        words_out.append(rec)

    od.close()

    # 写出 26 个字母分片 english/oald/a.js .. z.js
    os.makedirs(OALD_DIR, exist_ok=True)
    total_shard_bytes = 0
    for letter in sorted(shards.keys()):
        out_p = os.path.join(OALD_DIR, f"{letter}.js")
        with open(out_p, "w", encoding="utf-8") as f:
            f.write(f'window.EN_OALD=window.EN_OALD||{{}};window.EN_OALD["{letter}"]=' )
            json.dump(shards[letter], f, ensure_ascii=False, separators=(",", ":"))
            f.write(";\n")
        total_shard_bytes += os.path.getsize(out_p)

    payload = {
        "meta": {
            "version": "v0.39",
            "books": BOOK_ORDER,
            "wordCount": len(words_out),
            "oaldCovered": len(oald_parsed),
            "oaldExCovered": oald_ex_covered,
            "phraseCount": len(phrases_out),
            "irregularCount": len(irregular_verbs),
            "paraCount": len(compact_paras),
            "tbParaCovered": tb_para_covered,
        },
        "paras": compact_paras,
        "words": words_out,
        "phrases": phrases_out,
        "irregular": irregular_verbs,
    }

    header = (
        "/* 英语模块语料（v0.39 全面精修版）—— 由 english/tools/ 从七册上海高中英语课本 PDF 与牛津高阶英汉双解（oald.mdx）生成。\n"
        " * 可见来源仅两项：课内（课本词表/课文旁注） + 牛津高阶英汉双解（OALD 2024.09）；专名与拼音中国文化词走课本专名表与白名单兜底。\n"
        " */\nwindow.EN_DATA = "
    )
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(header)
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    write_review_md(unknowns)

    # ================= 八道自动自检 =================
    print("\n================ v0.39 八道自检报告 ================")
    words_by_w = {r["w"]: r for r in words_out}
    phrases_by_p = {r["p"].lower(): r for r in phrases_out}

    # 自检 1：书后词表单词全覆盖且均带课内释义 tb
    single_vocab = [v["word"].lower() for v in vocab["words"] if " " not in v["word"].strip()]
    miss_v = [w for w in single_vocab if w not in words_by_w]
    no_tb = [w for w in single_vocab if w in words_by_w and not words_by_w[w].get("tb")]
    print(f"[自检 1] 书后词表单词 {len(set(single_vocab))} 个：漏收 {len(miss_v)}，缺课内释义 {len(no_tb)}")
    assert len(miss_v) == 0 and len(no_tb) == 0

    # 自检 2：零第三方可见残留（无 ECDICT / Wiktionary / Tatoeba）与零 <script>/51.la 注入
    bad_w_src = [r["w"] for r in words_out if r["src"] in ("ECDICT", "Wiktionary", "Tatoeba")]
    bad_p_src = [p["p"] for p in phrases_out if p["src"] in ("ECDICT", "Wiktionary", "Tatoeba")]
    script_leak = []
    for letter in sorted(shards.keys()):
        txt = open(os.path.join(OALD_DIR, f"{letter}.js"), encoding="utf-8").read()
        if "51.la" in txt or "<script" in txt.lower():
            script_leak.append(letter)
    print(f"[自检 2] 零第三方可见来源：词={len(bad_w_src)}，词组={len(bad_p_src)}，脚本泄露分片={len(script_leak)}")
    assert not bad_w_src and not bad_p_src and not script_leak

    # 自检 3：零繁体残留（扫描主文件与全部 26 个牛津分片）
    trad_hits = []
    for r in words_out:
        if any(c in t2s.strict_trad for c in r["zh"]):
            trad_hits.append((r["w"], r["zh"][:30]))
    for letter, bucket in shards.items():
        for w_k, sv in bucket.items():
            for s_item in sv.get("s", []):
                if s_item.get("zh") and any(c in t2s.strict_trad for c in s_item["zh"]):
                    trad_hits.append((w_k, s_item["zh"][:30]))
            for e_item in sv.get("ex", []):
                if e_item.get("zh") and any(c in t2s.strict_trad for c in e_item["zh"]):
                    trad_hits.append((w_k, e_item["zh"][:30]))
    print(f"[自检 3] 全量繁体扫描：{len(trad_hits)} 条")
    assert len(trad_hits) == 0, f"发现繁体: {trad_hits[:5]}"

    # 自检 4：释义洁净度 & 上限守卫（每词 <= 15 义项，<= 10 例句）
    no_zh = [r["w"] for r in words_out if not r["zh"]]
    has_r = [r["w"] for r in words_out if "\\r" in r["zh"] or "\r" in r["zh"]]
    bad_par = [r["w"] for r in words_out if r["zh"].count("(") != r["zh"].count(")") or r["zh"].count("（") != r["zh"].count("）")]
    over_senses = [wk for b in shards.values() for wk, sv in b.items() if len(sv.get("s", [])) > 15]
    over_ex = [wk for b in shards.values() for wk, sv in b.items() if len(sv.get("ex", [])) > 10]
    print(f"[自检 4] 洁净与上限：空={len(no_zh)}，\\r={len(has_r)}，半边括号={len(bad_par)}，超15义项={len(over_senses)}，超10例句={len(over_ex)}")
    assert not no_zh and not has_r and not bad_par and not over_senses and not over_ex

    # 自检 5：废词清零 & 不规则动词无误判
    junk_left = [w for w in PDF_JUNK_WORDS if w in words_by_w]
    irr_bad = [v["base"] for v in irregular_verbs if v["base"] in NOT_IRREGULAR]
    print(f"[自检 5] PDF 碎片残留：{junk_left} | 不规则动词误判：{irr_bad}")
    assert not junk_left and not irr_bad

    # 自检 6：牛津变形/标签洁净度、精简例句覆盖率与词组锚点完好率
    glued_vfr = [
        (wk, vf["w"]) for b in shards.values() for wk, sv in b.items()
        for vf in sv.get("vfr", []) if re.search(r"[\u4e00-\u9fff]|English", vf["w"])
    ]
    glued_inf = [
        (wk, inf) for b in shards.values() for wk, sv in b.items()
        for inf in sv.get("infl", []) if re.search(r"[A-Za-z][\u4e00-\u9fff]|[\u4e00-\u9fff][A-Za-z]", inf)
    ]
    zero_brief_ex = [
        wk for b in shards.values() for wk, sv in b.items()
        if sv.get("ex") and not any(e.get("si") in {i for i, s in enumerate(sv.get("s", [])) if s.get("b")} for e in sv["ex"])
    ]
    dead_anchors = [p["p"] for p in phrases_out if p["a"] not in words_by_w]
    print(f"[自检 6] 变形洁净与锚点：vfr中英粘连={len(glued_vfr)}，infl粘连={len(glued_inf)}，精简无例句={len(zero_brief_ex)}，词组死锚点={len(dead_anchors)}/{len(phrases_out)}")
    assert not glued_vfr and not glued_inf and not zero_brief_ex

    # 自检 7：重点词与此前修复项抽查
    print("[自检 7] 重点词抽查：")
    for w in ["tackle", "phenomenon", "depend", "deprive", "rid", "behalf", "dive", "fulfil", "happy", "go", "qingtuan"]:
        if w not in words_by_w:
            continue
        r = words_by_w[w]
        sd = shards[shard_bucket(w)].get(w, {})
        bs = sum(1 for x in sd.get("s", []) if x.get("b"))
        ts = len(sd.get("s", []))
        exn = len(sd.get("ex", []))
        print(
            f"  {w:11s} | src={r['src']:4s} | zh={r['zh'][:22]:22s} | senses={bs}/{ts} | ex={exn} | vfr={len(sd.get('vfr',[]))}"
        )

    # 自检 8：体积报数
    main_mb = os.path.getsize(OUT_JS) / (1024 * 1024)
    shard_mb = total_shard_bytes / (1024 * 1024)
    print(f"\n[统计报数 v0.39]")
    print(f"  词表总数：{len(words_out)} 词（牛津高阶覆盖 {len(oald_parsed)} 词 = {len(oald_parsed)*100/len(words_out):.1f}%；纯人名/专名兜底 {fallback_proper_cnt} 词）")
    print(f"  牛津例句覆盖：{oald_ex_covered} 词 | 官方不规则变形：{oald_infl_count} 词 | 官方 Word Family：{oald_wf_count} 词")
    print(f"  牛津习语/短语动词覆盖：{oald_idm_count} 词 | 牛津搭配提示覆盖：{oald_col_count} 词")
    print(f"  词组与搭配总栏：{len(phrases_out)} 条（有效跳转锚点 {len(phrases_out)-len(dead_anchors)} 条） | 不规则动词表：{len(irregular_verbs)} 个 | 课本完整自然段：{len(compact_paras)} 段（覆盖 {tb_para_covered} 词）")
    print(f"  文件体积：english/data.js = {main_mb:.2f} MB | english/oald/a..z.js 合计 = {shard_mb:.2f} MB（均每分片 {shard_mb*1024/26:.0f} KB）")


if __name__ == "__main__":
    main()
