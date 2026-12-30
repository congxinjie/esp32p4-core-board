#!/usr/bin/env python3
"""从 网表 CSV 生成 add_nets.js 要的 --args JSON。

用法：python3 make_nets_args.py <网表.csv> <原理图名> > nets.json
输出：{"sch": "核心板", "designators": [...], "pinnets": {"U1": {"1": "XTAL_32K_P", ...}}}
"""
import collections
import csv
import json
import re
import sys

byd = collections.defaultdict(dict)
for r in csv.DictReader(open(sys.argv[1], encoding="utf-8-sig")):
    net = (r.get("Net") or "").strip()
    if not net:
        continue
    for col in ("Node A", "Node B"):
        v = (r.get(col) or "").strip()
        m = re.match(r"^([A-Za-z_]+[0-9]*)-(.+)$", v)
        if m:
            byd[m.group(1)][m.group(2)] = net

json.dump({"sch": sys.argv[2], "designators": sorted(byd), "pinnets": dict(byd)},
          sys.stdout, ensure_ascii=False)
print("位号 %d / 引脚 %d" % (len(byd), sum(len(v) for v in byd.values())), file=sys.stderr)
