#!/usr/bin/env python3
"""
把 english/extract/raw/*.json（带字体和坐标）解析成四份干净的结构化中间稿：
  english/extract/parsed/body.json         按书/单元/页整理的正文自然段（已缝合角标断行、跨列、跨页断段，区分主课文自然段 vs 练习/表格）
  english/extract/parsed/vocab.json        书后词表（单词 + Phrases 短语，标准 IPA，括号配对完整）
  english/extract/parsed/glosses.json      课文页底生词旁注（a upload /.../ v. 上传）
  english/extract/parsed/proper_nouns.json 书后专有名词表

同时导出七册主课文通读稿 english/extract/passages/<书>.md，便于人工逐篇通读校对。
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW_DIR = os.path.join(ROOT, "extract", "raw")
OUT_DIR = os.path.join(ROOT, "extract", "parsed")
PASSAGE_DIR = os.path.join(ROOT, "extract", "passages")

BOOK_ORDER = ["C1", "C2", "C3", "NC1", "NC2", "NC3", "NC4"]

# TimesKKPhoneticNewRoman / Times-PhoneticIPA 私有编码 → 标准 IPA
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

# 曲线装饰艺术字字体（字母被拆成单字/双字碎片，不应进入正文和词表）
DECORATIVE_FONTS = {
    "CascadeScriptLTStd", "Ravie", "OUPSwiftBoldCnOS", "MyanmarMN-Bold",
    "VinerHandITC", "Silom",
}

# 常见的行末连字符复合词前缀（跨行时保留连字符，其余普通断词直接拼合）
KEEP_HYPHEN_PREFIXES = {
    "self", "well", "non", "half", "old", "long", "short", "high", "low",
    "full", "part", "anti", "pre", "post", "mid", "multi", "mini", "first",
    "second", "third", "twenty", "thirty", "forty", "fifty", "sixty",
    "seventy", "eighty", "ninety", "two", "three", "four", "five", "six",
    "seven", "eight", "nine", "ten", "one", "up", "in", "out", "on", "off",
    "co", "ex", "em", "en", "e", "t", "x", "u",
    "awe", "drive", "eco", "funny", "hide", "round", "open", "real", "best",
    "fast", "hard", "good", "bad", "big", "small", "hand", "home", "life",
    "world", "time", "day", "year", "man", "air", "water", "sun", "star",
    "ice", "fire", "rock", "pop", "hip", "stop", "make", "built", "based",
    "free", "wide", "deep", "far", "near", "over", "under", "cross", "inter",
    "super", "sub", "semi", "ultra", "cyber", "bio", "geo", "auto", "micro",
    "macro", "all", "ever", "never", "still", "fast", "slow", "easy", "soft",
    "warm", "cold", "cool", "hot", "red", "blue", "green", "black", "white",
    "gold", "silver", "double", "single", "triple", "right", "left", "top",
    "bottom", "front", "back", "side", "end", "mind", "heart", "eye", "ear",
    "face", "foot", "head", "mouth", "nose", "skin", "blood", "bone", "brain",
    "child", "adult", "woman", "boy", "girl", "family", "school", "class",
    "state", "city", "country", "china", "english", "chinese", "american",
    "british", "french", "german", "japanese", "african", "asian", "european",
    "labour", "labor", "energy", "money", "cost", "tax", "duty", "risk",
    "user", "human", "animal", "plant", "food", "meat", "sugar", "fat",
    "salt", "oil", "gas", "coal", "solar", "wind", "smoke", "noise", "light",
    "dark", "heavy", "thick", "thin", "narrow", "broad", "flat", "sharp",
    "sweet", "sour", "bitter", "fresh", "dry", "wet", "clean", "dirty",
    "safe", "loud", "quiet", "quick", "sudden", "simple", "plain", "pure",
    "true", "false", "wrong", "poor", "rich", "young", "middle", "late",
    "early", "modern", "ancient", "old", "new", "brand", "ready", "born",
    "made", "grown", "known", "spoken", "written", "drawn", "painted",
    "shaped", "sized", "aged", "coloured", "colored", "haired", "eyed",
    "handed", "footed", "legged", "winged", "tailed", "headed", "minded",
    "hearted", "natured", "tempered", "mannered", "dressed", "looking",
    "sounding", "feeling", "smelling", "tasting", "selling", "winning",
    "making", "taking", "giving", "saving", "loving", "hating", "eating",
    "drinking", "speaking", "working", "living", "moving", "running",
    "growing", "rising", "falling", "changing", "lasting", "breaking",
    "burning", "freezing", "boiling", "melting", "shining", "glowing",
    "thought", "heart", "breath", "ground", "record", "award", "eye",
    "mouth", "jaw", "hair", "spine", "soul", "spirit", "culture", "data",
    "fact", "goal", "job", "law", "love", "mass", "media", "peace", "power",
    "price", "profit", "quality", "space", "speed", "tech", "trade", "value",
    "war", "way", "word", "work", "craft", "art", "film", "music", "book",
    "news", "paper", "web", "net", "on", "off", "out", "in", "up", "down",
    "step", "face", "day", "night", "week", "month", "season", "century",
    "check", "cut", "drop", "follow", "get", "give", "go", "hang", "hold",
    "keep", "kick", "knock", "lay", "let", "line", "lock", "look", "pass",
    "pay", "pick", "pull", "push", "put", "run", "set", "show", "shut",
    "sign", "sit", "stand", "start", "stay", "take", "throw", "tie", "turn",
    "wake", "walk", "warm", "wash", "watch", "wear", "wind", "wipe", "work",
    "wrap", "write", "adverb", "verb", "noun", "to", "so", "as", "by", "at",
}


def decode_ipa(raw):
    out = "".join(IPA_MAP.get(ch, ch) for ch in raw)
    return re.sub(r"\s+", " ", out).strip()


def is_phonetic_font(font):
    return "Phonetic" in font or "IPA" in font


def line_text(line):
    return "".join(s["t"] for s in line["spans"])


def find_sections(pages):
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
    parts = []
    for s in line["spans"]:
        raw_t = re.sub(r"[\x00-\x08\x0b-\x1f]", "", s["t"])
        t = decode_ipa(raw_t) if is_phonetic_font(s["f"]) else raw_t
        if "RopeSequence" in s["f"] and re.fullmatch(r"\s*[a-z]\s*", t):
            parts.append("\x01" + t.strip() + " ")
        else:
            parts.append(t)
    raw = "".join(parts)
    chunks = [c.strip() for c in raw.split("\x01") if c.strip()]
    entries = []
    for ch in chunks:
        m = re.match(r"^[a-z]\s+(.*)$", ch)
        if not m:
            continue
        body = m.group(1).strip()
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


def join_lines_into_para(texts):
    """把同一自然段内的多行拼成一段，妥善处理行末连字符断词。"""
    merged = ""
    for t in texts:
        t_strip = re.sub(r"\s+", " ", t).strip()
        if not t_strip:
            continue
        if merged.endswith("-") and not merged.endswith("--") and re.match(r"^[a-z]", t_strip):
            m_prev = re.search(r"([A-Za-z-]+)-$", merged)
            pw = m_prev.group(1).lower() if m_prev else ""
            if ("-" in pw) or (pw in KEEP_HYPHEN_PREFIXES):
                merged = merged + t_strip
            else:
                merged = merged[:-1] + t_strip
        else:
            merged = (merged + " " + t_strip) if merged else t_strip
    # 清理多余空格与孤立破折号空格
    merged = re.sub(r"\s+", " ", merged).strip()
    return merged


def is_reading_line(seg):
    """判断一条清洗后的行片段是否属于主课文正文（非练习指令/非标题/非表格）。"""
    f = seg["font"]
    sz = seg["size"]
    # 本套教材主课文正文绝大多数是 MyriadPro-Regular 12pt（少量诗歌/信件/剧本用 Candara-Italic / TimesNewRoman / TektonPro / Calibri 12pt）
    if 10.5 <= sz <= 13.5:
        if f in ("MyriadPro-Regular", "MyriadPro-It", "Candara-Italic", "TimesNewRomanPSMT", "Times-Roman", "MinionPro-Regular", "Calibri", "MVBoli"):
            return True
    return False


def extract_body_page(page, book, unit, prev_was_reading=False):
    """
    坐标感知的正文页解析：
      1. 剥离页脚、页眉板块名、行号、页底旁注行（限定 y>600 且含中文）、装饰艺术字碎片；
      2. 剔除同行重叠裁切层，缝合角标劈开的同行片段（gap < 14pt，绝不桥接双栏中缝）；
      3. 分离浮在课文旁的插图注/信息框（不同字体且不与主正文左对齐），不打断正文行流；
      4. 精准分栏 + 按行距/字母段标切自然段 + 页内跨栏缝合。
    """
    glosses = []
    raw_frags = []
    full_raw = " ".join(line_text(l) for l in page["lines"])
    has_line_nums = sum(
        1 for l in page["lines"]
        if re.fullmatch(r"\d+", line_text(l).strip())
        and int(line_text(l).strip()) % 5 == 0
        and 5 <= int(line_text(l).strip()) <= 120
        and all(s["s"] <= 7.5 for s in l["spans"])
    ) >= 2
    has_reading_hdr = ("Reading and interaction" in full_raw or "Cultural focus" in full_raw)
    has_non_reading_hdr = any(k in full_raw for k in (
        "Grammar activity", "Listening and speaking", "Self-assessment",
        "D  Writing", "D Writing", "Focus on language", "Comprehension work", "Deep reading",
        "Questions for discussion", "Start thinking", "Over to you", "Video", "Mini-project",
        "My explanations", "Reading strategy", "Text analysis",
    ))
    is_exercise_only = has_non_reading_hdr and not has_line_nums
    # 续页（如 C2 p.40 诗歌页）若紧跟阅读页且无练习页眉、且含足够多正文常规字，归为阅读页
    has_regular_body = sum(
        1 for l in page["lines"]
        if any(s["f"] == "MyriadPro-Regular" and 11 <= s["s"] <= 13 for s in l["spans"])
    ) >= 8
    is_reading_page = (
        has_line_nums
        or (has_reading_hdr and not any(k in full_raw for k in ("Comprehension work", "Deep reading", "Focus on language", "Mini-project")))
        or (prev_was_reading and not has_non_reading_hdr and has_regular_body)
    )

    for l in page["lines"]:
        if l["y"] >= 796 or l["y"] <= 18:
            continue

        txt_full = line_text(l).strip()
        has_zh = bool(re.search(r"[\u4e00-\u9fff]", txt_full))
        has_gloss_marker = (l["y"] > 580 and has_zh and any("RopeSequence" in s["f"] and s["s"] >= 8.5 for s in l["spans"]))
        has_ipa = any(is_phonetic_font(s["f"]) for s in l["spans"])

        # 跳过纯页眉板块名
        if l["y"] < 55 and any(k in txt_full for k in (
            "Reading and interaction", "Grammar activity", "Listening and speaking",
            "Cultural focus", "Self-assessment", "D  Writing", "D Writing",
        )):
            continue

        # 页底旁注行（严格要求在页底 y>580 且含中文，避免误杀正文行内 9pt 空格 span！）
        if has_gloss_marker or (has_ipa and l["y"] > 580 and has_zh):
            g = parse_gloss_line(l, book, unit, page["pdf"])
            if g:
                glosses.extend(g)
            continue

        # 行号（5, 10, 15... 字号 <= 7.5 的纯数字）
        if re.fullmatch(r"\d+", txt_full) and all(s["s"] <= 7.5 for s in l["spans"]):
            continue

        # 装饰艺术字碎片
        max_sz = max(s["s"] for s in l["spans"])
        first_f = l["spans"][0]["f"]
        if first_f in DECORATIVE_FONTS:
            continue
        if max_sz >= 19.0 and len(txt_full) <= 4 and re.search(r"[A-Za-z]", txt_full):
            continue

        # 检测行首是否有粗体段落标号（如 "2  The BDS..." 或 "B The early..."）
        starts_bold_marker = False
        if l["spans"] and ("Bold" in l["spans"][0]["f"] or "Semibold" in l["spans"][0]["f"]):
            ft0 = l["spans"][0]["t"].strip()
            if re.match(r"^(?:[A-H]|\d+)(?:\s|$)", ft0):
                starts_bold_marker = True

        segs = []
        dom_font = ""
        dom_size = 0.0
        dom_len = -1
        for s in l["spans"]:
            if is_phonetic_font(s["f"]):
                continue
            if "RopeSequence" in s["f"]:
                continue
            if s["s"] <= 7.0 and re.fullmatch(r"\s*[a-z]\s*", s["t"]):
                continue
            t = re.sub(r"[\x00-\x08\x0b-\x1f\u00ad]", "", s["t"])
            if not t:
                continue
            segs.append(t)
            if len(t.strip()) > dom_len:
                dom_len = len(t.strip())
                dom_font = s["f"]
                dom_size = s["s"]

        clean = "".join(segs)
        if not clean.strip():
            continue
        raw_frags.append({
            "x": l["x"], "x1": l["x1"], "y": l["y"],
            "text": clean, "font": dom_font, "size": dom_size,
            "bold_marker": starts_bold_marker,
        })

    # 第 1 步：同行去重 + 角标断行缝合
    merged_lines = []
    y_groups = []
    for fr in sorted(raw_frags, key=lambda r: (r["y"], r["x"])):
        if y_groups and abs(fr["y"] - y_groups[-1][0]["y"]) <= 3.0:
            y_groups[-1].append(fr)
        else:
            y_groups.append([fr])

    for grp in y_groups:
        grp.sort(key=lambda r: (r["x"], -(r["x1"] - r["x"])))
        dedup = []
        for fr in grp:
            ft = fr["text"].strip()
            is_dup = False
            for ex in dedup:
                if fr["x"] >= ex["x"] - 2.0 and fr["x1"] <= ex["x1"] + 2.0:
                    if ft in ex["text"]:
                        is_dup = True
                        break
            if not is_dup:
                dedup.append(fr)
        dedup.sort(key=lambda r: r["x"])

        cur = dict(dedup[0])
        for nxt in dedup[1:]:
            gap = nxt["x"] - cur["x1"]
            if -2.0 <= gap < 14.0:
                left_t = cur["text"]
                right_t = nxt["text"]
                if left_t.endswith(" ") or right_t.startswith((" ", ",", ".", ";", ":", "!", "?", "”", "’", ")", "—", "-")):
                    cur["text"] = left_t + right_t
                else:
                    cur["text"] = left_t + " " + right_t
                cur["x1"] = max(cur["x1"], nxt["x1"])
                if len(right_t.strip()) > len(left_t.strip()):
                    cur["font"] = nxt["font"]
                    cur["size"] = nxt["size"]
            else:
                merged_lines.append(cur)
                cur = dict(nxt)
        merged_lines.append(cur)

    # 第 2 步：在阅读页上把非正文小字体插图注（如 StoneSansStd "Robert Frost (1874-1963)"）剥出主流，免得插在正文两行之间打断自然段
    if is_reading_page and not is_exercise_only:
        rd_stream_raw = [m for m in merged_lines if is_reading_line(m)]
        other_stream_raw = [m for m in merged_lines if m not in rd_stream_raw]
    else:
        rd_stream_raw = merged_lines
        other_stream_raw = []

    def split_columns(lines):
        if not lines:
            return []
        lines = sorted(lines, key=lambda m: (m["y"], m["x"]))
        is_wide = [False] * len(lines)
        for idx, m in enumerate(lines):
            if m["x"] < 290 and m["x1"] > 332:
                is_wide[idx] = True

        changed = True
        while changed:
            changed = False
            for idx, m in enumerate(lines):
                if is_wide[idx] or m["x"] >= 290:
                    continue
                for j, w in enumerate(lines):
                    if not is_wide[j]:
                        continue
                    if abs(m["x"] - w["x"]) <= 12.0 and 0 < abs(m["y"] - w["y"]) <= 25.0 and abs(m["size"] - w["size"]) <= 1.2:
                        has_right_twin = any(
                            (not is_wide[k]) and r["x"] >= 290 and abs(r["y"] - m["y"]) <= 10.0 and r["font"] == m["font"]
                            for k, r in enumerate(lines)
                        )
                        if not has_right_twin:
                            is_wide[idx] = True
                            changed = True
                            break

        left_lines = [m for i, m in enumerate(lines) if (not is_wide[i]) and m["x"] < 290]
        right_lines = [m for i, m in enumerate(lines) if (not is_wide[i]) and m["x"] >= 290]
        wide_lines = [m for i, m in enumerate(lines) if is_wide[i]]

        col_overlap = False
        if len(right_lines) >= 2 and len(left_lines) >= 2:
            ly0, ly1 = min(m["y"] for m in left_lines), max(m["y"] for m in left_lines)
            ry0, ry1 = min(m["y"] for m in right_lines), max(m["y"] for m in right_lines)
            if min(ly1, ry1) - max(ly0, ry0) > 25.0:
                col_overlap = True

        if col_overlap:
            min_col_y = min(min(m["y"] for m in left_lines), min(m["y"] for m in right_lines))
            top_wide = sorted([m for m in wide_lines if m["y"] < min_col_y], key=lambda m: (m["y"], m["x"]))
            bot_wide = sorted([m for m in wide_lines if m["y"] >= min_col_y], key=lambda m: (m["y"], m["x"]))
            return [
                top_wide,
                sorted(left_lines, key=lambda m: (m["y"], m["x"])),
                sorted(right_lines, key=lambda m: (m["y"], m["x"])),
                bot_wide,
            ]
        return [lines]

    streams = [(st, True) for st in split_columns(rd_stream_raw)] + [(st, False) for st in split_columns(other_stream_raw)]

    # 第 3 步：在每个栏流内按行距、字体变化、段落标号切出自然段
    paras = []
    for st, from_rd_stream in streams:
        if not st:
            continue
        cur_group = [st[0]]
        for ln in st[1:]:
            prev = cur_group[-1]
            dy = ln["y"] - prev["y"]
            dx_start = abs(ln["x"] - prev["x"])
            t_cur = ln["text"].strip()
            t_prev = prev["text"].strip()
            same_style = (abs(ln["size"] - prev["size"]) <= 1.2) and (
                (is_reading_line(ln) and is_reading_line(prev)) or (ln["font"] == prev["font"])
            )
            leadin_cont = (
                0 < dy <= 21.5 and dx_start <= 18.0 and abs(ln["size"] - prev["size"]) <= 1.5
                and not re.search(r'[.!?…;]["”’\)]?$', t_prev)
                and bool(re.match(r"^(?:[a-z]|I\s|I’)", t_cur))
            )
            line_step = max(14.0, prev["size"] * 1.55)
            para_gap = line_step + 2.8

            is_item_start = (
                bool(re.match(r"^(?:\(\d+\)\s|\d+[\u2002\u2003\t]|\d+\s{2,}|[A-H][\u2002\u2003\t]|[A-Z]\.\s)", t_cur))
                or (ln.get("bold_marker") and bool(re.match(r"^(?:[A-H]|\d+)\s+[A-Z“\"']", t_cur)))
            )
            if (not leadin_cont) and (dy > para_gap or dy < -5 or not same_style or dx_start > 22.0 or is_item_start):
                paras.append((cur_group, from_rd_stream))
                cur_group = [ln]
            else:
                cur_group.append(ln)
        paras.append((cur_group, from_rd_stream))

    out_paras = []
    for grp, from_rd_stream in paras:
        txt = join_lines_into_para([g["text"] for g in grp])
        if not txt:
            continue
        is_exercise_instr = bool(re.match(
            r"^(?:\d+\s+(?:Read|Listen|Discuss|Work|Match|Complete|Choose|Answer|Look|Study|Write|Tick|Circle|Before|Below|In groups|In pairs|Make a |Think about|Find |Some decisions)|"
            r"Pre-reading|While-reading|Post-reading|Before you read|Read the |Discuss |Answer |Look at |Work in |Use of the |Things found|Reasons for)",
            txt,
        ))
        is_rd_para = (
            from_rd_stream
            and is_reading_page
            and not is_exercise_only
            and not is_exercise_instr
            and len(txt) >= 18
        )
        out_paras.append({
            "text": txt,
            "reading": is_rd_para,
            "font": grp[0]["font"],
            "size": grp[0]["size"],
            "x": round(grp[0]["x"], 1),
            "y": round(grp[0]["y"], 1),
        })

    # 第 4 步：页内跨栏/跨段缝合（注意：,” 逗号+引号不是句末！）
    stitched_paras = []
    for p_obj in out_paras:
        if p_obj["reading"]:
            t2 = p_obj["text"].lstrip()
            starts_cont = bool(re.match(r"^(?:[a-z,;:\)\-]|I\s|I’)", t2))
            target_idx = None
            for k in range(len(stitched_paras) - 1, -1, -1):
                if stitched_paras[k]["reading"]:
                    t1 = stitched_paras[k]["text"].rstrip()
                    if not re.search(r'(?:[.!?…;]["”’\)]?|\))$', t1):
                        if starts_cont or t1.endswith(("-", ",", "—", "and", "or", "the", "of", "to", "in", "a", "an", "for", "with", "that", "as", "though", "which")):
                            target_idx = k
                    break
            if target_idx is not None:
                stitched_paras[target_idx]["text"] = join_lines_into_para([stitched_paras[target_idx]["text"].rstrip(), t2])
                continue
        stitched_paras.append(p_obj)

    return {
        "book": book, "unit": unit, "page": page["pdf"],
        "is_reading": is_reading_page and not is_exercise_only,
        "paras": stitched_paras,
    }, glosses


def stitch_cross_page_paras(book_pages):
    """把跨页断掉的自然段缝合，并在缝合完成后剔除残余短图注。"""
    stitched = 0
    for i in range(len(book_pages) - 1):
        p1, p2 = book_pages[i], book_pages[i + 1]
        if p1["unit"] != p2["unit"] or p2["page"] != p1["page"] + 1:
            continue
        unclosed_1 = [idx for idx, x in enumerate(p1["paras"]) if x["reading"] and not re.search(r'(?:[.!?…;]["”’\)]?|\))$', x["text"].rstrip())]
        rd2 = [idx for idx, x in enumerate(p2["paras"]) if x["reading"]]
        if not unclosed_1 or not rd2:
            continue
        low2 = [idx for idx in rd2 if re.match(r"^[a-z,;:\)\-]", p2["paras"][idx]["text"].lstrip())]
        idx2 = low2[0] if low2 else rd2[0]
        idx1 = unclosed_1[-1]
        last_p = p1["paras"][idx1]
        first_p = p2["paras"][idx2]
        t1 = last_p["text"].rstrip()
        t2 = first_p["text"].lstrip()
        if not re.match(r"^(?:By |Unit |Chapter |\d+\s|[A-H]\s)", t2):
            last_p["text"] = join_lines_into_para([t1, t2])
            last_p["page_span"] = f"{p1['page']}-{p2['page']}"
            p2["paras"].pop(idx2)
            stitched += 1

    for bp in book_pages:
        for p in bp["paras"]:
            if p["reading"] and len(p["text"]) < 45 and not re.search(r'[.!?…;"”’]$', p["text"]):
                p["reading"] = False
    return stitched


def split_def(rest):
    """把词表词条的释义部分拆成 (pos, en, zh)，保证中文括号成对、不吞英文。"""
    rest = re.sub(r"\s+", " ", rest).strip()
    pos_list = []
    m_pos = re.match(
        r"^((?:(?:n|v|adj|adv|prep|conj|pron|interj|abbr|det|num|art|modal v|aux v|pl|vt|vi)\.(?:\s*/\s*(?:n|v|adj|adv|prep|conj|pron|interj|abbr|det|num|pl)\.)*))\s*",
        rest,
    )
    if m_pos:
        pos_list.append(m_pos.group(1).strip())
        rest_body = rest[m_pos.end():].strip()
    else:
        rest_body = rest

    # 按「连续英文片段（>=2 个英文词，或英文括注如 (informal) / (of somebody / something)）」切分
    segs = re.split(r"(?:\([A-Za-z][^)]*\)|[A-Za-z][A-Za-z\-'’]*(?:\s+[A-Za-z][A-Za-z\-'’/]*){1,})", rest_body)
    cleaned_zh = []
    for seg in segs:
        if not re.search(r"[\u4e00-\u9fff]", seg):
            continue
        # 去掉首部散落的英文和标点，但保留紧挨中文的左括号 "(" 或 "（" 或 "《"
        z = re.sub(r"^[\s;,\.\-/A-Za-z]+(?=[\u4e00-\u9fff（(《「])", "", seg)
        # 如果以 "(" 或 "（" 开头，但前面还有别的 "(" 被切掉的情况，保证括号配对
        z = re.sub(r"[\s;,\.]+$", "", z).strip()
        z = re.sub(r"(?<=[\u4e00-\u9fff，。；：、（）()《》])\s+(?=[\u4e00-\u9fff，。；：、（）()《》])", "", z)
        # 把中文语境里的半角括号统一为全角，并修复因前面英文切分丢掉的左括号
        z = re.sub(r"\((?=[^)]*[\u4e00-\u9fff])", "（", z)
        z = re.sub(r"(?<=[\u4e00-\u9fff…])\)", "）", z)
        # 如果出现孤立右括号 "……）"（说明左括号在前面被切丢了），补回左括号
        if z.count("）") > z.count("（") and not z.startswith("（"):
            z = "（" + z
        if z.count(")") > z.count("(") and not z.startswith("("):
            z = "（" + z.replace(")", "）", 1)
        if z.count("（") > z.count("）"):
            z = z + "）"
        if z and re.search(r"[\u4e00-\u9fff]", z):
            cleaned_zh.append(z)

    # 英文释义：去掉中文片段及中文括注
    en_only = re.sub(r"[（(《「][^）)》」]*[\u4e00-\u9fff][^）)》」]*[）)》」]", " ", rest_body)
    en_only = re.sub(r"[\u4e00-\u9fff][^\nA-Za-z]*", " ", en_only)
    en_only = re.sub(r"\s+", " ", en_only).strip(" ;,.")

    for extra in re.findall(r"(?:^|\s)(n\.|v\.|adj\.|adv\.|prep\.|conj\.)\s", rest_body):
        if extra not in pos_list:
            pos_list.append(extra)

    zh = "；".join(dict.fromkeys(cleaned_zh))
    zh = re.sub(r"[；;]+", "；", zh).strip("；; ")
    pos = " / ".join(pos_list)
    return pos, en_only, zh


def parse_vocab(pages, book, start_pdf, end_pdf):
    words = []
    phrases = []
    cur_unit = 0
    in_phrases = False
    cur_entry = None
    cur_type = None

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
                m_ph = re.match(r"^(\*?[A-Za-z][A-Za-z0-9\s\-'’\.\(\)/…]+?)(?:\u2003|\u2002|\s{2,})(.+)$", raw_txt)
                if not m_ph:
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


def parse_proper_nouns(pages, book, start_pdf, end_pdf):
    items = []
    cur_unit = 0
    for p in pages:
        if p["pdf"] < start_pdf or p["pdf"] >= end_pdf:
            continue
        lines = [l for l in p["lines"] if l["y"] < 798]
        # 专有名词表可能是单栏或双栏：按栏序（左栏 x<290 先，右栏 x>=290 后）读取，避免右栏折行粘到左栏末尾
        has_two_cols = sum(1 for l in lines if l["x"] >= 290) >= 3 and sum(1 for l in lines if l["x"] < 290) >= 3
        if has_two_cols:
            sorted_lines = (
                sorted([l for l in lines if l["x"] < 290], key=lambda l: (round(l["y"], 1), l["x"]))
                + sorted([l for l in lines if l["x"] >= 290], key=lambda l: (round(l["y"], 1), l["x"]))
            )
        else:
            sorted_lines = sorted(lines, key=lambda l: (round(l["y"], 1), l["x"]))
        for l in sorted_lines:
            txt = re.sub(r"[\x00-\x08\x0b-\x1f]", "", line_text(l)).strip()
            if not txt or txt == "Appendices" or re.fullmatch(r"\d+", txt):
                continue
            m_u = re.fullmatch(r"Unit\s+(\d+)", txt)
            if m_u:
                cur_unit = int(m_u.group(1))
                continue
            m = re.match(r"^([A-Za-z0-9\s\-'’\.\:,&/\(\)èéêëàáâäòóôöùúûüñç]+?)\s*([《（(]?[\u4e00-\u9fff].*)$", txt)
            if m:
                name = re.sub(r"\s+", " ", m.group(1)).strip()
                zh = re.sub(r"\s+", " ", m.group(2)).strip()
                if name and zh:
                    items.append({"name": name, "zh": zh, "book": book, "unit": cur_unit})
            elif items:
                items[-1]["zh"] = (items[-1]["zh"] + " " + txt).strip()
    return items


def export_reading_passages(book, book_pages):
    """导出每本书的主课文通读稿，便于人工逐篇检查自然段完整性。"""
    os.makedirs(PASSAGE_DIR, exist_ok=True)
    lines = [f"# {book} 主课文通读校对稿", ""]
    cur_u = None
    for p in book_pages:
        rd_paras = [x for x in p["paras"] if x["reading"]]
        if not rd_paras:
            continue
        if p["unit"] != cur_u:
            cur_u = p["unit"]
            lines.append(f"## Unit {cur_u}")
            lines.append("")
        for x in rd_paras:
            pg_lbl = x.get("page_span") or str(p["page"])
            lines.append(f"- [p.{pg_lbl}] {x['text']}")
        lines.append("")
    with open(os.path.join(PASSAGE_DIR, f"{book}.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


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

        body_start = sec["unit_starts"][0][0]
        body_end = v_start
        if body_end > 1:
            prev_txt = "\n".join(line_text(l) for l in pages[body_end - 2]["lines"])
            if "Phonetic symbols" in prev_txt:
                body_end -= 1

        bk_pages = []
        bk_glosses = 0
        prev_rd = False
        for p in pages:
            if body_start <= p["pdf"] < body_end:
                u = page_unit(p["pdf"], sec["unit_starts"])
                bp, gl = extract_body_page(p, bk, u, prev_was_reading=prev_rd)
                prev_rd = bp["is_reading"]
                bk_pages.append(bp)
                all_glosses.extend(gl)
                bk_glosses += len(gl)

        stitched = stitch_cross_page_paras(bk_pages)
        export_reading_passages(bk, bk_pages)
        all_body.extend(bk_pages)

        w, ph = parse_vocab(pages, bk, v_start, p_start)
        pr = parse_proper_nouns(pages, bk, p_start, g_start)
        all_words.extend(w)
        all_phrases.extend(ph)
        all_proper.extend(pr)

        rd_p = sum(1 for bp in bk_pages for x in bp["paras"] if x["reading"])
        print(f"{bk:4s} 正文 {len(bk_pages):2d} 页 | 主课文自然段 {rd_p:3d}（跨页缝合 {stitched:2d}）| 词表 {len(w):3d}+{len(ph):2d} | 旁注 {bk_glosses:3d} | 专名 {len(pr):2d}")

    json.dump(all_body, open(os.path.join(OUT_DIR, "body.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"words": all_words, "phrases": all_phrases}, open(os.path.join(OUT_DIR, "vocab.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(all_glosses, open(os.path.join(OUT_DIR, "glosses.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(all_proper, open(os.path.join(OUT_DIR, "proper_nouns.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    total_rd = sum(1 for bp in all_body for x in bp["paras"] if x["reading"])
    print(f"\n合计：正文 {len(all_body)} 页 | 主课文自然段 {total_rd} 段 | 词表 {len(all_words)} 词 + {len(all_phrases)} 短语 | 旁注 {len(all_glosses)} | 专名 {len(all_proper)}")


if __name__ == "__main__":
    main()
