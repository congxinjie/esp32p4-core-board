#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把我们的网表节点（引脚名 / 旧脚号）按 引脚映射表.csv 展开成「立创库符号的真实脚号」，
并逐脚核对：展开后的脚号必须真的存在于该器件立创符号里（读 eprj3/库/src/<C号>_sym.esch2 的 PIN 记录）。

用法:
    python3 tools/apply_pinmap.py 数据终稿-v3.3
输出:
    数据终稿-v3.3/映射后-核心板-网表.csv
    数据终稿-v3.3/映射后-底板-网表.csv
    数据终稿-v3.3/映射后-节点对照.csv   （原始节点 → 库脚号，便于回归时对照）
退出码 0 = 全部脚号都在库符号里；1 = 有脚号对不上。
"""
import collections
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_PIN_FIX = {"C53200251": {"7": "11"}}     # 立创符号/封装脚号不一致的已知案例
SRC = ROOT / "eprj3" / "库" / "src"


# ---------------------------------------------------------------- 库符号引脚
def symbol_pins(code):
    """库符号脚号集合；对已知库坑做与 gen_eprj3 一致的修正"""
    """从立创符号源文本里抽出全部引脚号：PIN 记录 + 其 parentId 下的 'Pin Number' ATTR"""
    p = SRC / ("%s_sym.esch2" % code)
    if not p.exists():
        return None
    pins, pin_ids = [], set()
    attr_rows = []
    for line in p.read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        head, rest = line.split("||", 1)
        h = json.loads(head)
        body = rest.rsplit("|", 1)[0]
        t = h.get("type")
        if t == "PIN":
            pin_ids.add(h["id"])
        elif t == "ATTR":
            try:
                d = json.loads(body)
            except Exception:
                continue
            attr_rows.append(d)
    for d in attr_rows:
        if d.get("key") == "Pin Number" and d.get("parentId") in pin_ids:
            v = str(d.get("value"))
            v = _PIN_FIX.get(code, {}).get(v, v)
            pins.append(v)
    return pins


# ---------------------------------------------------------------- 数据装载
def load_pinmap(base):
    mp = {}
    for r in csv.DictReader(open(base / "引脚映射表.csv", encoding="utf-8-sig")):
        mp[(r["位号"].strip(), r["我们的脚标识"].strip())] = [x.strip() for x in r["库符号脚号"].split(",")]
    return mp


def load_codes(base):
    """(板, 位号) → C 号。必须带板名：核心板 U1=ESP32-P4、底板 U1=Air780E 是同名不同料。"""
    m = {}
    f = base / "LCSC-位号映射.csv"
    if f.exists():
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            c = (r.get("LCSC") or "").strip()
            if c.startswith("C"):
                m[(r["Board"].strip(), r["Designator"].strip())] = c
    return m


def load_nets(path):
    nets = collections.OrderedDict()
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        n = (r["Net"] or "").strip()
        for x in ((r["Node A"] or "").strip(), (r["Node B"] or "").strip()):
            if n and x and x not in nets.setdefault(n, []):
                nets[n].append(x)
    return nets


def main():
    base = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "数据终稿-v3.3")
    mp = load_pinmap(base)
    codes = load_codes(base)
    pin_cache = {}
    errs, mapping_log = [], []

    # 库符号脚号缓存
    for (_b, _d), code in codes.items():
        if code not in pin_cache:
            pin_cache[code] = symbol_pins(code)

    for board in ("核心板", "底板"):
        f = sorted(base.glob("%s-终稿-v*-网表.csv" % board))[-1]   # 永远读「映射前」的网表
        nets = load_nets(f)
        out, used, unknown, badpin = [], 0, [], []
        for net, nodes in nets.items():
            expanded = []
            for node in nodes:
                des, _, tok = node.partition("-")
                if (des, tok) in mp:
                    for pin in mp[(des, tok)]:
                        expanded.append("%s-%s" % (des, pin))
                        mapping_log.append([board, net, node, "%s-%s" % (des, pin)])
                        used += 1
                        # 核对该脚号是否存在于库符号
                        code = codes.get((board, des))
                        if code and pin_cache.get(code) is not None and pin not in pin_cache[code]:
                            badpin.append((des, tok, pin, code))
                else:
                    expanded.append(node)
                    # 非映射件也核对：数字脚号必须在库符号里
                    code = codes.get((board, des))
                    if code and pin_cache.get(code) is not None and tok not in pin_cache[code]:
                        unknown.append((des, tok, code))
            expanded = list(dict.fromkeys(expanded))
            for i, a in enumerate(expanded):
                b = expanded[i + 1] if i + 1 < len(expanded) else expanded[0]
                out.append([net, a, b, "映射后" if (des and False) else ""])

        op = base / ("映射后-%s-网表.csv" % board)
        with open(op, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["Net", "Node A", "Node B", "Note"])
            w.writerows(out)
        nn = len({r[0] for r in out})
        print("[%s] %d 网 / %d 节点 → %s" % (board, nn, len({x for r in out for x in (r[1], r[2])}), op.name))
        if badpin:
            errs.append("%s: 映射出的脚号不在库符号里 %s" % (board, badpin[:8]))
        if unknown:
            errs.append("%s: 网表脚号不在库符号里 %s" % (board, unknown[:8]))

    with open(base / "映射后-节点对照.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["板", "网络", "我们的节点", "库脚号节点"])
        w.writerows(mapping_log)
    print("对照表 %d 行；映射脚 %d 个" % (len(mapping_log), len({tuple(r[:4]) for r in mapping_log})))

    if errs:
        print("\n❌ 有脚号对不上：")
        for e in errs:
            print("   ", e)
        return 1
    print("\n✔ 所有脚号（含未映射的同名件）都能在立创符号里找到")
    return 0


if __name__ == "__main__":
    sys.exit(main())
