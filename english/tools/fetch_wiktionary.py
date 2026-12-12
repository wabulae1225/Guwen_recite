#!/usr/bin/env python3
"""
从 Kaikki.org (English Wiktionary, CC BY-SA 4.0) 流式抽取本词表需要的英文释义与完整例句，
只保存目标词子集到 english/tools/cache/wiktionary_subset.json（不落地 534 MB 全量压缩包）。
"""
import gzip, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PARSED = os.path.join(ROOT, "extract", "parsed")
CACHE = os.path.join(HERE, "cache")
OUT = os.path.join(CACHE, "wiktionary_subset.json")
URL = "https://kaikki.org/dictionary/English/kaikki.org-dictionary-English.jsonl.gz"

SKIP_TAGS = {"archaic", "obsolete", "rare", "dated", "dialectal", "slang", "vulgar", "offensive", "historical"}
POS_MAP = {
    "noun": "n.", "verb": "v.", "adj": "adj.", "adv": "adv.",
    "prep": "prep.", "conj": "conj.", "pron": "pron.", "intj": "interj.",
    "det": "det.", "num": "num.", "article": "art.", "phrase": "phr.",
    "prep_phrase": "phr.", "name": "n.",
}


def load_targets():
    targets = set()
    for fn, key in [("word_stats.json", "word"), ("phrases.json", "phrase")]:
        p = os.path.join(PARSED, fn)
        if os.path.exists(p):
            for item in json.load(open(p, encoding="utf-8")):
                targets.add(item[key].lower())
    v_p = os.path.join(PARSED, "vocab.json")
    if os.path.exists(v_p):
        v = json.load(open(v_p, encoding="utf-8"))
        for x in v["words"]:
            targets.add(x["word"].lower())
        for x in v["phrases"]:
            targets.add(x["phrase"].lower())
    return targets


def is_clean_sentence(t):
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) < 22 or len(t) > 155:
        return False
    if not re.match(r'^[A-Z"“]', t):
        return False
    if not re.search(r'[.!?]["”]?$', t):
        return False
    if "\n" in t or "http" in t:
        return False
    return True


def main():
    os.makedirs(CACHE, exist_ok=True)
    targets = load_targets()
    print(f"目标词/词组数：{len(targets)}，开始流式抽取 Kaikki Wiktionary ...")
    sys.stdout.flush()

    proc = subprocess.Popen(
        ["curl", "-sL", URL],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    result = {}
    scanned = 0
    matched_lines = 0

    with gzip.GzipFile(fileobj=proc.stdout) as gz:
        for raw_line in gz:
            scanned += 1
            if scanned % 200000 == 0:
                print(f"  已扫描 {scanned} 行，命中词条 {len(result)} ...")
                sys.stdout.flush()
            try:
                d = json.loads(raw_line)
            except Exception:
                continue
            w = (d.get("word") or "").strip()
            lw = w.lower()
            if lw not in targets:
                continue
            matched_lines += 1

            pos_raw = d.get("pos") or ""
            pos = POS_MAP.get(pos_raw, pos_raw)
            entry = result.setdefault(lw, {"defs": [], "examples": [], "ipa": ""})

            # 取 UK / RP IPA（优先）
            if not entry["ipa"]:
                for snd in d.get("sounds") or []:
                    ipa = snd.get("ipa")
                    tags = set(snd.get("tags") or [])
                    if ipa and ("UK" in tags or "Received-Pronunciation" in tags or not entry["ipa"]):
                        entry["ipa"] = ipa
                        if "UK" in tags or "Received-Pronunciation" in tags:
                            break

            # 取清晰义项与完整例句
            for sense in d.get("senses") or []:
                s_tags = set(sense.get("tags") or [])
                if s_tags & SKIP_TAGS:
                    continue
                if "form-of" in s_tags or "alt-of" in s_tags:
                    continue
                glosses = sense.get("glosses") or []
                if glosses and len(entry["defs"]) < 3:
                    g = re.sub(r"\s+", " ", glosses[0]).strip()
                    if g and not g.startswith(("Alternative ", "Obsolete ", "Archaic ", "Plural of ", "Past ", "Present participle ", "Simple past ", "Third-person ", "Initialism of ", "Abbreviation of ")):
                        item = f"{pos} {g}" if pos else g
                        if item not in entry["defs"]:
                            entry["defs"].append(item[:180])

                for ex in sense.get("examples") or []:
                    if ex.get("type") == "quote":
                        continue
                    txt = re.sub(r"\s+", " ", (ex.get("text") or "")).strip()
                    if is_clean_sentence(txt) and len(entry["examples"]) < 2:
                        if txt not in entry["examples"]:
                            entry["examples"].append(txt)

    proc.wait()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    print(f"完成！共扫描 {scanned} 行，命中 {len(result)} 个目标词/词组，已写入 {OUT}")


if __name__ == "__main__":
    main()
