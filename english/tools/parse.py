#!/usr/bin/env python3
"""
把 english/extract/raw/*.json（带字体和坐标）解析成四份干净的结构化中间稿：
  english/extract/parsed/body.json         每页正文（去音标/角标/行号/页脚，修断词，标明书/单元/是否课文）
  english/extract/parsed/vocab.json        书后词表（单词 + Phrases 短语，音标已转为标准 IPA）
  english/extract/parsed/glosses.json      课文页底生词旁注（a upload /.../ v. 上传）
  english/extract/parsed/proper_nouns.json 书后专有名词表

所有数字都从 raw JSON 实时算，可随时重跑。
"""
import json, os, re, glob

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW_DIR = os.path.join(ROOT, "extract", "raw")
OUT_DIR = os.path.join(ROOT, "extract", "parsed")

BOOK_ORDER = ["C1", "C2", "C3", "NC1", "NC2", "NC3", "NC4"]

# TimesKKPhoneticNewRoman / Times-PhoneticIPA 私有编码 → 标准 IPA
# 依据必修第一册 p.77 Phonetic symbols 对照表 + 全书实测生僻码位（3/4/J/T/'）
IPA_MAP = {
    "9": "ˈ", "'": "ˈ", "3": "ˈ",
    "0": "ˌ", "4": "ˌ",
    "G": "ɡ", "S": "ʃ", "Z": "ʒ", "P": "θ", "Q": "ð", "N": "ŋ",
    "J": "dʒ", "T": "tʃ",
    "I": "ɪ", "C": "æ", "A": "ɑ", "B": "ɒ", "O": "ɔ",
    "W": "ʊ", "V": "ʌ", "F": "ɜ", "R": "ə",
    ":": "ː",
    "\x03": "", "\u2002": " ", "\u200a": "",
}


def decode_ipa(raw):
    out = "".join(IPA_MAP.get(ch, ch) for ch in raw)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def is_phonetic_font(font):
    return "Phonetic" in font or "IPA" in font


def is_chinese_char(ch):
    return "\u4e00" <= ch <= "\u9fff" or ch in "（），。；：？！《》“”‘’—…"


def line_text(line):
    return "".join(s["t"] for s in line["spans"])


def find_sections(pages):
    """定位每本书的单元边界和附录页范围。"""
    unit_starts = []
    vocab_start = None
    proper_start = None
    glossary_start = None
    grammar_start = None

    for p in pages:
        pdf = p["pdf"]
        txts = [line_text(l).strip() for l in p["lines"]]
        full = "\n".join(txts)

        if pdf > 6 and "Objectives" in txts:
            nums = [t for t in txts if t in ("1", "2", "3", "4")]
            u = int(nums[0]) if nums else len(unit_starts) + 1
            unit_starts.append((pdf, u))

        if pdf > 60:
            if vocab_start is None and "Words and phrases by unit" in full:
                vocab_start = pdf
            if vocab_start is not None and proper_start is None and pdf > vocab_start + 2:
                # 专有名词表紧接在 Vocabulary 之后，以 "Unit 1" 开头且没有 /音标/
                has_ipa_slash = any(is_phonetic_font(s["f"]) and "/" in s["t"] for l in p["lines"] for s in l["spans"])
                if not has_ipa_slash and any(t == "Unit 1" for t in txts[:5]):
                    proper_start = pdf
            if proper_start is not None and glossary_start is None and pdf > proper_start:
                if any("Grammar reference" in t for t in txts[:4]):
                    grammar_start = pdf
                else:
                    glossary_start = pdf
            if grammar_start is None and any("Grammar reference" in t for t in txts[:4]):
                grammar_start = pdf

    return {
        "unit_starts": sorted(unit_starts),
        "vocab_start": vocab_start,
        "proper_start": proper_start,
        "glossary_start": glossary_start,
        "grammar_start": grammar_start,
    }


def page_unit(pdf, unit_starts):
    u = 0
    for start_pdf, num in unit_starts:
        if pdf >= start_pdf:
            u = num
    return u


def parse_gloss_line(line, book, unit, pdf):
    """解析课文页底的生词旁注，如：a upload /0Vp9lRWd/ v. 上传   b ..."""
    # 把每个 span 的音标先解码，再拼回字符串
    parts = []
    for s in line["spans"]:
        raw_t = re.sub(r"[\x00-\x08\x0b-\x1f]", "", s["t"])
        t = decode_ipa(raw_t) if is_phonetic_font(s["f"]) else raw_t
        # 用特殊标记标出 RopeSequenceNumberST-R（a/b/c 序号）
        if "RopeSequence" in s["f"] and re.fullmatch(r"\s*[a-z]\s*", t):
            parts.append("\x01" + t.strip() + " ")
        else:
            parts.append(t)
    raw = "".join(parts)
    # 按 \x01 分拆多条旁注
    chunks = [c.strip() for c in raw.split("\x01") if c.strip()]
    entries = []
    for ch in chunks:
        # 去掉开头单个小写字母编号
        m = re.match(r"^[a-z]\s+(.*)$", ch)
        if not m:
            continue
        body = m.group(1).strip()
        # 提取：词 + 可选 /音标/ + 可选词性 + 中文释义
        m2 = re.match(
            r"^([A-Za-z][A-Za-z0-9\s\-'’\.\(\)/]*?)\s*(/[^/]+/)?\s*"
            r"((?:(?:n|v|adj|adv|prep|conj|pron|interj|abbr|pl|phr|vt|vi)\.(?:\s*/\s*(?:n|v|adj|adv|prep|conj|pron|interj|pl)\.)*(?:\s*\([^)]*\))?)\s*)?"
            r"([\u4e00-\u9fff（(《].*)$",
            body,
        )
        if m2:
            head = re.sub(r"\s+", " ", m2.group(1)).strip()
            ipa = (m2.group(2) or "").strip()
            pos = (m2.group(3) or "").strip()
            zh = re.sub(r"\s+", " ", m2.group(4)).strip()
            if head and zh:
                entries.append({
                    "word": head, "phonetic": ipa, "pos": pos, "zh": zh,
                    "book": book, "unit": unit, "page": pdf,
                })
    return entries


def extract_body_page(page, book, unit):
    """提取正文页：分离旁注、去掉页脚/行号/音标/角标，修复行末断词。"""
    glosses = []
    kept_lines = []
    full_raw = " ".join(line_text(l) for l in page["lines"])
    # 判断是否主课文页（A Reading and interaction 或 E Cultural focus 的阅读页）
    is_reading = ("Reading and interaction" in full_raw or "Cultural focus" in full_raw)

    # 先按 block 分组，保留阅读顺序；剔除页脚（y >= 795）和行号（size <= 7 纯数字）
    for l in page["lines"]:
        if l["y"] >= 798:
            continue
        # 检查是否页底旁注行（含 RopeSequenceNumberST-R 且字号 >= 9，或含音标字体且有中文）
        has_gloss_marker = any("RopeSequence" in s["f"] and s["s"] >= 8.5 for s in l["spans"])
        has_ipa = any(is_phonetic_font(s["f"]) for s in l["spans"])
        txt = line_text(l).strip()

        if has_gloss_marker or (has_ipa and l["y"] > 620 and re.search(r"[\u4e00-\u9fff]", txt)):
            g = parse_gloss_line(l, book, unit, page["pdf"])
            if g:
                glosses.extend(g)
            continue

        # 去掉行号（5, 10, 15... 字号 <= 7.5 的纯数字）
        if re.fullmatch(r"\d+", txt) and all(s["s"] <= 7.5 for s in l["spans"]):
            continue

        # 逐 span 过滤：去掉音标字体、去掉角标（RopeSequenceNumberST-R 或字号 <= 7 的单字母）
        segs = []
        for s in l["spans"]:
            if is_phonetic_font(s["f"]):
                continue
            if "RopeSequence" in s["f"]:
                continue
            if s["s"] <= 7.0 and re.fullmatch(r"\s*[a-z]\s*", s["t"]):
                continue
            # 去掉 PDF 控制字符
            t = re.sub(r"[\x00-\x08\x0b-\x1f\u00ad]", "", s["t"])
            segs.append(t)

        clean = "".join(segs)
        if clean.strip():
            kept_lines.append((l["b"], l["x"], l["y"], clean))

    # 合并同 block 内的行，并修复行末连字符断词
    blocks = []
    cur_b = None
    cur_lines = []
    for b, x, y, t in kept_lines:
        if b != cur_b:
            if cur_lines:
                blocks.append(cur_lines)
            cur_b = b
            cur_lines = [t]
        else:
            cur_lines.append(t)
    if cur_lines:
        blocks.append(cur_lines)

    paras = []
    for bl in blocks:
        merged = ""
        for t in bl:
            t_strip = t.strip()
            if not t_strip:
                continue
            if merged.endswith("-") and not merged.endswith("--") and re.match(r"^[a-z]", t_strip):
                # 只有像 one-and-a-half- 这种复合词保留连字符，普通行末断词拼起来
                # 先保留连字符还是拼掉？用简单判断：如果连字符前是常见复合词前缀（self-, well-, non-, co-, re-, ex-, mid-, sub-, anti-, half-, year-, two-, three-, ...）或前面已有连字符，保留；否则拼合
                prev_word = re.search(r"([A-Za-z-]+)-$", merged)
                pw = prev_word.group(1).lower() if prev_word else ""
                keep_hyphen = ("-" in pw) or pw in {
                    "self", "well", "non", "half", "old", "long", "short", "high", "low",
                    "full", "part", "anti", "pre", "post", "mid", "multi", "mini", "first",
                    "second", "third", "twenty", "thirty", "forty", "fifty", "sixty",
                    "seventy", "eighty", "ninety", "two", "three", "four", "five", "six",
                    "seven", "eight", "nine", "ten", "one", "up", "in", "out", "on", "off",
                    "co", "ex", "e", "t", "x", "u",
                    "awe", "drive", "eco", "funny", "hide", "round",
                }
                if keep_hyphen:
                    merged = merged + t_strip
                else:
                    merged = merged[:-1] + t_strip
            else:
                merged = (merged + " " + t_strip) if merged else t_strip
        if merged:
            paras.append(merged)

    return {
        "book": book, "unit": unit, "page": page["pdf"],
        "is_reading": is_reading, "paras": paras,
    }, glosses


def parse_vocab(pages, book, start_pdf, end_pdf):
    """解析书后 Vocabulary 附录（按单元的单词和 Phrases）。"""
    words = []
    phrases = []
    cur_unit = 0
    in_phrases = False
    cur_entry = None
    cur_type = None  # 'word' or 'phrase'

    def flush():
        nonlocal cur_entry, cur_type
        if not cur_entry:
            return
        if cur_type == "word":
            words.append(cur_entry)
        elif cur_type == "phrase":
            phrases.append(cur_entry)
        cur_entry = None
        cur_type = None

    for p in pages:
        if p["pdf"] < start_pdf or p["pdf"] >= end_pdf:
            continue
        sorted_lines = sorted([l for l in p["lines"] if l["y"] < 798], key=lambda l: (round(l["y"], 1), l["x"]))
        # 本页条目的左边界（用于悬挂缩进判断：新条目靠左，续行缩进约 14pt）
        content_xs = [l["x"] for l in sorted_lines if len(line_text(l).strip()) > 6 and not line_text(l).strip().startswith(("Vocabulary", "词汇等级说明", "1.", "2.", "Words and phrases"))]
        left_x = min(content_xs) if content_xs else 68.0

        for l in sorted_lines:
            raw_txt = re.sub(r"[\x00-\x08\x0b-\x1f]", "", line_text(l)).strip()
            if not raw_txt or raw_txt in ("Vocabulary", "Words and phrases by unit", "Appendices"):
                continue
            if raw_txt.startswith("词汇等级说明") or (raw_txt.startswith(("1.", "2.")) and "词汇为" in raw_txt):
                continue
            if re.fullmatch(r"\d+", raw_txt):
                continue

            m_u = re.fullmatch(r"Unit\s+(\d+)", raw_txt)
            if m_u:
                flush()
                cur_unit = int(m_u.group(1))
                in_phrases = False
                continue
            if raw_txt == "Phrases":
                flush()
                in_phrases = True
                continue

            spans = l["spans"]
            has_ipa = any(is_phonetic_font(s["f"]) and "/" in s["t"] for s in spans)
            is_hanging_start = (l["x"] <= left_x + 5.0)

            if not in_phrases and has_ipa:
                pre_parts, ipa_parts, post_parts = [], [], []
                state = 0
                for s in spans:
                    st = re.sub(r"[\x00-\x08\x0b-\x1f]", "", s["t"])
                    if is_phonetic_font(s["f"]):
                        if state == 0:
                            state = 1
                        if state == 1:
                            ipa_parts.append(decode_ipa(st))
                        else:
                            post_parts.append(decode_ipa(st))
                    else:
                        if state == 1:
                            if "/" not in "".join(ipa_parts)[1:] and st.strip() in (":", ";", ",", "(r)", "r"):
                                ipa_parts.append(st)
                                continue
                            state = 2
                        if state == 0:
                            pre_parts.append(st)
                        else:
                            post_parts.append(st)

                head = "".join(pre_parts).strip()
                ipa = re.sub(r"\s+", " ", "".join(ipa_parts)).strip()
                rest = re.sub(r"\s+", " ", "".join(post_parts)).strip()

                if head:
                    flush()
                    starred = head.startswith("*")
                    word = head.lstrip("*").strip()
                    if book.startswith("C"):
                        level = "选必" if starred else "必修"
                    else:
                        level = "高频" if starred else "选必"
                    pos, en_def, zh_def = split_def(rest)
                    cur_entry = {
                        "word": word, "starred": starred, "level": level,
                        "phonetic": ipa, "pos": pos, "en": en_def, "zh": zh_def,
                        "book": book, "unit": cur_unit, "raw_rest": rest,
                    }
                    cur_type = "word"
                    continue

            if in_phrases and is_hanging_start:
                # 靠悬挂缩进识别新短语行；拆分「短语 + 释义」
                m_ph = re.match(r"^(\*?[A-Za-z][A-Za-z0-9\s\-'’\.\(\)/…]+?)(?:\u2003|\u2002|\s{2,})(.+)$", raw_txt)
                if not m_ph:
                    # 某些行只有一个空格，尝试按 ' to ' / ' a ' / ' an ' / ' the ' / ' used ' / ' (informal) ' / 中文前拆分
                    m_ph = re.match(r"^(\*?[A-Za-z][A-Za-z0-9\s\-'’\.\(\)/…]{1,40}?)\s+((?:to |a |an |the |used |having |being |in |\(informal\)|\(formal\)|[\u4e00-\u9fff]).+)$", raw_txt)
                if m_ph:
                    flush()
                    p_head = m_ph.group(1).strip()
                    p_rest = m_ph.group(2).strip()
                    starred = p_head.startswith("*")
                    phrase = p_head.lstrip("*").strip()
                    _, en_def, zh_def = split_def(p_rest)
                    cur_entry = {
                        "phrase": phrase, "starred": starred,
                        "en": en_def, "zh": zh_def,
                        "book": book, "unit": cur_unit, "raw_rest": p_rest,
                    }
                    cur_type = "phrase"
                    continue

            if cur_entry is not None:
                cur_entry["raw_rest"] = (cur_entry["raw_rest"] + " " + raw_txt).strip()
                pos, en_def, zh_def = split_def(cur_entry["raw_rest"])
                if cur_type == "word":
                    cur_entry["pos"] = pos
                cur_entry["en"] = en_def
                cur_entry["zh"] = zh_def

    flush()
    for e in words + phrases:
        e.pop("raw_rest", None)
    return words, phrases


def split_def(rest):
    """把词表词条的释义部分拆成 (pos, en, zh)。支持多词性/多义项。"""
    rest = re.sub(r"\s+", " ", rest).strip()
    pos_list = []
    # 提取开头词性（如 adj. / n. / v. (swept, swept)）
    m_pos = re.match(
        r"^((?:(?:n|v|adj|adv|prep|conj|pron|interj|abbr|det|num|art|modal v|aux v|pl|vt|vi)\.(?:\s*/\s*(?:n|v|adj|adv|prep|conj|pron|interj|abbr|det|num|pl)\.)*))\s*",
        rest,
    )
    if m_pos:
        pos_list.append(m_pos.group(1).strip())
        rest_body = rest[m_pos.end():].strip()
    else:
        rest_body = rest

    # 按「连续英文片段（>=2 个英文词）」切开，再分别提取中文片段，避免跨义项把英文释义吞进中文
    segs = re.split(r"(?:\([A-Za-z][^)]*\)|[A-Za-z][A-Za-z\-'’]*(?:\s+[A-Za-z][A-Za-z\-'’/]*){1,})", rest_body)
    cleaned_zh = []
    for seg in segs:
        if not re.search(r"[\u4e00-\u9fff]", seg):
            continue
        # 去掉首尾散落的孤立英文词性/标点
        z = re.sub(r"^[\s;,\.\-\(\)/A-Za-z]+(?=[\u4e00-\u9fff（《「])", "", seg)
        # 保留紧挨汉字的括号，如 "(与动词连用...)"
        z = re.sub(r"[\s;,\.]+$", "", z).strip()
        z = re.sub(r"(?<=[\u4e00-\u9fff，。；：、（）《》])\s+(?=[\u4e00-\u9fff，。；：、（）《》])", "", z)
        if z and re.search(r"[\u4e00-\u9fff]", z):
            cleaned_zh.append(z)

    # 英文释义：去掉中文片段后留下的
    en_only = re.sub(r"[\u4e00-\u9fff][^\nA-Za-z]*", " ", rest_body)
    en_only = re.sub(r"[（《「][^）》」]*[）》」]", " ", en_only)
    en_only = re.sub(r"\s+", " ", en_only).strip(" ;,.(")

    # 额外词性（多词性词条中段出现的 v. / n. / adj.）
    for extra in re.findall(r"(?:^|\s)(n\.|v\.|adj\.|adv\.|prep\.|conj\.)\s", rest_body):
        if extra not in pos_list:
            pos_list.append(extra)

    zh = "；".join(dict.fromkeys(cleaned_zh))
    zh = re.sub(r"[；;]+", "；", zh).strip("；; ")
    pos = " / ".join(pos_list)
    return pos, en_only, zh


def parse_proper_nouns(pages, book, start_pdf, end_pdf):
    """解析书后专有名词表。"""
    items = []
    cur_unit = 0
    for p in pages:
        if p["pdf"] < start_pdf or p["pdf"] >= end_pdf:
            continue
        for l in p["lines"]:
            if l["y"] >= 798:
                continue
            txt = line_text(l).strip()
            if not txt or txt == "Appendices" or re.fullmatch(r"\d+", txt):
                continue
            m_u = re.fullmatch(r"Unit\s+(\d+)", txt)
            if m_u:
                cur_unit = int(m_u.group(1))
                continue
            # 格式：英文专名 + 中文释义（中间可能有 \u2002 或空格）
            m = re.match(r"^([A-Za-z0-9\s\-'’\.\:,&/\(\)èéêëàáâäòóôöùúûüñç]+?)\s*([《（(]?[\u4e00-\u9fff].*)$", txt)
            if m:
                name = re.sub(r"\s+", " ", m.group(1)).strip()
                zh = re.sub(r"\s+", " ", m.group(2)).strip()
                if name and zh:
                    items.append({"name": name, "zh": zh, "book": book, "unit": cur_unit})
            elif items:
                # 折行续接（如 "(United Nations Children's / Fund)"）
                items[-1]["zh"] = (items[-1]["zh"] + " " + txt).strip()
    return items


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    all_body = []
    all_words = []
    all_phrases = []
    all_glosses = []
    all_proper = []

    for bk in BOOK_ORDER:
        d = json.load(open(os.path.join(RAW_DIR, bk + ".json"), encoding="utf-8"))
        pages = d["pages"]
        sec = find_sections(pages)
        v_start = sec["vocab_start"]
        p_start = sec["proper_start"]
        g_start = sec["glossary_start"] or sec["grammar_start"] or len(pages)

        # 正文页：从 Unit 1 开始到 Vocabulary 之前（排除 Phonetic symbols 页）
        body_start = sec["unit_starts"][0][0]
        body_end = v_start
        # 检查 vocab 前一页是否是 Phonetic symbols
        if body_end > 1:
            prev_txt = "\n".join(line_text(l) for l in pages[body_end - 2]["lines"])
            if "Phonetic symbols" in prev_txt:
                body_end -= 1

        bk_glosses = 0
        for p in pages:
            if body_start <= p["pdf"] < body_end:
                u = page_unit(p["pdf"], sec["unit_starts"])
                bp, gl = extract_body_page(p, bk, u)
                all_body.append(bp)
                all_glosses.extend(gl)
                bk_glosses += len(gl)

        w, ph = parse_vocab(pages, bk, v_start, p_start)
        pr = parse_proper_nouns(pages, bk, p_start, g_start)
        all_words.extend(w)
        all_phrases.extend(ph)
        all_proper.extend(pr)

        print(f"{bk:4s} 正文 p.{body_start}-{body_end-1:2d} | 词表 {len(w):3d} 词 + {len(ph):2d} 短语 | 旁注 {bk_glosses:3d} | 专名 {len(pr):2d}")

    json.dump(all_body, open(os.path.join(OUT_DIR, "body.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"words": all_words, "phrases": all_phrases}, open(os.path.join(OUT_DIR, "vocab.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(all_glosses, open(os.path.join(OUT_DIR, "glosses.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(all_proper, open(os.path.join(OUT_DIR, "proper_nouns.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"\n合计：正文 {len(all_body)} 页 | 词表 {len(all_words)} 词 + {len(all_phrases)} 短语 | 旁注 {len(all_glosses)} 条 | 专名 {len(all_proper)} 条")


if __name__ == "__main__":
    main()
