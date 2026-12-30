#!/usr/bin/env python3
"""把 lceda-pro 导出的 Protel2 网表和 数据终稿-v2 的网表 CSV 逐网络比对。

用法：
    python3 verify_netlist.py <protel2.txt> <网表-终稿-v2.csv>

退出码 0 = 完全一致（网络数、节点集合都相同）；1 = 有差异。
"""
import collections
import csv
import re
import sys


def parse_protel2(path):
    """Protel2 网表段落格式：一行 "("，下一行是网络名，之后每行 "位号-引脚 ..."，最后 ")""" ""
    lines = [l.strip() for l in open(path, encoding="utf-8-sig").read().split("\n")]
    nets = {}
    i = 0
    while i < len(lines):
        if lines[i] == "(":
            name = lines[i + 1].strip()
            i += 2
            nodes = set()
            while i < len(lines) and lines[i] != ")":
                tok = lines[i].split()
                if tok and "-" in tok[0]:
                    d, p = tok[0].rsplit("-", 1)
                    nodes.add((d, p))
                i += 1
            nets[name] = nodes
        i += 1
    return nets


def parse_csv(path):
    out = collections.defaultdict(set)
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        net = (r.get("Net") or "").strip()
        if not net:
            continue
        for col in ("Node A", "Node B"):
            v = (r.get(col) or "").strip()
            m = re.match(r"^([A-Za-z_]+[0-9]*)-(.+)$", v)
            if m:
                out[net].add((m.group(1), m.group(2)))
    return dict(out)


def compare(protel, want):
    ok, missing, diff = [], [], []
    for net, nodes in want.items():
        got = protel.get(net)
        if got is None:
            missing.append(net)
        elif got == nodes:
            ok.append(net)
        else:
            diff.append((net, sorted(nodes - got), sorted(got - nodes)))
    extra = [n for n in protel if n not in want]
    return ok, missing, diff, extra


if __name__ == "__main__":
    protel = parse_protel2(sys.argv[1])
    want = parse_csv(sys.argv[2])
    ok, missing, diff, extra = compare(protel, want)
    wn = sum(len(v) for v in want.values())
    gn = sum(len(v) for v in protel.values())
    print("CSV   : %3d 网络 / %3d 节点" % (len(want), wn))
    print("网表  : %3d 网络 / %3d 节点" % (len(protel), gn))
    print("完全一致: %d / %d" % (len(ok), len(want)))
    if missing:
        print("缺网络 (%d): %s" % (len(missing), ", ".join(missing[:12])))
    for net, miss, more in diff[:12]:
        print("  节点差异 %s: 缺 %s, 多 %s" % (net, miss, more))
    if extra:
        print("网表多出网络 (%d): %s" % (len(extra), ", ".join(extra[:12])))
    sys.exit(0 if (not missing and not diff and not extra) else 1)
