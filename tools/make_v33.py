#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.2 → 数据终稿-v3.3：补 H9（QFN 散热焊盘 + SIM 卡座壳体脚 接地）

改动（只有底板 6 个节点，全部并入 GND，网络数不变）：
  U6-EP     TCA8418RTWR 底部散热焊盘（库脚 25）→ GND
  U7-EP     ES8311 底部散热焊盘（库脚 21）    → GND
  J3-EH1~4  NANO-SIM 卡座 4 个壳体脚（库脚 7/8/9/10）→ GND
核心板：与 v3.2 完全一致（仅改文件名）。

用法: python3 tools/make_v33.py [--src 数据终稿-v3.2] [--dst 数据终稿-v3.3]
"""
import argparse
import collections
import csv
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ADD_GND = [  # (新节点, 锚点：挂到该已有 GND 节点上)
    ("U6-EP", "U6-GND"),
    ("U7-EP", "U7-GND"),
    ("J3-EH1", "J3-5"),
    ("J3-EH2", "J3-5"),
    ("J3-EH3", "J3-5"),
    ("J3-EH4", "J3-5"),
]


def read_csv(p):
    with open(p, encoding="utf-8-sig") as fh:
        r = list(csv.reader(fh))
    return r[0], r[1:]


def write_csv(p, head, rows):
    with open(p, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        w.writerows(rows)


def load_nets(p):
    nets = collections.OrderedDict()
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        n = (r["Net"] or "").strip()
        for x in ((r["Node A"] or "").strip(), (r["Node B"] or "").strip()):
            if n and x and x not in nets.setdefault(n, []):
                nets[n].append(x)
    return nets


def gates(tag, nets, bom):
    errs = []
    # G1 节点唯一
    seen = {}
    for n, v in nets.items():
        for x in v:
            if x in seen and seen[x] != n:
                errs.append("G1 节点 %s 同时在 %s 与 %s" % (x, seen[x], n))
            seen[x] = n
    # G2 无裸单节点
    for n, v in nets.items():
        if len(v) < 2 and not n.startswith("NC_"):
            errs.append("G2 裸单节点网络 %s" % n)
    # G3 R/C/L 双脚完整
    for d in [r["Designator"].strip() for r in bom if re.match(r"^[RCL]\d+$", r["Designator"].strip())]:
        ps = {x.split("-", 1)[1] for v in nets.values() for x in v if x.split("-", 1)[0] == d}
        if ps != {"1", "2"}:
            errs.append("G3 %s 引脚=%s" % (d, sorted(ps)))
    print("  [%s] %d 器件 / %d 网络 / %d 节点 → %s"
          % (tag, len(bom), len(nets), sum(len(v) for v in nets.values()),
             "门禁通过" if not errs else "门禁失败: " + "; ".join(errs[:5])))
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="数据终稿-v3.2")
    ap.add_argument("--dst", default="数据终稿-v3.3")
    a = ap.parse_args()
    src, dst = ROOT / a.src, ROOT / a.dst
    dst.mkdir(parents=True, exist_ok=True)

    logs, errs = [], []

    # ---------- 底板：加 6 个 GND 节点
    nh, nrows = read_csv(src / "底板-终稿-v3.2-网表.csv")
    bh, brows = read_csv(src / "底板-终稿-v3.2-BOM.csv")
    nets = load_nets(src / "底板-终稿-v3.2-网表.csv")
    for node, anchor in ADD_GND:
        if node in {x for v in nets.values() for x in v}:
            errs.append("节点 %s 已存在" % node)
            continue
        if anchor not in nets["GND"]:
            errs.append("锚点 %s 不在 GND 中" % anchor)
            continue
        nrows.append(["GND", node, anchor, "v3.3(H9) 接地"])
        logs.append("底板 H9: GND += %s（锚点 %s）" % (node, anchor))

    # 写底板
    write_csv(dst / "底板-终稿-v3.3-网表.csv", nh, nrows)
    write_csv(dst / "底板-终稿-v3.3-BOM.csv", bh, brows)

    # ---------- 核心板：原样（仅改名）
    shutil.copy(src / "核心板-终稿-v3.2-网表.csv", dst / "核心板-终稿-v3.3-网表.csv")
    shutil.copy(src / "核心板-终稿-v3.2-BOM.csv", dst / "核心板-终稿-v3.3-BOM.csv")
    shutil.copy(src / "BTB-针脚定义表-终稿-v3.2.csv", dst / "BTB-针脚定义表-终稿-v3.3.csv")
    shutil.copy(src / "引脚映射表.csv", dst / "引脚映射表.csv")
    shutil.copy(src / "LCSC映射-v3.2-新增.csv", dst / "LCSC映射-v3.3-新增.csv")

    # ---------- 引脚映射补充：EP / EH
    mh, mrows = read_csv(dst / "引脚映射表.csv")
    extra = [
        ["底板", "U6", "TCA8418RTWR", "EP", "25", "EP", "手工", "v3.3(H9)：底部散热焊盘接 GND"],
        ["底板", "U7", "ES8311", "EP", "21", "EP", "手工", "v3.3(H9)：底部散热焊盘接 GND"],
        ["底板", "J3", "NANO-SIM-6P", "EH1", "7", "EH1", "手工", "v3.3(H9)：卡座壳体脚接 GND"],
        ["底板", "J3", "NANO-SIM-6P", "EH2", "8", "EH2", "手工", "v3.3(H9)：卡座壳体脚接 GND"],
        ["底板", "J3", "NANO-SIM-6P", "EH3", "9", "EH3", "手工", "v3.3(H9)：卡座壳体脚接 GND"],
        ["底板", "J3", "NANO-SIM-6P", "EH4", "10", "EH4", "手工", "v3.3(H9)：卡座壳体脚接 GND"],
    ]
    have = {(r[1], r[3]) for r in mrows}
    for e in extra:
        if (e[1], e[3]) not in have:
            mrows.append(e)
            logs.append("引脚映射: %s-%s → 库脚 %s（%s）" % (e[1], e[3], e[4], e[5]))
    write_csv(dst / "引脚映射表.csv", mh, mrows)

    # ---------- 门禁
    print("=== 数据终稿-v3.3 门禁 ===")
    car_nets = load_nets(dst / "底板-终稿-v3.3-网表.csv")
    core_nets = load_nets(dst / "核心板-终稿-v3.3-网表.csv")
    _, k_bom = read_csv(dst / "底板-终稿-v3.3-BOM.csv")
    kb = [dict(zip(bh, r)) for r in k_bom]
    cho, c_bom = read_csv(dst / "核心板-终稿-v3.3-BOM.csv")
    cb = [dict(zip(cho, r)) for r in c_bom]
    errs += gates("底板", car_nets, kb)
    errs += gates("核心板", core_nets, cb)

    # 跨板 BTB 逐针一致
    def netof(nets, d, p):
        for n, v in nets.items():
            if "%s-%s" % (d, p) in v:
                return n
        return None
    bad = [(j, p) for j in ("J1", "J2") for p in range(1, 51)
           if netof(core_nets, j, str(p)) != netof(car_nets, j, str(p))]
    print("  [跨板] BTB1+BTB2 逐针一致 %d/100 → %s" % (100 - len(bad), "通过" if not bad else "失败 %s" % bad[:5]))
    if bad:
        errs.append("BTB 不一致 %s" % bad[:5])

    # H9 确认
    gnd = car_nets["GND"]
    for node, _ in ADD_GND:
        if node not in gnd:
            errs.append("H9 未生效: %s" % node)
    print("  [H9] GND 共 %d 节点，新增在其中: %s"
          % (len(gnd), [n for n, _ in ADD_GND if n in gnd]))

    # 变更日志
    (dst / "变更日志-v3.3.md").write_text(
        "# 变更日志 v3.2 → v3.3（H9 接地补全）\n\n"
        "生成器：`tools/make_v33.py`\n\n" +
        "\n".join("- %s" % l for l in logs) +
        "\n\n## 规模\n\n"
        "| 板 | 器件 | 网络 | 节点 |\n|---|---|---|---|\n"
        "| 核心板 | %d | %d | %d |\n" % (len(cb), len(core_nets), sum(len(v) for v in core_nets.values())) +
        "| 底板 | %d | %d | %d |\n" % (len(kb), len(car_nets), sum(len(v) for v in car_nets.values())) +
        "\n网络数未变（只往 GND 里加节点）。\n", encoding="utf-8")

    if errs:
        print("\n❌ 门禁未通过：")
        for e in errs:
            print("   ", e)
        return 1
    print("\n✔ 全部通过，产物在 %s" % dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
