#!/usr/bin/env python3
"""
第一步：把七本英语课本 PDF 逐页、逐行、逐「字体段」倒出来。

产物 english/extract/raw/<书>.json（不入库，跑一次就能重新生成），结构：
    {"book": "C1", "pages": [ {"pdf": 9, "lines": [
        {"x":342, "y":246, "spans":[{"t":"文字", "f":"字体名", "s":12}, ...]}, ...]}, ...]}

为什么要留字体：这套课本的「音标」用的是一种私有编码字体（TimesKKPhoneticNewRoman），
抽出来是 /9dIdZItl/ 这样的 ASCII 乱码；页边的生词旁注、行号、角标也都靠字体和字号区分。
后面的 parse.py 全靠这些字体信息把正文、旁注、词表、专有名词表分开。
"""
import json, os, sys, glob
import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # english/
OUT = os.path.join(ROOT, "extract", "raw")

# 文件名 → 书的代号。C = 必修（compulsory），NC = 选择性必修
BOOKS = {
    "SH_EN_C_1.pdf": "C1", "SH_EN_C_2.pdf": "C2", "SH_EN_C_3.pdf": "C3",
    "SH_EN_NC_1.pdf": "NC1", "SH_EN_NC_2.pdf": "NC2",
    "SH_EN_NC_3.pdf": "NC3", "SH_EN_NC_4.pdf": "NC4",
}


def dump(path, code):
    doc = pymupdf.open(path)
    pages = []
    for i, page in enumerate(doc):
        lines = []
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                spans = [{"t": s["text"], "f": s["font"], "s": round(s["size"], 1)}
                         for s in ln["spans"] if s["text"]]
                if not spans or not "".join(s["t"] for s in spans).strip():
                    continue
                x0, y0, x1, y1 = ln["bbox"]
                lines.append({"x": round(x0, 1), "y": round(y0, 1),
                              "x1": round(x1, 1), "y1": round(y1, 1),
                              "b": b["number"], "spans": spans})
        pages.append({"pdf": i + 1, "w": round(page.rect.width), "lines": lines})
    return {"book": code, "file": os.path.basename(path), "pages": pages}


def main():
    os.makedirs(OUT, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(ROOT, "*.pdf"))):
        code = BOOKS[os.path.basename(path)]
        data = dump(path, code)
        with open(os.path.join(OUT, code + ".json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        n = sum(len(p["lines"]) for p in data["pages"])
        print(f"{code:4s} {data['file']:16s} {len(data['pages']):4d} 页  {n:6d} 行")


if __name__ == "__main__":
    main()
