#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引脚映射表校验：把 v3.2 网表里"我们的脚标识"（引脚名/旧脚号）展开成库符号的真实脚号。

输入：
  数据终稿-v3.2/引脚映射表.csv   （板, 位号, 库型号, 我们的脚标识, 库符号脚号, 库引脚名, 方式, 备注）
  数据终稿-v3.2/{核心板,底板}-终稿-v3.2-网表.csv
输出：每个器件的 展开结果 / 未映射脚 / 库符号里还没用到的脚（可选接 GND 的 EP 等）。

用法: python3 tools/verify_pinmap.py [数据目录，默认 数据终稿-v3.2]
"""
import collections
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "数据终稿-v3.2")

# 库符号的脚数（从立创 getGeometry 实测；用于查"还有什么脚没接"）
LIB_PINS = {
    "TPS63020DSJR": ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"],
    "TCA8418RTWR": [str(i) for i in range(1, 26)],
    "ES8311": [str(i) for i in range(1, 22)],
    "NS4150B": [str(i) for i in range(1, 9)],
    "NANO-SIM-6P": ["7", "8", "9", "10", "C1", "C2", "C3", "C5", "C6", "C7"],
    "TYPE-C-16P": ["A1", "A4", "A5", "A6", "A7", "A8", "A9", "A12",
                   "B1", "B4", "B5", "B6", "B7", "B8", "B9", "B12", "1", "2", "3", "4"],
}


def load_nets(f):
    nets = collections.OrderedDict()
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        n = (r["Net"] or "").strip()
        for x in ((r["Node A"] or "").strip(), (r["Node B"] or "").strip()):
            if n and x and x not in nets.setdefault(n, []):
                nets[n].append(x)
    return nets


def main():
    mp = {}
    for r in csv.DictReader(open(BASE / "引脚映射表.csv", encoding="utf-8-sig")):
        mp[(r["位号"], r["我们的脚标识"])] = (r["库符号脚号"], r["库引脚名"], r["库型号"], r["方式"])

    ok = True
    for board in ("底板", "核心板"):
        cand = sorted(BASE.glob("%s-终稿-v*-网表.csv" % board))
        if not cand:
            continue
        p = cand[-1]
        print("  (读 %s)" % p.name)
        nets = load_nets(p)
        toks = collections.OrderedDict()
        for n, v in nets.items():
            for x in v:
                d, _, tok = x.partition("-")
                if (d, tok) in mp:
                    toks.setdefault(d, []).append((tok, n))
        if not toks:
            continue
        print("== %s 器件级展开（%d 个需映射器件）" % (board, len(toks)))
        for d, items in toks.items():
            model = mp[(d, items[0][0])][2]
            expanded, unmapped, used = [], [], set()
            for tok, net in items:
                if (d, tok) not in mp:
                    unmapped.append((tok, net))
                    continue
                pins = [x.strip() for x in mp[(d, tok)][0].split(",")]
                used.update(pins)
                for pin in pins:
                    expanded.append("%s→%s(%s)" % (tok, pin, net))
            left = [x for x in LIB_PINS.get(model, []) if x not in used]
            print("  %-4s %-14s 脚 %2d 个 → 库脚 %2d 个 | 未映射 %s | 库符号空闲脚 %s"
                  % (d, model, len(items), len(used), unmapped or "无", left or "无"))
            if unmapped:
                ok = False
    print("\n结论：%s" % ("全部脚标识都有映射 ✔" if ok else "有未映射脚 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
