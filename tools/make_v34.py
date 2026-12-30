#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.3 → v3.4：把「库符号里存在但网表没接」的 203 个脚全部归位。

三类处理（依据 tools/pin_coverage.py 列出的脚名逐条判定）：
  1) 该接地 → 并入 GND
  2) 与同器件另一脚是同一对触点 → 并入该脚所在网络（4 脚轻触开关的 C/D 与 A/B）
  3) 故意不用 → 建独立 `NC_<位号>_<脚>` 网络（沿用数据里 NC_* 的既有约定，STRUCT-G2 天然豁免）

用法: python3 tools/make_v34.py [--src 数据终稿-v3.3] [--dst 数据终稿-v3.4]
"""
import argparse
import collections
import csv
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_LIB = ROOT / "eprj3" / "库" / "src"

# 1) 接地
GND_ADD = {
    ("核心板", "U4"): ["14", "54", "55", "56", "57", "58", "59", "60", "61"],   # ESP32-C6 GND 脚
    ("核心板", "J1"): ["51", "52", "53", "54"],                                # BTB1 固定/屏蔽脚
    ("核心板", "J2"): ["51", "52", "53", "54"],                                # BTB2 固定/屏蔽脚
    ("底板", "BT1"): ["3", "4"],                                               # JST-PH 固定焊脚
    ("底板", "J9"): ["3", "4"],                                                # 喇叭座固定脚
    ("底板", "J10"): ["3", "4"],                                               # IPEX 屏蔽脚
    ("底板", "J5"): [str(i) for i in range(16, 31)],                           # 15P FPC 座的机械/屏蔽脚
    ("底板", "J4"): ["19", "20"],                                              # 18P FPC 座机械脚
    ("底板", "J6"): ["25", "26"],                                              # 24P FPC 座机械脚
}
# 2) 与某脚同网络
SAME_NET_AS = [
    ("核心板", "SW1", "1", ["3", "4"]),   # A/B 与 C/D 是同一对触点
    ("核心板", "SW2", "1", ["3", "4"]),
    ("底板", "SW1", "1", ["3", "4"]),
]
# 3) 需要补的引脚映射行（我们的脚标识 → 库脚号），让 NC 节点走映射表
EXTRA_PINMAP = [
    ["底板", "U5", "TPS63020DSJR", "PG", "14", "PG", "手工", "v3.4: PowerGood 未用 → NC"],
    ["底板", "U6", "TCA8418RTWR", "ROW7", "1", "ROW7", "自动", "v3.4: 键扫只用 5 行 → NC"],
    ["底板", "U6", "TCA8418RTWR", "ROW6", "2", "ROW6", "自动", "v3.4: 同上"],
    ["底板", "U6", "TCA8418RTWR", "ROW5", "3", "ROW5", "自动", "v3.4: 同上"],
    ["底板", "U7", "ES8311", "MIC1N", "17", "MIC1N", "自动", "v3.4: 未用 MIC → NC"],
    ["底板", "U7", "ES8311", "MIC1P", "18", "MIC1P/DMIC_SDA", "自动", "v3.4: 未用 MIC → NC"],
    ["底板", "J3", "NANO-SIM-6P", "VPP", "C6", "VPP", "手工", "v3.4: SIM 卡座 VPP 不用 → NC"],
]


def symbol_pins(code):
    p = SRC_LIB / ("%s_sym.esch2" % code)
    if not p.exists():
        return {}
    ids, at = set(), []
    for line in p.read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        h, rest = line.split("||", 1)
        hh = json.loads(h)
        if hh.get("type") == "PIN":
            ids.add(hh["id"])
        elif hh.get("type") == "ATTR":
            try:
                at.append(json.loads(rest.rsplit("|", 1)[0]))
            except Exception:
                pass
    num, nm = {}, {}
    for a in at:
        if a.get("parentId") in ids:
            if a.get("key") == "Pin Number":
                num[a["parentId"]] = str(a.get("value"))
            elif a.get("key") == "Pin Name":
                nm[a["parentId"]] = str(a.get("value"))
    return {num[k]: nm.get(k, "") for k in num}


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
    ap.add_argument("--src", default="数据终稿-v3.3")
    ap.add_argument("--dst", default="数据终稿-v3.4")
    a = ap.parse_args()
    src, dst = ROOT / a.src, ROOT / a.dst
    dst.mkdir(parents=True, exist_ok=True)
    logs, errs = [], []

    codes = {(r["Board"].strip(), r["Designator"].strip()): r["LCSC"].strip()
             for r in csv.DictReader(open(src / "LCSC-位号映射.csv", encoding="utf-8-sig"))}
    pinmap_head, pinmap_rows = read_csv(src / "引脚映射表.csv")
    have_pm = {(r[1], r[3]) for r in pinmap_rows}
    for e in EXTRA_PINMAP:
        if (e[1], e[3]) not in have_pm:
            pinmap_rows.append(e)
            logs.append("引脚映射 += %s-%s → 库脚 %s" % (e[1], e[3], e[4]))
    write_csv(dst / "引脚映射表.csv", pinmap_head, pinmap_rows)
    shutil.copy(src / "LCSC-位号映射.csv", dst / "LCSC-位号映射.csv")
    shutil.copy(src / "LCSC映射-v3.3-新增.csv", dst / "LCSC映射-v3.4-新增.csv")

    for board in ("核心板", "底板"):
        nf = sorted(src.glob("%s-终稿-v*-网表.csv" % board))[-1]
        bf = sorted(src.glob("%s-终稿-v*-BOM.csv" % board))[-1]
        head, rows = read_csv(nf)
        nets = load_nets(nf)
        node_net = {x: n for n, v in nets.items() for x in v}
        # 我们的脚标识 → 库脚号 映射（用于把库脚号翻回我们网表的写法）
        rev = collections.defaultdict(dict)          # (des, libpin) -> token
        for r in pinmap_rows:
            if r[0] != board:
                continue
            for pin in r[4].split(","):
                rev[r[1]][pin.strip()] = r[3].strip()

        def token(des, pin):
            return rev.get(des, {}).get(pin, pin)

        # ---- 1) 接地
        for (b, des), pins in GND_ADD.items():
            if b != board:
                continue
            anchor = "U6-GND" if False else None
            gnd_nodes = nets.get("GND", [])
            anchor = gnd_nodes[-1] if gnd_nodes else None
            for pin in pins:
                node = "%s-%s" % (des, pin)
                if node in node_net:
                    continue
                rows.append(["GND", node, anchor, "v3.4: 接 GND"])
                nets["GND"].append(node)
                node_net[node] = "GND"
                anchor = node
                logs.append("%s %s: %s → GND" % (board, des, node))

        # ---- 2) 同网络
        for b, des, srcpin, pins in SAME_NET_AS:
            if b != board:
                continue
            net = node_net.get("%s-%s" % (des, srcpin))
            if not net:
                errs.append("%s %s-%s 没有网络，无法并网" % (board, des, srcpin))
                continue
            for pin in pins:
                node = "%s-%s" % (des, pin)
                if node in node_net:
                    continue
                rows.append([net, node, "%s-%s" % (des, srcpin), "v3.4: 同一对触点并网"])
                nets[net].append(node)
                node_net[node] = net
                logs.append("%s %s: %s 并入 %s（与 pin%s 同触点）" % (board, des, node, net, srcpin))

        # ---- 3) 其余未归属脚 → NC_<位号>_<脚>
        used_by_des = collections.defaultdict(set)
        for x in node_net:
            d, _, pin = x.rpartition("-")
            used_by_des[d].add(pin)
        nc_count = 0
        for (b, des), code in sorted(codes.items()):
            if b != board:
                continue
            pins = symbol_pins(code)
            for pin, pname in pins.items():
                if pin in used_by_des.get(des, set()) or token(des, pin) in used_by_des.get(des, set()):
                    continue
                node = "%s-%s" % (des, token(des, pin))
                if node in node_net:
                    continue
                netname = "NC_%s_%s" % (des, pin)
                rows.append([netname, node, node, "v3.4: %s 未用（脚名 %s）→ NC" % (pin, pname)])
                node_net[node] = netname
                nc_count += 1
        logs.append("%s: 新增 %d 个 NC_* 单节点网络" % (board, nc_count))
        write_csv(dst / ("%s-终稿-v3.4-网表.csv" % board), head, rows)
        shutil.copy(bf, dst / ("%s-终稿-v3.4-BOM.csv" % board))

    shutil.copy(sorted(src.glob("BTB-针脚定义表-终稿-v*.csv"))[-1], dst / "BTB-针脚定义表-终稿-v3.4.csv")

    # ---------------- 门禁
    print("=== 数据终稿-v3.4 门禁 ===")
    for board in ("核心板", "底板"):
        nets = load_nets(dst / ("%s-终稿-v3.4-网表.csv" % board))
        real = {n: v for n, v in nets.items() if not n.startswith("NC_")}
        seen, bad = {}, 0
        for n, v in nets.items():
            for x in v:
                if x in seen and seen[x] != n:
                    bad += 1
                seen[x] = n
        solo = [n for n, v in real.items() if len(v) < 2]
        print("  [%s] 真网络 %d / 总网络 %d / 节点 %d | 重复节点 %d | 裸单节点真网络 %d"
              % (board, len(real), len(nets), len(seen), bad, len(solo)))
        if bad:
            errs.append("%s 有 %d 个重复节点" % (board, bad))
        if solo:
            errs.append("%s 裸单节点真网络 %s" % (board, solo[:4]))

    # 跨板 BTB 逐针一致（只比真网络）
    def netof(nets, d, p):
        for n, v in nets.items():
            if "%s-%s" % (d, p) in v:
                return n
        return None
    cn = load_nets(dst / "核心板-终稿-v3.4-网表.csv")
    kn = load_nets(dst / "底板-终稿-v3.4-网表.csv")
    # 只比两板共有的 50 个信号脚：核心板公座符号有 51~54（固定/屏蔽脚），底板母座符号没有这 4 个脚
    mism = [(j, p) for j in ("J1", "J2") for p in range(1, 51)
            if netof(cn, j, str(p)) != netof(kn, j, str(p))]
    shield = [str(p) for j in ("J1", "J2") for p in (51, 52, 53, 54) if netof(cn, j, str(p)) == "GND"]
    print("  [跨板] BTB J1/J2 1..50 逐针一致 %d/100 → %s | 核心板公座屏蔽脚接地 %d/8"
          % (100 - len(mism), "通过" if not mism else "失败 %s" % mism[:4], len(shield)))
    if mism:
        errs.append("BTB 不一致 %s" % mism[:4])

    (dst / "变更日志-v3.4.md").write_text(
        "# 变更日志 v3.3 → v3.4（库符号未归属脚归位：接地 / 并网 / NC）\n\n"
        "生成器：`tools/make_v34.py`（依据 `tools/pin_coverage.py` 列出的 203 个未归属脚）\n\n" +
        "\n".join("- " + l for l in logs) +
        "\n\n## 分类依据\n\n"
        "| 类别 | 判定 | 依据 |\n|---|---|---|\n"
        "| 接地 | U4(ESP32-C6) GND 脚 14/54~61；J1/J2 51~54（BTB 固定屏蔽）；BT1/J9/J10 3,4（固定焊脚）；"
        "J5 16~30、J4 19,20、J6 25,26（FPC 座机械/屏蔽脚） | 库符号脚名 = GND，或接插件固定/屏蔽脚 |\n"
        "| 并网 | SW1/SW2 3,4(C/D) 并入 pin1(A) 网络 | 4 脚轻触开关 A/B 与 C/D 是同一对触点 |\n"
        "| NC | 其余全部（Air780E 67 脚 RESERVED/未用功能、C6 与 P4 未用 GPIO、ESD 未用通道、"
        "U12 的 NC/D+/D-/VSET、J8 SBU1/SBU2、U5 PG、U6 ROW5~7、U7 MIC1N/P、J3 VPP、U11 pin6、J7 未用信号脚） | 逐脚看库符号脚名确认「未用」；"
        "D+/D- 按 H1 决议保持悬空 |\n", encoding="utf-8")

    if errs:
        print("\n❌ 门禁未通过：")
        for e in errs:
            print("   ", e)
        return 1
    print("\n✔ 门禁通过，产物在 %s" % dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
