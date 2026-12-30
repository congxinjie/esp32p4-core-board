#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""位号盘点：每个位号前缀的已用编号 / 空号 / 下一个可用号；并标记"退役位号"（曾用于已删器件，禁止回收）。

用法: python3 tools/designator_inventory.py [数据目录，默认 数据终稿-v3.1]
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "数据终稿-v3.1")

# 退役位号：v3 之前存在、v3 起被删除的器件，禁止回收（避免"同名不同物"的历史混淆）
RETIRED = {
    "底板": {"U2": "TP4056 充电", "U3": "DW01A 保护", "U4": "8205A 双MOS",
             "R11": "TP4056 PROG 2K", "R22": "DW01 CS 1K", "R23": "DW01 VCC 100R",
             "R26": "Air780E VBUS 1K", "C31": "DW01 VCC 0.1uF"},
    "核心板": {},
}


def inventory(tag, bom_path):
    rows = list(csv.DictReader(open(bom_path, encoding="utf-8-sig")))
    used = [r["Designator"].strip() for r in rows]
    print("== %s (%d 器件)  %s" % (tag, len(used), bom_path.name))
    prefs = set()
    for d in used:
        m = re.match(r"^[A-Za-z]+", d)
        if m:
            prefs.add(m.group(0))
    prefixes = sorted(prefs)
    for p in prefixes:
        nums = sorted(int(d[len(p):]) for d in used
                      if d.startswith(p) and d[len(p):].isdigit())
        if not nums:
            continue
        gaps = [n for n in range(1, max(nums) + 1) if n not in nums]
        gap_txt = []
        for n in gaps:
            d = "%s%d" % (p, n)
            gap_txt.append(d + ("(退役·%s)" % RETIRED[tag][d] if d in RETIRED[tag] else ""))
        print("  %-4s max=%-3d 下一个可用=%s%-3d 空号: %s" %
              (p, max(nums), p, max(nums) + 1, ", ".join(gap_txt) or "无"))
    return set(used)


def main():
    for tag, f in (("核心板", "核心板-终稿-v3.1-BOM.csv"), ("底板", "底板-终稿-v3.1-BOM.csv")):
        p = SRC / f
        if p.exists():
            inventory(tag, p)
    print("\n规则：新器件一律用 max+1（如 R43 / C56 / U16 / TP12），**不要回收退役位号**。")


if __name__ == "__main__":
    main()
