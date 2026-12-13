#!/usr/bin/env python3
"""
牛津高阶英汉双解词典（english/OALDdict/oald.mdx）纯标准库解析器（零第三方依赖）。

功能：
  1. 读取未加密 MDX v2.0 索引与记录块（struct + zlib + LRU 块缓存）
  2. 彻底剥离 <script>（含 51.la 统计代码）与样式标签，用标准库 HTMLParser 构建 DOM 树
  3. 为每个单词抽取结构化字段：
     - 音节拆分（syl）、英/美双音标（uk/us，含重音）、Oxford 3000/5000 与 CEFR 等级
     - 义项（总上限 15 条，跨词性均衡；标记精简核心义项 <= 6 条，含语法与搭配框架）
     - 双语例句（总上限 10 句，先保每个核心义项至少 1 句，人工译文优先，机翻标 ai=1）
     - 官方不规则变形（infl，如 stimulus -> stimuli 含音标）与动词五态（vf）
     - 官方 Word Family（wf，仅用牛津原生词族栏，不猜测）
     - 牛津习语（idm，最多 5 条）、短语动词（pv，最多 3 条，自动反查双解）与搭配提示（col）
  4. 提供多词词组反查接口，供 phrases.py 从牛津直接匹配课文里出现的习语与短语动词
"""
import os
import re
import struct
import zlib
from collections import OrderedDict
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_MDX = os.path.join(ROOT, "OALDdict", "oald.mdx")

POS_ABBR = {
    "noun": "n.",
    "verb": "v.",
    "adjective": "adj.",
    "adverb": "adv.",
    "preposition": "prep.",
    "conjunction": "conj.",
    "pronoun": "pron.",
    "determiner": "det.",
    "exclamation": "excl.",
    "number": "num.",
    "modal verb": "modal v.",
    "auxiliary verb": "aux. v.",
    "linking verb": "link. v.",
    "phrasal verb": "phr. v.",
    "idiom": "idiom",
    "indefinite article": "art.",
    "definite article": "art.",
    "prefix": "prefix",
    "suffix": "suffix",
    "abbreviation": "abbr.",
    "symbol": "sym.",
}

CEFR_RANK = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6}
VOID_TAGS = {"img", "br", "hr", "input", "link", "meta", "area", "base", "col", "embed", "param", "source", "track", "wbr"}


class _Node:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag, attrs=None, text=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.text = text

    def cls_list(self):
        c = self.attrs.get("class")
        return c.split() if c else ()

    def has_class(self, name):
        return name in self.cls_list()

    def iter_elements(self):
        yield self
        for ch in self.children:
            if ch.tag is not None:
                yield from ch.iter_elements()

    def find_all(self, tag=None, cls=None, attr=None):
        out = []
        for n in self.iter_elements():
            if tag and n.tag != tag:
                continue
            if cls and not n.has_class(cls):
                continue
            if attr and n.attrs.get(attr[0]) != attr[1]:
                continue
            out.append(n)
        return out

    def find(self, tag=None, cls=None, attr=None):
        for n in self.iter_elements():
            if tag and n.tag != tag:
                continue
            if cls and not n.has_class(cls):
                continue
            if attr and n.attrs.get(attr[0]) != attr[1]:
                continue
            return n
        return None

    def get_text(self, exclude_tags=(), exclude_cls=()):
        parts = []

        def walk(node):
            if node.tag is None:
                parts.append(node.text)
                return
            if node.tag == "br":
                parts.append(" ")
                return
            if node.tag in exclude_tags:
                return
            if exclude_cls and any(c in exclude_cls for c in node.cls_list()):
                return
            for ch in node.children:
                walk(ch)

        walk(self)
        s = "".join(parts)
        s = re.sub(r"\s+", " ", s).strip()
        s = re.sub(r"\s+([,.;:!?])", r"\1", s)
        s = re.sub(r"\(\s+", "(", s)
        s = re.sub(r"\s+\)", ")", s)
        return s


class _MiniDOM(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(_Node(None, text=data))


def _parse_dom(html):
    # 先彻底移除所有 <script>/<style> 标签（包括 51.la 统计脚本）
    cleaned = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.S | re.I)
    cleaned = re.sub(r"<style[^>]*>.*?</style>", "", cleaned, flags=re.S | re.I)
    parser = _MiniDOM()
    parser.feed(cleaned)
    return parser.root


def _clean_zh(s):
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", s or "")
    s = re.sub(r"[\u00a0\u2000-\u200a\u202f\u3000]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _norm_en_quotes(s):
    """把英文文本中的弯撇号/弯引号统一为标准英文半角 ' 与 \"，并清除零宽字符与异常空白。"""
    if not s:
        return s
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", s)
    s = re.sub(r"[\u00a0\u2000-\u200a\u202f\u3000]", " ", s)
    return s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def _norm_pos(raw_pos):
    p = (raw_pos or "").strip(" ,.;\t\r\n").lower()
    if "," in p:
        parts = [POS_ABBR.get(x.strip(), x.strip()) for x in p.split(",") if x.strip()]
        return " / ".join(dict.fromkeys(parts))
    return POS_ABBR.get(p, p)


class OALDDict:
    """读取 english/OALDdict/oald.mdx 并按需解析条目。"""

    def __init__(self, mdx_path=DEFAULT_MDX, cache_blocks=256):
        self.mdx_path = mdx_path
        self._fp = open(mdx_path, "rb")
        self._cache = OrderedDict()
        self._cache_cap = cache_blocks
        self.keys = []          # [(record_offset, key_str), ...]
        self.meta = []          # [(decomp_start, decomp_end, comp_off, comp_sz), ...]
        self.exact_idx = {}     # key -> first index
        self.lower_idx = {}     # key.lower() -> [(index, key), ...]
        self._load_index()

    def close(self):
        if self._fp:
            self._fp.close()
            self._fp = None

    def _load_index(self):
        f = self._fp
        f.seek(0)
        hlen = struct.unpack(">I", f.read(4))[0]
        hdr_bytes = f.read(hlen)
        f.read(4)  # adler32
        hdr = hdr_bytes.decode("utf-16-le", errors="replace")
        enc_m = re.search(r'Encoding="([^"]+)"', hdr)
        encoding = enc_m.group(1) if enc_m else "UTF-8"
        if encoding.upper() in ("", "UTF8", "UTF-8"):
            encoding = "utf-8"
        self.encoding = encoding

        num_blocks, _num_entries, _ki_decomp, ki_comp, kb_len = struct.unpack(">5Q", f.read(40))
        f.read(4)
        kbc = f.read(ki_comp)
        kbi = zlib.decompress(kbc[8:]) if kbc[:4] == b"\x02\x00\x00\x00" else kbc[8:]

        pos = 0
        sizes = []
        for _ in range(num_blocks):
            pos += 8
            fk = struct.unpack(">H", kbi[pos:pos + 2])[0]
            pos += 2 + fk + 1
            lk = struct.unpack(">H", kbi[pos:pos + 2])[0]
            pos += 2 + lk + 1
            sizes.append(struct.unpack(">2Q", kbi[pos:pos + 16]))
            pos += 16

        kraw = f.read(kb_len)
        keys = []
        kp = 0
        for cs, _ds in sizes:
            blk = kraw[kp:kp + cs]
            kp += cs
            raw = zlib.decompress(blk[8:]) if blk[:4] == b"\x02\x00\x00\x00" else blk[8:]
            p = 0
            n = len(raw)
            while p < n:
                off = struct.unpack(">Q", raw[p:p + 8])[0]
                p += 8
                nul = raw.index(b"\x00", p)
                keys.append((off, raw[p:nul].decode(encoding, errors="replace")))
                p = nul + 1
        self.keys = keys

        for i, (_, k) in enumerate(keys):
            self.exact_idx.setdefault(k, i)
            self.lower_idx.setdefault(k.lower(), []).append((i, k))

        nrb, _, _, _ = struct.unpack(">4Q", f.read(32))
        rbs = [struct.unpack(">2Q", f.read(16)) for _ in range(nrb)]
        rs = f.tell()
        co = rs
        do = 0
        meta = []
        for cs, ds in rbs:
            meta.append((do, do + ds, co, cs))
            co += cs
            do += ds
        self.meta = meta

    def _get_block(self, m):
        if m in self._cache:
            self._cache.move_to_end(m)
            return self._cache[m]
        ds, de, co, cs = self.meta[m]
        self._fp.seek(co)
        blk = self._fp.read(cs)
        raw = zlib.decompress(blk[8:]) if blk[:4] == b"\x02\x00\x00\x00" else blk[8:]
        self._cache[m] = raw
        if len(self._cache) > self._cache_cap:
            self._cache.popitem(last=False)
        return raw

    def _read_idx(self, i):
        off, _ = self.keys[i]
        noff = self.keys[i + 1][0] if i + 1 < len(self.keys) else None
        lo, hi = 0, len(self.meta) - 1
        while lo <= hi:
            m = (lo + hi) // 2
            ds, de, _co, _cs = self.meta[m]
            if off < ds:
                hi = m - 1
            elif off >= de:
                lo = m + 1
            else:
                raw = self._get_block(m)
                s = off - ds
                e = (noff - ds) if (noff is not None and noff <= de) else len(raw)
                return raw[s:e].rstrip(b"\x00").decode(self.encoding, errors="replace")
        return None

    def lookup_raw(self, word, visited=None):
        """查找词头并自动跟踪 @@@LINK= 跳转（防环），返回 (命中键, 原始HTML) 或 None。"""
        if not word:
            return None
        if visited is None:
            visited = set()
        cands = []
        if word in self.exact_idx:
            cands.append(self.exact_idx[word])
        lw = word.lower()
        if lw in self.exact_idx and self.exact_idx[lw] not in cands:
            cands.append(self.exact_idx[lw])
        for ci, _ in self.lower_idx.get(lw, ()):
            if ci not in cands:
                cands.append(ci)
        for ci in cands:
            if ci in visited:
                continue
            visited.add(ci)
            val = self._read_idx(ci)
            if not val:
                continue
            if val.startswith("@@@LINK="):
                tgt = val[8:].strip()
                res = self.lookup_raw(tgt, visited)
                if res:
                    return res
            else:
                return self.keys[ci][1], val
        return None

    def has_word(self, word):
        return word.lower() in self.lower_idx

    def all_multiword_keys(self):
        """返回 OALD 中所有 2~5 词的纯字母/空格短语键（小写），用于课文词组匹配。"""
        out = set()
        for kl in self.lower_idx.keys():
            if " " not in kl or kl.startswith("@"):
                continue
            if re.match(r"^[a-z]+(?: [a-z]+){1,4}$", kl):
                out.add(kl)
        return out

    def lookup_phrase(self, phrase):
        """查询词组/习语/短语动词，返回精简的 {en, zh, ex} 或 None。
        优先命中连字符独立多词条（如 mobile-phone/summer-camp/close-down），避免被单字重定向误抓基词第一义
        （如 mobile phone -> cell 细胞、in case of emergency -> ice 冰、giving up -> give 给）。
        """
        pl = phrase.strip().lower()
        pl_words = [w for w in re.split(r"[^a-z]+", pl) if w]

        # 优先查连字符多词条，再查原短语（防止 mobile phone 先命 plain -> @@@LINK=cell）
        res = self.lookup_raw(phrase.replace(" ", "-"))
        if res and " " not in res[0] and "-" not in res[0]:
            res_plain = self.lookup_raw(phrase)
            if res_plain and (" " in res_plain[0] or "-" in res_plain[0]):
                res = res_plain
        if not res:
            res = self.lookup_raw(phrase)
        if not res:
            return None

        k, html = res
        dom = _parse_dom(html)
        kl = k.lower()
        is_single_word_target = (" " not in kl and "-" not in kl and kl != pl.replace(" ", ""))

        sense = None
        if is_single_word_target:
            # 1) 在目标页的习语/短语动词块里精确查找该词组（如 by chance、now that）
            def _norm_p(txt):
                t = re.sub(r"\([^)]*\)", " ", txt.lower())
                t = re.sub(r"[^a-z]+", " ", t)
                return re.sub(r"\s+", " ", t).strip()

            for blk in dom.find_all("span", "idm-g") + dom.find_all("span", "pv-g"):
                hd = blk.find("span", "idm") or blk.find("span", "pv")
                if not hd:
                    continue
                ht_raw = hd.get_text(exclude_tags=("labelx",))
                # 支持用 | 分隔的多种写法（如 "by chance | by any chance"）
                variants = [_norm_p(v) for v in ht_raw.split("|")]
                if any(v == pl or pl in v.split() and len(pl_words) == 1 or (v and (v == pl or v.startswith(pl + " ") or v.endswith(" " + pl))) for v in variants):
                    s_hit = blk.find("li", "sense")
                    if s_hit:
                        sense = s_hit
                        break

            # 2) 若是全大写缩写条目（如 ICE = in case of emergency），找定义/词头明确对应的 div.entry
            if not sense:
                for ent in dom.find_all("div", "entry"):
                    hw_t, pos_t = self._entry_hw_pos(ent)
                    s_cand = ent.find("li", "sense")
                    if not s_cand:
                        continue
                    d_cand = s_cand.find("span", "def")
                    en_cand = d_cand.get_text(exclude_cls=("collapse",), exclude_tags=("labelx", "unboxx", "chn")).lower() if d_cand else ""
                    if (hw_t.isupper() or pos_t == "abbr.") and (pl in en_cand or pl in s_cand.get_text().lower()):
                        sense = s_cand
                        break

            # 3) 若仍未命中子条目：若重定向目标键就是短语中的某个组成词或其词根，或为已知无关基词，直接放弃，绝不拿基词第一义冒充
            if not sense:
                # 判定目标单词是否为短语成分或其词根（如 broke->break, giving->give, grew->grow, held->hold, left->leave）
                is_component = any(
                    kl == w or (len(kl) >= 3 and (w.startswith(kl[:3]) or kl.startswith(w[:3])))
                    for w in pl_words
                )
                if is_component or kl in ("ice", "cell", "allowance", "go", "get", "be", "have", "make", "do", "take", "give", "come", "put", "set", "run", "hold", "leave", "carry", "grow", "break"):
                    return None
                sense = dom.find("li", "sense")
        else:
            sense = dom.find("li", "sense")

        if not sense:
            return None
        d_el = sense.find("span", "def")
        deft = sense.find("deft")
        zh_el = deft.find("chn") if deft else None
        en = _norm_en_quotes(d_el.get_text(exclude_cls=("collapse",), exclude_tags=("labelx", "unboxx", "chn"))) if d_el else ""
        zh = _clean_zh(zh_el.get_text()) if zh_el else ""
        if not zh and not en:
            return None
        # 取第一句非 AI 例句
        ex_pair = None
        for sp in sense.find_all("span", "x"):
            xt = sp.find("xt")
            xzh = _clean_zh(xt.find("chn").get_text()) if (xt and xt.find("chn")) else ""
            is_ai = bool(xt and xt.find("ai"))
            xen = _norm_en_quotes(sp.get_text(exclude_tags=("xt", "unxt", "a", "labelx", "chn")))
            if xen:
                if ex_pair is None or (ex_pair[2] and not is_ai):
                    ex_pair = (xen, xzh, is_ai)
                    if not is_ai:
                        break
        out = {"en": en[:220], "zh": zh[:160]}
        if ex_pair:
            out["ex"] = {"en": ex_pair[0], "zh": ex_pair[1]}
            if ex_pair[2]:
                out["ex"]["ai"] = 1
        return out

    def _entry_hw_pos(self, ent):
        """提取单个 div.entry 的干净词头（去音节点 · 与同形编号尾数）及词性。"""
        webtop = ent.find("div", "webtop")
        hw_txt = ""
        pos_raw = ""
        if webtop:
            hw = webtop.find("h1", "headword")
            if hw:
                hw_txt = hw.get_text().replace("·", "").strip()
                hw_txt = re.sub(r"\d+$", "", hw_txt)
            pos_n = webtop.find("span", "pos")
            if pos_n:
                pos_raw = pos_n.get_text().strip(" ,.;\t\r\n").lower()
        return hw_txt, pos_raw

    def get_headwords(self, word):
        """返回 OALD 中与 word 同拼写的规范词头写法列表（去音节点、排除捆绑的词缀与缩写点词条）。"""
        res = self.lookup_raw(word)
        if not res:
            return []
        _, html = res
        wl = word.lower()
        out = []
        for m in re.finditer(r'<div class="entry"[^>]*>.*?<div class="webtop">(.*?)</div>', html, re.S):
            wt = m.group(1)
            m_hw = re.search(r'<h1[^>]*class="headword"[^>]*>(.*?)</h1>', wt, re.S)
            m_pos = re.search(r'<span class="pos"[^>]*>(.*?)</span>', wt, re.S)
            if not m_hw:
                continue
            hw = re.sub(r"<[^>]+>", "", m_hw.group(1)).replace("·", "").strip()
            hw = re.sub(r"\d+$", "", hw)
            pos = re.sub(r"<[^>]+>", "", m_pos.group(1)).strip(" ,.;").lower() if m_pos else ""
            if hw.startswith("-") or hw.endswith("-") or hw.endswith(".") or pos in ("prefix", "suffix", "combining form"):
                continue
            if hw.lower() == wl and hw not in out:
                out.append(hw)
        return out

    def parse_word(self, word, seen_forms=None, prefer_case=None, strict_case=True,
                   max_senses=15, max_brief_senses=6, max_examples=10):
        """
        解析单个词的完整牛津双解结构。
        - 若原形未命中，自动尝试 seen_forms 中的实际写法。
        - 自动过滤捆绑在普通词里的词缀条目（-able/-an/i-）与带点缩写（do./in./no.）。
        - 默认按 prefer_case（缺省为 word 本身）严格区分大小写：绝不把大写缩写 PACE 混进小写 pace，
          也绝不把小写 china（瓷器）混进大写 China（中国）。
        - 支持顶层 span.idm-g（must-read/must-see）与 span.pv-g（pick-up）。
        """
        res = self.lookup_raw(word)
        matched_via = word
        if not res and seen_forms:
            for sf in seen_forms:
                if sf != word and self.has_word(sf):
                    res = self.lookup_raw(sf)
                    if res:
                        matched_via = sf
                        break
        if not res:
            return None

        matched_key, html = res
        dom = _parse_dom(html)
        entries = dom.find_all("div", "entry")
        if not entries:
            # 兜底支持顶层习语/短语动词条目（如 must-read / must-see）
            top_ig = dom.find("span", "idm-g") or dom.find("span", "pv-g")
            if not top_ig:
                return None
            entries = [top_ig]

        # 过滤捆绑在普通词中的词缀与带点缩写条目（仅当存在正常条目时过滤，保留纯词缀教学词如 -ing/-ness）
        wl = word.lower()
        target_case = prefer_case or word
        if len(entries) > 1:
            meta_list = [(ent, *self._entry_hw_pos(ent)) for ent in entries]
            if not (wl.startswith("-") or wl.endswith("-")):
                non_affix = [
                    x for x in meta_list
                    if not (x[1].startswith("-") or x[1].endswith("-") or x[2] in ("prefix", "suffix", "combining form"))
                ]
                if non_affix:
                    meta_list = non_affix
            if not wl.endswith("."):
                non_dot = [x for x in meta_list if not x[1].endswith(".")]
                if non_dot:
                    meta_list = non_dot
            if target_case:
                exact_case = [x for x in meta_list if x[1] == target_case]
                other_case = [x for x in meta_list if x[1] != target_case]
                if exact_case:
                    if strict_case:
                        meta_list = exact_case
                    else:
                        meta_list = exact_case + other_case
                elif strict_case:
                    tl = target_case.lower()
                    filtered = [x for x in meta_list if not (x[1] and x[1].lower() == tl and x[1] != target_case)]
                    if not filtered:
                        return None
                    meta_list = filtered
            entries = [x[0] for x in meta_list]
        elif len(entries) == 1 and strict_case and target_case:
            hw0, _ = self._entry_hw_pos(entries[0])
            if hw0 and hw0.lower() == target_case.lower() and hw0 != target_case:
                return None

        syl = ""
        uk_ipa = ""
        us_ipa = ""
        ox_list = ""
        best_cefr = ""
        pos_list = []
        infl_texts = []
        infl_tokens = set()
        verb_forms = {}        # p/d/i/3 -> str
        verb_forms_rich = []   # [{lab, form, ipa}]
        word_family = []       # [{w, pos, opp}]
        wf_seen = set()
        idioms = []            # [{p, en, zh, ex?}]
        idm_seen = set()
        pv_names = []          # 待反查的短语动词名
        collocations = []      # [{cat, items}]
        col_seen = set()

        # 按词性收集所有主义项（严格排除 div.idioms 里的义项）
        entries_senses = []    # [(pos_abbr, [sense_dict, ...]), ...]

        for ent in entries:
            webtop = ent.find("div", "webtop")
            pos_raw = ""
            if webtop:
                hw = webtop.find("h1", "headword")
                if hw:
                    if not syl and hw.attrs.get("syllable"):
                        syl = hw.attrs["syllable"].strip()
                    if hw.attrs.get("ox3000") == "y":
                        ox_list = "Ox3000"
                    elif hw.attrs.get("ox5000") == "y" and ox_list != "Ox3000":
                        ox_list = "Ox5000"
                pos_n = webtop.find("span", "pos")
                if pos_n:
                    pos_raw = _norm_pos(pos_n.get_text())
                    if pos_raw and pos_raw not in pos_list:
                        pos_list.append(pos_raw)
                elif ent.has_class("idm-g"):
                    pos_raw = "idiom"
                    if pos_raw not in pos_list:
                        pos_list.append(pos_raw)

                # CEFR symbols
                for sym in webtop.find_all("span"):
                    for c in sym.cls_list():
                        m = re.match(r"ox[35]ksym_([abc][12])$", c)
                        if m:
                            lv = m.group(1).upper()
                            if not best_cefr or CEFR_RANK.get(lv, 9) < CEFR_RANK.get(best_cefr, 9):
                                best_cefr = lv

                # UK / US IPA（只取顶层 webtop 的，不取 verb_forms_table 里的）
                ph_box = None
                for ch in webtop.children:
                    if ch.tag == "span" and ch.has_class("phonetics"):
                        ph_box = ch
                        break
                if ph_box:
                    if not uk_ipa:
                        br = ph_box.find("div", "phons_br")
                        if br:
                            pn = br.find("span", "phon")
                            if pn:
                                uk_ipa = pn.get_text()
                    if not us_ipa:
                        us = ph_box.find("div", "phons_n_am")
                        if us:
                            pn = us.find("span", "phon")
                            if pn:
                                us_ipa = pn.get_text()

                # 官方 Inflections（如 stimulus -> plural stimuli /ˈstɪmjəlaɪ/，排除中文 labelx 防止中英粘连）
                for inf_div in webtop.find_all("div", "inflections"):
                    for inf_f in inf_div.find_all("span", "inflected_form"):
                        tok = inf_f.get_text(exclude_tags=("labelx",)).lower()
                        if tok:
                            infl_tokens.add(tok)
                    raw_inf = inf_div.get_text(exclude_cls=("phons_n_am",), exclude_tags=("labelx",)).strip("() ")
                    if raw_inf and raw_inf not in infl_texts:
                        infl_texts.append(raw_inf)

                # 官方 Verb Forms（仅取第一个动词条目的完整五态；剔除地区标签防止混入词形，并合并同态变体如 dived / dove）
                if not verb_forms_rich:
                    vf_box = webtop.find("span", attr=("unbox", "verbforms"))
                    if vf_box:
                        vfr_by_lab = {}
                        lab_order = []
                        lab_map = {
                            "root": ("原形", None),
                            "thirdps": ("三单", "3"),
                            "past": ("过去式", "p"),
                            "pastpart": ("过去分词", "d"),
                            "prespart": ("现在分词", "i"),
                        }
                        for tr in vf_box.find_all("tr", "verb_form"):
                            f_attr = tr.attrs.get("form", "")
                            if f_attr not in lab_map:
                                continue
                            td_f = tr.find("td", "verb_form")
                            td_p = tr.find("td", "verb_phons")
                            if not td_f:
                                continue
                            form_word = td_f.get_text(exclude_cls=("vf_prefix", "labels", "geo"), exclude_tags=("labelx",)).strip()
                            form_word = re.sub(r"\([^)]*\)", "", form_word).strip(" ,;/")
                            br_p = td_p.find("div", "phons_br") if td_p else None
                            f_ipa = br_p.find("span", "phon").get_text() if (br_p and br_p.find("span", "phon")) else ""
                            if not form_word or not re.search(r"[A-Za-z]", form_word):
                                continue
                            for tok in re.split(r"[/,;]+", form_word):
                                tl = tok.strip().lower().replace("’", "'")
                                if tl and re.match(r"^[a-z'-]+$", tl):
                                    infl_tokens.add(tl)
                            lab_zh, ex_k = lab_map[f_attr]
                            if ex_k:
                                if ex_k not in verb_forms:
                                    verb_forms[ex_k] = form_word
                                elif form_word.lower() not in [x.strip().lower() for x in verb_forms[ex_k].split("/")]:
                                    verb_forms[ex_k] = verb_forms[ex_k] + " / " + form_word
                            if lab_zh not in vfr_by_lab:
                                vfr_by_lab[lab_zh] = {"lab": lab_zh, "w": form_word, "ipa": f_ipa}
                                lab_order.append(lab_zh)
                            else:
                                cur_ws = [x.strip().lower() for x in vfr_by_lab[lab_zh]["w"].split("/")]
                                if form_word.lower() not in cur_ws:
                                    vfr_by_lab[lab_zh]["w"] += " / " + form_word
                        verb_forms_rich = [vfr_by_lab[k] for k in lab_order]

            # 官方 Word Family（不猜测，只取牛津原生词族）
            for wf_box in ent.find_all("span", attr=("unbox", "wordfamily")):
                for li in wf_box.find_all("li"):
                    wfw = li.find("span", "wfw")
                    wfp = li.find("span", "wfp")
                    wfo = li.find("span", "wfo")
                    if wfw:
                        ww = wfw.get_text().strip()
                        if ww and ww.lower() not in wf_seen:
                            wf_seen.add(ww.lower())
                            item = {"w": ww, "pos": _norm_pos(wfp.get_text()) if wfp else ""}
                            if wfo:
                                item["opp"] = wfo.get_text().strip("() ")
                            word_family.append(item)

            # 主义项（优先从 ent 直接子级的 ol.senses_multiple / ol.sense_single 抽，若无则支持 span.pv-g 内的 ol）
            ol_nodes = [
                ch for ch in ent.children
                if ch.tag == "ol" and (ch.has_class("senses_multiple") or ch.has_class("sense_single"))
            ]
            if not ol_nodes:
                for ch in ent.children:
                    if ch.tag == "span" and ch.has_class("pv-g"):
                        for sub in ch.children:
                            if sub.tag == "ol" and (sub.has_class("senses_multiple") or sub.has_class("sense_single")):
                                ol_nodes.append(sub)

            cur_senses = []
            for ch in ol_nodes:
                for li in ch.find_all("li", "sense"):
                    d_el = li.find("span", "def")
                    if not d_el:
                        continue
                    en_def = _norm_en_quotes(d_el.get_text(exclude_cls=("collapse",), exclude_tags=("labelx", "unboxx", "chn")))
                    if not en_def:
                        continue
                    deft = li.find("deft")
                    zh_el = deft.find("chn") if deft else None
                    zh_def = _clean_zh(zh_el.get_text()) if zh_el else ""
                    def_ai = bool(zh_el and zh_el.find("ai"))

                    gr_el = li.find("span", "grammar")
                    cf_el = li.find("span", "cf")
                    lb_el = li.find("span", "labels")
                    s_cefr = (li.attrs.get("cefr") or li.attrs.get("fkcefr") or "").upper()
                    if s_cefr and (not best_cefr or CEFR_RANK.get(s_cefr, 9) < CEFR_RANK.get(best_cefr, 9)):
                        best_cefr = s_cefr

                    # 收集该义项下的主例句（span.x 内含 xt）与 Extra Examples（span.unx 同级紧跟 <undt>/<unxt>）
                    s_examples = []
                    for ul in li.find_all("ul", "examples"):
                        for ex_li in ul.find_all("li"):
                            sp = ex_li.find("span", "x")
                            is_unx = False
                            if not sp:
                                sp = ex_li.find("span", "unx")
                                is_unx = bool(sp)
                            if not sp:
                                continue
                            if not is_unx:
                                xt = sp.find("xt") or ex_li.find("xt")
                            else:
                                xt = ex_li.find("undt") or ex_li.find("unxt") or sp.find("unxt")
                            chn = xt.find("chn") if xt else None
                            xzh = _clean_zh(chn.get_text()) if chn else ""
                            is_ai = bool(chn and chn.find("ai"))
                            xen = _norm_en_quotes(sp.get_text(exclude_tags=("xt", "unxt", "undt", "a", "labelx", "chn")))
                            if xen and len(xen) >= 12:
                                s_examples.append({
                                    "en": xen,
                                    "zh": xzh,
                                    "ai": 1 if is_ai else 0,
                                    "extra": 1 if is_unx else 0,
                                })

                    # 收集该义项内嵌的 Oxford Collocations Dictionary（snippet）
                    for col_box in li.find_all("span", attr=("unbox", "snippet")):
                        body_sp = col_box.find("span", "body")
                        if not body_sp:
                            continue
                        cur_cat = ""
                        for cch in body_sp.children:
                            if cch.tag == "span" and cch.has_class("unbox"):
                                cur_cat = _norm_en_quotes(cch.get_text(exclude_tags=("labelx",)))
                            elif cch.tag == "ul" and cch.has_class("collocs_list"):
                                items = [
                                    _norm_en_quotes(cli.get_text(exclude_tags=("labelx",)))
                                    for cli in cch.find_all("li")
                                    if cli.get_text(exclude_tags=("labelx",)) and cli.get_text(exclude_tags=("labelx",)) not in ("…", "...")
                                ]
                                if items and cur_cat and cur_cat not in col_seen and len(collocations) < 4:
                                    col_seen.add(cur_cat)
                                    collocations.append({"cat": cur_cat, "items": items[:6]})

                    sd = {
                        "pos": pos_raw,
                        "g": _norm_en_quotes(gr_el.get_text(exclude_tags=("labelx",))) if gr_el else "",
                        "cf": _norm_en_quotes(cf_el.get_text(exclude_tags=("labelx",))) if cf_el else "",
                        "lb": _norm_en_quotes(lb_el.get_text(exclude_tags=("labelx",))) if lb_el else "",
                        "cefr": s_cefr,
                        "en": en_def,
                        "zh": zh_def,
                        "ai": 1 if def_ai else 0,
                        "_exs": s_examples,
                    }
                    cur_senses.append(sd)
            if cur_senses:
                entries_senses.append((pos_raw, cur_senses))

            # 习语（div.idioms，最多 6 条）
            idm_div = ent.find("div", "idioms")
            if idm_div and len(idioms) < 6:
                for ig in idm_div.find_all("span", "idm-g"):
                    if len(idioms) >= 6:
                        break
                    idm_el = ig.find("span", "idm")
                    if not idm_el:
                        continue
                    idm_txt = _norm_en_quotes(idm_el.get_text(exclude_tags=("labelx",)))
                    if not idm_txt or idm_txt.lower() in idm_seen:
                        continue
                    s0 = ig.find("li", "sense")
                    if not s0:
                        continue
                    d0 = s0.find("span", "def")
                    deft0 = s0.find("deft")
                    z0 = deft0.find("chn") if deft0 else None
                    en0 = _norm_en_quotes(d0.get_text(exclude_cls=("collapse",), exclude_tags=("labelx", "unboxx", "chn"))) if d0 else ""
                    zh0 = _clean_zh(z0.get_text()) if z0 else ""
                    if not en0 and not zh0:
                        continue
                    idm_seen.add(idm_txt.lower())
                    rec_idm = {"p": idm_txt, "en": en0[:180], "zh": zh0[:120], "k": "idiom"}
                    x0 = s0.find("span", "x")
                    if x0:
                        xt0 = x0.find("xt")
                        xzh0 = _clean_zh(xt0.find("chn").get_text()) if (xt0 and xt0.find("chn")) else ""
                        xen0 = _norm_en_quotes(x0.get_text(exclude_tags=("xt", "a", "labelx", "chn")))
                        if xen0:
                            rec_idm["ex"] = [xen0, xzh0]
                    idioms.append(rec_idm)

            # 短语动词链接（aside.phrasal_verb_links），最多挑 4 个反查（合计习语+短语动词最多 10 条）
            pv_aside = ent.find("aside", "phrasal_verb_links")
            if pv_aside and len(pv_names) < 4:
                for xh in pv_aside.find_all("span", "xh"):
                    pv_t = _norm_en_quotes(xh.get_text(exclude_tags=("labelx",)).strip())
                    if pv_t and pv_t.lower() not in idm_seen and pv_t not in pv_names:
                        pv_names.append(pv_t)
                        if len(pv_names) >= 4:
                            break

        # 反查短语动词释义（最多 4 条），并入 idioms 列表（区分 k="pv"）
        for pv_t in pv_names:
            pv_info = self.lookup_phrase(pv_t)
            if pv_info:
                rec_pv = {"p": pv_t, "en": pv_info["en"][:180], "zh": pv_info["zh"][:120], "k": "pv"}
                if pv_info.get("ex"):
                    rec_pv["ex"] = [pv_info["ex"]["en"], pv_info["ex"]["zh"]]
                idioms.append(rec_pv)

        # 特殊兜底：对于 depend / deprive / rid / behalf / afar / fend / nutshell 这类在牛津里
        # 只靠短语动词（depend on, deprive of）或习语（on behalf of, from afar, in a nutshell）释义的词，
        # 自动把它的短语动词与习语提炼成主义项，绝不让它们变成空释义！
        if not entries_senses and idioms:
            synth = []
            synth_by_en = {}
            for im in idioms[:4]:
                ex_list = []
                if im.get("ex") and im["ex"][0]:
                    ex_list.append({"en": im["ex"][0], "zh": im["ex"][1], "ai": 0, "extra": 0})
                en_k = (im.get("en") or "").strip().lower()
                if en_k and en_k in synth_by_en:
                    prev = synth_by_en[en_k]
                    if im["p"] not in prev["cf"]:
                        prev["cf"] = prev["cf"] + " / " + im["p"]
                    continue
                sd_s = {
                    "pos": pos_list[0] if pos_list else ("phr. v." if im.get("k") == "pv" else "idiom"),
                    "g": "",
                    "cf": im["p"],
                    "lb": "",
                    "cefr": "",
                    "en": im["en"],
                    "zh": im["zh"],
                    "ai": 0,
                    "_exs": ex_list,
                }
                if en_k:
                    synth_by_en[en_k] = sd_s
                synth.append(sd_s)
            if synth:
                entries_senses.append((synth[0]["pos"], synth))

        # 均衡裁剪义项：总上限 max_senses (15)，精简核心 <= max_brief_senses (6)
        kept_senses = []
        if entries_senses:
            total_avail = sum(len(s) for _, s in entries_senses)
            if total_avail <= max_senses:
                for _, s_list in entries_senses:
                    kept_senses.extend(s_list)
            else:
                quotas = [min(len(s), 2) for _, s in entries_senses]
                rem = max_senses - sum(quotas)
                for idx_p, (_, s_list) in enumerate(entries_senses):
                    if rem <= 0:
                        break
                    add = min(len(s_list) - quotas[idx_p], rem)
                    quotas[idx_p] += add
                    rem -= add
                for (_, s_list), q in zip(entries_senses, quotas):
                    kept_senses.extend(s_list[:q])

        # 标记精简模式展示哪些义项：每个词性取 2~3 条，总计不超过 max_brief_senses (6)
        pos_seen_cnt = {}
        n_pos_kept = len({s["pos"] for s in kept_senses})
        per_pos_cap = 3 if n_pos_kept == 1 else (3 if n_pos_kept == 2 else 2)
        brief_cnt = 0
        for s in kept_senses:
            pk = s["pos"]
            c = pos_seen_cnt.get(pk, 0)
            if brief_cnt < max_brief_senses and c < per_pos_cap:
                s["b"] = 1
                pos_seen_cnt[pk] = c + 1
                brief_cnt += 1

        # 若整词有例句，但精简义项恰好都无例句（如 anyhow/arcade/ms），把第一条带例句的义项也标为精简核心
        if kept_senses and not any(s.get("b") and s["_exs"] for s in kept_senses):
            for s in kept_senses:
                if s["_exs"]:
                    s["b"] = 1
                    break

        # 例句精选：总上限 max_examples (10)，先保证每个义项至少 1 句，再补足到 10 句；人工译文优先
        def ex_rank(e):
            return (e["ai"], e["extra"], abs(len(e["en"]) - 65))

        selected_ex = []
        used_en = set()
        per_sense_pool = []
        for sidx, s in enumerate(kept_senses):
            pool = sorted(s["_exs"], key=ex_rank)
            per_sense_pool.append((sidx, pool))

        # 第一轮：每个义项各拿 1 句（优先精简义项，再补其余义项）
        order_sidxs = [i for i, s in enumerate(kept_senses) if s.get("b")] + [i for i, s in enumerate(kept_senses) if not s.get("b")]
        for sidx in order_sidxs:
            if len(selected_ex) >= max_examples:
                break
            _, pool = per_sense_pool[sidx]
            for ex in pool:
                if ex["en"] not in used_en:
                    used_en.add(ex["en"])
                    rec_e = {"en": ex["en"], "zh": ex["zh"], "si": sidx}
                    if ex["ai"]:
                        rec_e["ai"] = 1
                    selected_ex.append(rec_e)
                    break

        # 第二轮：轮询各义项补齐到 max_examples (10)，仍按人工译文优先
        round_k = 1
        while len(selected_ex) < max_examples and round_k < 6:
            added_any = False
            for sidx in order_sidxs:
                if len(selected_ex) >= max_examples:
                    break
                _, pool = per_sense_pool[sidx]
                for ex in pool:
                    if ex["en"] not in used_en:
                        used_en.add(ex["en"])
                        rec_e = {"en": ex["en"], "zh": ex["zh"], "si": sidx}
                        if ex["ai"]:
                            rec_e["ai"] = 1
                        selected_ex.append(rec_e)
                        added_any = True
                        break
            if not added_any:
                break
            round_k += 1

        # 清理输出 senses（去掉内部 _exs，空字段不写以省空间）
        clean_senses = []
        for s in kept_senses:
            cs = {"pos": s["pos"], "en": s["en"], "zh": s["zh"]}
            if s["g"]:
                cs["g"] = s["g"]
            if s["cf"]:
                cs["cf"] = s["cf"]
            if s["lb"]:
                cs["lb"] = s["lb"]
            if s["cefr"]:
                cs["cefr"] = s["cefr"]
            if s["ai"]:
                cs["ai"] = 1
            if s.get("b"):
                cs["b"] = 1
            clean_senses.append(cs)

        # 生成精简中文汇总（用于列表预览与主索引，连续同词性不重复标 n. / adj.）
        zh_parts = []
        seen_z = set()
        last_pos = None
        for s in clean_senses:
            z = s["zh"]
            if not z or z in seen_z:
                continue
            seen_z.add(z)
            p_tag = s["pos"]
            if p_tag and p_tag != last_pos:
                zh_parts.append(f"{p_tag} {z}")
                last_pos = p_tag
            else:
                zh_parts.append(z)
            if len(zh_parts) >= 3:
                break
        summary_zh = "；".join(zh_parts)
        summary_en = clean_senses[0]["en"] if clean_senses else ""

        return {
            "key": matched_key,
            "via": matched_via,
            "syl": syl,
            "uk": uk_ipa,
            "us": us_ipa,
            "ox": ox_list,
            "cefr": best_cefr,
            "pos": " / ".join(pos_list[:3]),
            "summary_zh": summary_zh[:180],
            "summary_en": summary_en[:220],
            "s": clean_senses,
            "ex": selected_ex,
            "infl": infl_texts,
            "infl_tokens": sorted(infl_tokens),
            "vf": verb_forms,
            "vfr": verb_forms_rich,
            "wf": word_family,
            "idm": idioms,
            "col": collocations,
        }


if __name__ == "__main__":
    import json
    od = OALDDict()
    for probe in ["resonate", "stimulus", "tackle", "happy", "go", "tadpole"]:
        d = od.parse_word(probe)
        if not d:
            print(probe, "-> MISS")
            continue
        brief_n = sum(1 for x in d["s"] if x.get("b"))
        ai_ex = sum(1 for x in d["ex"] if x.get("ai"))
        print(
            f"{probe:10s} | syl={d['syl']:12s} | uk={d['uk']:14s} | us={d['us']:14s} | "
            f"{d['ox']:6s} {d['cefr']:2s} | senses={brief_n}/{len(d['s'])} | ex={len(d['ex'])}(ai={ai_ex}) | "
            f"infl={d['infl']} | wf={len(d['wf'])} | idm+pv={len(d['idm'])} | col={len(d['col'])}"
        )
    od.close()
