#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 v3.1 底板的新 BTB1(J1) 针序同步到核心板，并重建 BTB 针脚定义表。

背景：v3.1 把 J1 的差分对重排成「每对两侧夹 2 根 GND 屏蔽针」，且 3V3 从 6 针加到 8 针；
J2 未变。BTB 是直通对接，所以核心板 J1 必须逐针镜像底板 v3.1 的 J1。

用法: python3 tools/make_v31.py
"""
import collections
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "数据终稿-v2"
V3 = ROOT / "数据终稿-v3"
V31 = ROOT / "数据终稿-v3.1"


def read_bom(f):
    return list(csv.DictReader(open(f, encoding="utf-8-sig")))


def read_nets(f):
    nets = collections.OrderedDict()
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        n = (r["Net"] or "").strip()
        if not n:
            continue
        for x in ((r["Node A"] or "").strip(), (r["Node B"] or "").strip()):
            if x and x not in nets.setdefault(n, []):
                nets[n].append(x)
    return nets


def write_nets(f, nets, notes=None):
    notes = notes or {}
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["Net", "Node A", "Node B", "Note"])
        for n, nodes in nets.items():
            if not nodes:
                continue
            nt = notes.get(n, "")
            if len(nodes) == 1:
                w.writerow([n, nodes[0], "", nt or "悬空 NC，独立网络"])
            else:
                for i in range(len(nodes) - 1):
                    w.writerow([n, nodes[i], nodes[i + 1], nt if i == 0 else ""])


def btb_map(nets, prefix):
    m = {}
    for n, nodes in nets.items():
        for x in nodes:
            if x.startswith(prefix + "-"):
                m[x] = n
    return m


def gates(tag, bom_rows, nets):
    seen, dup = {}, []
    for n, nodes in nets.items():
        for x in nodes:
            if x in seen and seen[x] != n:
                dup.append((x, seen[x], n))
            seen[x] = n
    solo = [n for n, v in nets.items() if len(v) < 2 and not n.startswith("NC_")]
    bdes = {r["Designator"] for r in bom_rows}
    ndes = {x.split("-")[0] for nodes in nets.values() for x in nodes}
    bad = [x for nodes in nets.values() for x in nodes if not re.match(r"^[A-Za-z_]+[0-9]+-.+$", x)]
    out = [("G1 节点唯一", "通过" if not dup else str(dup[:4])),
           ("G2 无裸单节点", "通过" if not solo else str(solo[:6])),
           ("G3 位号都在BOM", "通过" if not (ndes - bdes) else str(sorted(ndes - bdes)[:6])),
           ("G4 节点格式", "通过" if not bad else str(bad[:4]))]
    print("  [门禁 %s]" % tag)
    for k, v in out:
        print("    %-16s %s" % (k, v))
    return all(v == "通过" for _, v in out)


def main():
    car31 = read_nets(V31 / "底板-终稿-v3.1-网表.csv")
    core3 = read_nets(V3 / "核心板-终稿-v3-网表.csv")
    core_bom = read_bom(V3 / "核心板-终稿-v3-BOM.csv")
    car_bom = read_bom(V31 / "底板-终稿-v3.1-BOM.csv")

    c_j1, c_j2 = btb_map(car31, "J1"), btb_map(car31, "J2")
    k_j1, k_j2 = btb_map(core3, "J1"), btb_map(core3, "J2")
    print("底板 v3.1 J1 用了 %d 针 / J2 %d 针；核心板 v3 J1 %d / J2 %d" %
          (len(c_j1), len(c_j2), len(k_j1), len(k_j2)))
    print("J2 逐针一致:", all(k_j2.get(p) == c_j2.get(p) for p in c_j2))

    # —— 核心板：摘掉旧的 J1 节点，按底板 v3.1 的 J1 逐针重挂
    new_core = collections.OrderedDict()
    for n, nodes in core3.items():
        if n.startswith("NC_J1_"):
            continue
        f = [x for x in nodes if not x.startswith("J1-")]
        if f:
            new_core[n] = f
    for pin in range(1, 51):
        node = "J1-%d" % pin
        tgt = c_j1.get(node)
        if tgt is None:
            print("  ⚠️ 底板 v3.1 没有 J1-%d，跳过" % pin)
            continue
        if tgt.startswith("NC_"):
            new_core[tgt] = [node]
        else:
            new_core.setdefault(tgt, []).append(node)
    log = []
    for pin in range(1, 51):
        old, new = k_j1.get("J1-%d" % pin), c_j1.get("J1-%d" % pin)
        if old != new:
            log.append("J1-%d: %s → %s" % (pin, old, new))
    print("核心板 J1 重挂变更 %d 针" % len(log))
    for s in log:
        print("   ", s)

    ok = gates("核心板 v3.1", core_bom, new_core)

    # —— 两板 BTB 逐针一致性
    k_j1n = btb_map(new_core, "J1")
    same = all(k_j1n.get(p) == c_j1.get(p) for p in c_j1) and all(k_j2.get(p) == c_j2.get(p) for p in c_j2)
    print("  [跨板门禁] BTB1+BTB2 逐针一致:", "通过" if same else "失败")

    write_nets(V31 / "核心板-终稿-v3.1-网表.csv", new_core)
    # 核心板 BOM 与 v3 相同，直接复制一份带 v3.1 后缀
    with open(V31 / "核心板-终稿-v3.1-BOM.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(core_bom[0].keys()))
        w.writeheader()
        w.writerows(core_bom)

    # —— 重建 BTB 针脚定义表
    old_tbl = {}
    for r in csv.DictReader(open(V2 / "BTB-针脚定义表-终稿-v2.csv", encoding="utf-8-sig")):
        old_tbl.setdefault(r["Net"].strip(), r)          # 同网络继承 Type/Notes
    core_side = {}
    for n, nodes in new_core.items():
        core_side[n] = ", ".join(x for x in nodes if not x.startswith(("J1-", "J2-")))[:40] or "Core %s" % n
    car_side = {}
    for n, nodes in car31.items():
        car_side[n] = ", ".join(x for x in nodes if not x.startswith(("J1-", "J2-")))[:40] or "Carrier %s" % n
    rows = []
    for conn, cmap, pref in (("BTB1", c_j1, "J1"), ("BTB2", c_j2, "J2")):
        for pin in range(1, 51):
            node = "%s-%d" % (pref, pin)
            net = cmap.get(node, "")
            o = old_tbl.get(net, {})
            typ = o.get("Type", "NC" if net.startswith("NC_") else "")
            note = o.get("Notes", "")
            rows.append({"Connector": conn, "Pin": str(pin), "Net": net,
                         "Core Side Endpoint": core_side.get(net, ""),
                         "Carrier Side Endpoint": car_side.get(net, ""),
                         "Type": typ, "Notes": note})
    with open(V31 / "BTB-针脚定义表-终稿-v3.1.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["Connector", "Pin", "Net", "Core Side Endpoint",
                                           "Carrier Side Endpoint", "Type", "Notes"])
        w.writeheader()
        w.writerows(rows)
    print("写出 BTB 表 %d 行；核心板 v3.1 网表 %d 网络 %d 节点" %
          (len(rows), len(new_core), sum(len(v) for v in new_core.values())))
    print("门禁:", "全部通过" if ok and same else "有失败项，请检查")


if __name__ == "__main__":
    main()
