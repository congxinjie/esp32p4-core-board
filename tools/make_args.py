#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从「映射后网表」生成两份 args：
  ① <out>.json        → add_nets_verify.js 用（只含真网络，NC_* 不画线）
  ② <out>.nc.json     → mark_noconnect.js 用（NC_* 的引脚标 No-Connect）

用法: python3 tools/make_args.py <映射后网表.csv> <原理图名> <输出前缀>
"""
import collections
import csv
import json
import re
import sys

nets_pins = collections.defaultdict(dict)   # desig -> {pin: net}
nc_pins = collections.defaultdict(list)     # desig -> [pin]（NC_* 的脚）

for r in csv.DictReader(open(sys.argv[1], encoding="utf-8-sig")):
    net = (r.get("Net") or "").strip()
    if not net:
        continue
    for col in ("Node A", "Node B"):
        v = (r.get(col) or "").strip()
        m = re.match(r"^([A-Za-z_]+[0-9]*)-(.+)$", v)
        if not m:
            continue
        d, p = m.group(1), m.group(2)
        if net.startswith("NC_"):
            if p not in nc_pins[d]:
                nc_pins[d].append(p)
        else:
            nets_pins[d][p] = net

prefix = sys.argv[3]
json.dump({"sch": sys.argv[2], "designators": sorted(nets_pins),
           "pinnets": {d: dict(v) for d, v in nets_pins.items()}},
          open(prefix + ".json", "w"), ensure_ascii=False)
json.dump({"sch": sys.argv[2], "ncPins": {d: sorted(v) for d, v in nc_pins.items()}},
          open(prefix + ".nc.json", "w"), ensure_ascii=False)
print("真网络引脚 %d 个（%d 器件）| NC 引脚 %d 个（%d 器件）"
      % (sum(len(v) for v in nets_pins.values()), len(nets_pins),
         sum(len(v) for v in nc_pins.values()), len(nc_pins)), file=sys.stderr)
