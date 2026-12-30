#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""库符号脚覆盖门禁：把「立创符号里的每个脚」和「我们网表里用到的脚」对一遍。

输出每个位号的未归属脚（= 库里存在、网表里没接），并按板汇总。这是 ERC「未连脚」的离线版。
用法: python3 tools/pin_coverage.py [数据目录，默认 数据终稿-v3.3]
产物: <数据目录>/未归属脚清单.csv
"""
import collections
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "eprj3" / "库" / "src"


def symbol_pins(code):
    """库符号脚号 → 脚名"""
    p = SRC / ("%s_sym.esch2" % code)
    if not p.exists():
        return None
    ids, attrs = set(), []
    for line in p.read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        head, rest = line.split("||", 1)
        h = json.loads(head)
        if h.get("type") == "PIN":
            ids.add(h["id"])
        elif h.get("type") == "ATTR":
            try:
                attrs.append(json.loads(rest.rsplit("|", 1)[0]))
            except Exception:
                pass
    num, name = {}, {}
    for a in attrs:
        if a.get("parentId") not in ids:
            continue
        if a.get("key") == "Pin Number":
            num[a["parentId"]] = str(a.get("value"))
        elif a.get("key") == "Pin Name":
            name[a["parentId"]] = str(a.get("value"))
    return {num[k]: name.get(k, "") for k in num}


def main():
    base = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "数据终稿-v3.3")
    codes = {}
    for r in csv.DictReader(open(base / "LCSC-位号映射.csv", encoding="utf-8-sig")):
        codes[(r["Board"].strip(), r["Designator"].strip())] = r["LCSC"].strip()
    cache, rows = {}, []
    for board in ("核心板", "底板"):
        cands = sorted(base.glob("映射后-%s-网表.csv" % board)) or sorted(base.glob("%s-终稿-v*-网表.csv" % board))
        nf = cands[-1]      # 优先用映射后网表（脚号已是库脚号）
        bf = sorted(base.glob("%s-终稿-v*-BOM.csv" % board))[-1]
        used = collections.defaultdict(set)
        for r in csv.DictReader(open(nf, encoding="utf-8-sig")):
            if not (r["Net"] or "").strip():
                continue
            for col in ("Node A", "Node B"):
                v = (r[col] or "").strip()
                if "-" in v:
                    d, p = v.rsplit("-", 1)
                    used[d].add(p)
        for r in csv.DictReader(open(bf, encoding="utf-8-sig")):
            d = r["Designator"].strip()
            code = codes.get((board, d))
            if not code:
                continue
            if code not in cache:
                cache[code] = symbol_pins(code)
            pins = cache[code]
            if not pins:
                continue
            miss = sorted(set(pins) - used[d], key=lambda x: (len(x), x))
            for p in miss:
                rows.append([board, d, code, p, pins[p], "未归属"])
    out = base / "未归属脚清单.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["板", "位号", "LCSC", "未归属脚", "脚名", "状态"])
        w.writerows(rows)
    g = collections.Counter((r[0], r[1]) for r in rows)
    print("未归属脚合计 %d 个（列出脚名便于判断该接地还是该标 NC）" % len(rows))
    for (b, d), n in sorted(g.items(), key=lambda kv: -kv[1]):
        names = [r[4] for r in rows if r[0] == b and r[1] == d]
        print("  %-4s %-6s %2d 脚  %s" % (b, d, n, ", ".join(sorted(set(names)))[:90]))
    print("\n→ %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
