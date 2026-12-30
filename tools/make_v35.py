#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.4 → v3.5：修 J5（1-1734248-5）30 焊盘 / 15 触点映射，并把 J7 固定脚接地。

背景（外部评审拦下的硬伤，查证结论）：
  * TE `1-1734248-5` = 1.0mm ZIF **15 位** FPC 座，但立创符号/封装给的是 **30 个焊盘**：
    15 个 x 位置 × 上下 2 排（每触点 2 个焊盘，同 x），即触点 k = 焊盘 (2k-1, 2k)。
  * v3.4 把"多出来的 16~30"当机械脚接了 GND —— **错**：那正好是触点 8~15 的第二个焊盘，会把信号直接短到地。
  * 正确做法：我们的 J5-1..15（触点号）经引脚映射表展开成 (1,2),(3,4)…(29,30) 两个焊盘同网络；不再有 GND 节点。
  * 顺带：J7（C3168186）有 2 个编号为 `0` 的焊盘（x = ±350.4 mil，最外端）→ 是固定耳，应接 GND（v3.4 误标 NC）。

对照确认（同一批封装几何）：J4(20 焊盘=18+2 耳)、J6(26=24+2 耳) 无同 x 多焊盘 → v3.4 的接法正确，不动。

用法: python3 tools/make_v35.py [--src 数据终稿-v3.4] [--dst 数据终稿-v3.5]
"""
import argparse
import collections
import csv
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_csv(p):
    with open(p, encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="数据终稿-v3.4")
    ap.add_argument("--dst", default="数据终稿-v3.5")
    a = ap.parse_args()
    src, dst = ROOT / a.src, ROOT / a.dst
    dst.mkdir(parents=True, exist_ok=True)
    logs, errs = [], []

    head, rows = read_csv(src / "底板-终稿-v3.4-网表.csv")
    nets = load_nets(src / "底板-终稿-v3.4-网表.csv")

    # 1) 撤掉 v3.4 给 J5-16..30 加的 GND 节点
    drop = {"J5-%d" % i for i in range(16, 31)}
    before = len(rows)
    rows = [r for r in rows if not ((r[1].strip() in drop) or (r[2].strip() in drop))]
    logs.append("底板: 撤销 J5-16~30 接 GND 的 %d 条记录（那是触点 8~15 的第二焊盘）" % (before - len(rows)))

    # 2) J7 固定耳（脚号 0）从 NC 改成 GND
    gnd_rows = [r for r in rows if r[0].strip() == "GND"]
    anchor = gnd_rows[-1][2].strip() if gnd_rows else "TP13-1"
    new_rows, moved = [], 0
    for r in rows:
        if r[0].strip() == "NC_J7_0":
            moved += 1
            continue
        new_rows.append(r)
    if moved:
        new_rows.append(["GND", "J7-0", anchor, "v3.5: J7 固定耳(2 个 0 号焊盘) 接 GND"])
        logs.append("底板: J7-0（固定耳）从 NC 改为 GND")
    else:
        logs.append("底板: J7-0 原本就不在 NC_ 里（无需处理）")
    rows = new_rows

    write_csv(dst / "底板-终稿-v3.5-网表.csv", head, rows)
    shutil.copy(src / "底板-终稿-v3.4-BOM.csv", dst / "底板-终稿-v3.5-BOM.csv")
    shutil.copy(src / "核心板-终稿-v3.4-网表.csv", dst / "核心板-终稿-v3.5-网表.csv")
    shutil.copy(src / "核心板-终稿-v3.4-BOM.csv", dst / "核心板-终稿-v3.5-BOM.csv")
    shutil.copy(src / "BTB-针脚定义表-终稿-v3.4.csv", dst / "BTB-针脚定义表-终稿-v3.5.csv")
    shutil.copy(src / "LCSC-位号映射.csv", dst / "LCSC-位号映射.csv")

    # 3) 引脚映射表：J5 触点 k → 焊盘 (2k-1, 2k)
    pm_head, pm_rows = read_csv(src / "引脚映射表.csv")
    have = {(r[1].strip(), r[3].strip()) for r in pm_rows}
    for k in range(1, 16):
        if ("J5", str(k)) in have:
            continue
        newp = "%d,%d" % (2 * k - 1, 2 * k)
        pm_rows.append(["底板", "J5", "1-1734248-5", str(k), newp, "%d,%d" % (2 * k - 1, 2 * k),
                        "手工", "v3.5: 15 位 ZIF 座每触点有上下 2 个焊盘（同 x），两个都要接同一网络"])
    # J7 的脚 0 保持 identity（网表里写 0）
    write_csv(dst / "引脚映射表.csv", pm_head, pm_rows)
    logs.append("引脚映射表: 新增 J5 触点 1~15 → 焊盘 (1,2)…(29,30)，共 15 行")

    # 4) 门禁
    cn = load_nets(dst / "核心板-终稿-v3.5-网表.csv")
    kn = load_nets(dst / "底板-终稿-v3.5-网表.csv")
    print("=== 数据终稿-v3.5 门禁 ===")
    for board, nets2 in (("核心板", cn), ("底板", kn)):
        real = {n: v for n, v in nets2.items() if not n.startswith("NC_")}
        seen, dup = {}, 0
        for n, v in nets2.items():
            for x in v:
                if x in seen and seen[x] != n:
                    dup += 1
                seen[x] = n
        solo = [n for n, v in real.items() if len(v) < 2]
        print("  [%s] 真网络 %d / 总 %d / 节点 %d | 重复节点 %d | 裸单节点真网络 %d"
              % (board, len(real), len(nets2), len(seen), dup, len(solo)))
        if dup:
            errs.append("%s 重复节点 %d" % (board, dup))
        if solo:
            errs.append("%s 裸单节点 %s" % (board, solo[:4]))

    def netof(nets2, d, p):
        for n, v in nets2.items():
            if "%s-%s" % (d, p) in v:
                return n
        return None
    mism = [(j, p) for j in ("J1", "J2") for p in range(1, 51)
            if netof(cn, j, str(p)) != netof(kn, j, str(p))]
    print("  [跨板] BTB J1/J2 1..50 逐针一致 %d/100 → %s"
          % (100 - len(mism), "通过" if not mism else "失败 %s" % mism[:4]))
    if mism:
        errs.append("BTB 不一致 %s" % mism[:4])

    # J5 只能有 1..15（触点号）；不得出现 16..30 这种"第二焊盘"当独立脚
    allnodes = {x for v in kn.values() for x in v}
    j5_bad = sorted(x for x in allnodes if x.startswith("J5-") and x.split("-")[1].isdigit()
                    and int(x.split("-")[1]) > 15)
    print("  [J5] 网表里的 J5 脚号: %s | 超过 15 的（不该有）: %s"
          % (sorted({x for x in allnodes if x.startswith("J5-")}, key=lambda s: int(s.split("-")[1])),
             j5_bad or "无"))
    if j5_bad:
        errs.append("J5 出现 >15 的脚号: %s" % j5_bad[:6])
    # 映射后 GND 上的 J5 焊盘数应为偶数（成对）
    gnd_j5 = [x for x in kn.get("GND", []) if x.startswith("J5-")]
    print("  [J5] 接 GND 的触点(焊盘对): %s" % (gnd_j5 or "无"))

    (dst / "变更日志-v3.5.md").write_text(
        "# 变更日志 v3.4 → v3.5（J5 30 焊盘 / 15 触点映射修正；J7 固定耳接地）\n\n"
        "生成器：`tools/make_v35.py`\n\n" + "\n".join("- %s" % l for l in logs) + "\n\n"
        "## 依据\n\n"
        "* TE `1-1734248-5`（立创 `C2922285`）是 **15 位** 1.0mm ZIF FPC 座，但立创符号/封装有 **30 个焊盘**：\n"
        "  实测焊盘几何 15 个 x 位置 × 上下 2 排（同 x 一对），即触点 k = 焊盘 **(2k-1, 2k)**。\n"
        "  （第三方库页面亦标 \"SMD,P=1mm ... with **30 pins**\"。）\n"
        "* 所以 v3.4 把 16~30 当机械脚接 GND 是**硬伤**：会短接触点 8~15 的第二个焊盘。\n"
        "* 同批核对：J4(20=18+2 耳)、J6(26=24+2 耳) 无同 x 多焊盘 → v3.4 接法正确；\n"
        "  J7(C3168186) 有 2 个编号 `0` 的焊盘位于最外端(x=±350.4mil) = 固定耳 → 改接地。\n", encoding="utf-8")

    if errs:
        print("\n❌ 门禁未通过：")
        for e in errs:
            print("   ", e)
        return 1
    print("\n✔ 门禁通过，产物在 %s" % dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
