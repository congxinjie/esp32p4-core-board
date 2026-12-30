#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v2 → v3 生成器（docs/09 的 B1~B7 / C1~C4 + 方案 B 的 v1 精简底板）

用法: python3 tools/make_v3.py
输出: 数据终稿-v3/{核心板,底板}-{BOM,网表}-终稿-v3.csv
      数据终稿-v3/底板-精简v1-{BOM,网表}.csv      （方案 B 第一版打样板）
      数据终稿-v3/变更日志.md
"""
import collections
import csv
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "数据终稿-v2"
DST = Path(__file__).resolve().parent.parent / "数据终稿-v3"
LOG = []


def log(s):
    LOG.append(s)
    print(s)


# ---------------------------------------------------------------- 读
def read_board(tag):
    bom_rows = list(csv.DictReader(open(SRC / ("%s-BOM-终稿-v2.csv" % tag), encoding="utf-8-sig")))
    net_rows = list(csv.DictReader(open(SRC / ("%s-网表-终稿-v2.csv" % tag), encoding="utf-8-sig")))
    nets = collections.OrderedDict()
    for r in net_rows:
        n = (r["Net"] or "").strip()
        a = (r["Node A"] or "").strip()
        b = (r["Node B"] or "").strip()
        if not n:
            continue
        lst = nets.setdefault(n, [])
        for x in (a, b):
            if x and x not in lst:
                lst.append(x)
    return bom_rows, nets


def desig(node):
    return node.split("-")[0]


def drop_desigs(nets, drop, keep_nets=()):
    """从所有网络里摘掉 drop 里的位号"""
    out = collections.OrderedDict()
    for n, nodes in nets.items():
        if n in keep_nets:
            out[n] = list(nodes)
            continue
        f = [x for x in nodes if desig(x) not in drop]
        if not f:
            continue
        out[n] = f
    return out


def set_net(nets, name, nodes, note=None):
    nets[name] = list(dict.fromkeys(nodes))


def add_nodes(nets, name, nodes):
    lst = nets.setdefault(name, [])
    for x in nodes:
        if x not in lst:
            lst.append(x)


# ---------------------------------------------------------------- 写
def write_board(dst, tag, bom_rows, nets, bom_fields, notes=None):
    dst.mkdir(parents=True, exist_ok=True)
    notes = notes or {}
    # BOM
    with open(dst / ("%s-BOM.csv" % tag), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=bom_fields)
        w.writeheader()
        for r in bom_rows:
            w.writerow({k: r.get(k, "") for k in bom_fields})
    # 网表（链式：n0-n1, n1-n2 ...；单节点 → Node B 留空）
    with open(dst / ("%s-网表.csv" % tag), "w", newline="", encoding="utf-8-sig") as fh:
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


# ---------------------------------------------------------------- 门禁
def gates(tag, bom_rows, nets, strict_btb=False):
    res = []
    # G1 一个节点不能出现在两个网络
    seen = {}
    dup = []
    for n, nodes in nets.items():
        for x in nodes:
            if x in seen and seen[x] != n:
                dup.append((x, seen[x], n))
            seen[x] = n
    res.append(("G1 节点唯一", "通过" if not dup else "失败 %s" % dup[:5]))
    # G2 单节点网络必须叫 NC_*
    solo = [n for n, v in nets.items() if len(v) == 1 and not n.startswith("NC_")]
    res.append(("G2 无裸单节点网络", "通过" if not solo else "失败 %s" % solo[:8]))
    # G3 位号一致性
    bdes = {r["Designator"] for r in bom_rows}
    ndes = {desig(x) for nodes in nets.values() for x in nodes}
    miss_bom = sorted(ndes - bdes)
    orphan = sorted(d for d in (bdes - ndes) if d not in ("ANT1", "ANT2"))  # 外购件不在网表内，属正常
    res.append(("G3 网表位号都在 BOM", "通过" if not miss_bom else "失败 缺 %s" % miss_bom[:8]))
    res.append(("G3b BOM 位号都被用到", "通过" if not orphan else "孤立 %s" % orphan[:12]))
    # G4 节点格式
    bad = [x for nodes in nets.values() for x in nodes if not re.match(r"^[A-Za-z_]+[0-9]+-.+$", x)]
    res.append(("G4 节点格式合法", "通过" if not bad else "失败 %s" % bad[:5]))
    log("  [门禁 %s]" % tag)
    for k, v in res:
        log("    %-22s %s" % (k, v))
    return all(v.startswith("通过") or v.startswith("孤立") for _, v in res)


# ---------------------------------------------------------------- 新器件表
NEW_CARRIER = [
    # Designator, Part_Number, Value_Spec, Package, Qty, Mount, Notes
    ("U12", "BQ25606RGET", "3A NVDC 开关充电+路径管理(无I2C)", "VQFN-24 (4x4)", "1", "SMT",
     "ILIM 316R=1.5A输入限流; ICHG 453R=1.5A充电; VSET悬空=4.208V; TS 10k/10k假温敏; CE=GND常开; OTG=GND禁; D+/D-悬空"),
    ("L2", "1uH", "1uH >=3A 屏蔽电感", "2520 (1008)", "1", "SMT", "BQ25606 SW→SYS 功率电感(手册 1~2.2uH)"),
    ("C40", "0.047uF", "47nF 50V X7R", "0402", "1", "SMT", "BTST↔SW 自举电容(手册 0.047uF)"),
    ("C41", "4.7uF", "4.7uF 10V X5R", "0603", "1", "SMT", "REGN 电容(手册 4.7uF 紧贴)"),
    ("C42", "10uF", "10uF 16V X5R", "0603", "1", "SMT", "PMID 电容(手册 >=10uF)"),
    ("C43", "10uF", "10uF 16V X5R", "0603", "1", "SMT", "SYS(VSYS) 电容 1"),
    ("C44", "10uF", "10uF 16V X5R", "0603", "1", "SMT", "SYS(VSYS) 电容 2 (SYS 共 10~20uF)"),
    ("C45", "10uF", "10uF 16V X5R", "0603", "1", "SMT", "BAT 电容(手册 10uF 紧贴)"),
    ("C46", "33pF", "33pF 50V C0G", "0402", "1", "SMT", "VSYS 射频退耦(紧靠 Air780E 42/43)"),
    ("C47", "10pF", "10pF 50V C0G", "0402", "1", "SMT", "VSYS 射频退耦(紧靠 Air780E 42/43)"),
    ("R30", "10K", "10K 1%", "0402", "1", "SMT", "BQ25606 PG# 上拉到 3V3"),
    ("R31", "316R", "316R 1%", "0402", "1", "SMT", "ILIM: IINDPM=478/316=1.51A"),
    ("R32", "453R", "453R 1%", "0402", "1", "SMT", "ICHG: 677/453=1.49A"),
    ("R33", "10K", "10K 1%", "0402", "1", "SMT", "TS 分压上(REGN→TS)"),
    ("R34", "10K", "10K 1%", "0402", "1", "SMT", "TS 分压下(TS→GND)"),
    ("R36", "0R", "0R 1%", "0402", "1", "SMT", "Air780E USB_DP 串阻(救砖可断)"),
    ("R37", "0R", "0R 1%", "0402", "1", "SMT", "Air780E USB_DM 串阻(救砖可断)"),
    ("TP9", "TESTPAD", "测试点", "PAD", "1", "SMT", "4G USB_DP 测试点(救砖)"),
    ("TP10", "TESTPAD", "测试点", "PAD", "1", "SMT", "4G USB_DM 测试点(救砖)"),
    ("U13", "ESD5304D", "4通道 MIPI ESD(5V,0.3pF)", "DFN2510-10", "1", "SMT", "CSI 座 J5 旁(先留焊盘)"),
    ("U14", "ESD5304D", "4通道 MIPI ESD(5V,0.3pF)", "DFN2510-10", "1", "SMT", "DSI 座 J7 旁(先留焊盘)"),
]

CORE_BOM_PATCH = {
    "U3": ("W25Q128JVSIQ", "16MB 3.3V NOR Flash", "SOIC-8 (208mil)",
           "v3 改 16MB(原 W25Q256JVFIQ 实为 SOIC-16 300mil)；立创 C97521"),
    "U2": ("TLV62569DBVR", "2A Buck 3.3V->1.2V", "SOT-23-5",
           "v3 改白名单原型号(原 DDCR 是 SOT-563 6脚)；立创 C141836"),
    "L1": ("2.2uH", "2.2uH 1.9A/2.6A sat 屏蔽电感", "2520 (1008)",
           "v3 接受 1.9A(原要求>=2A)；立创 C5125972"),
    "SW1": ("TS-1187A", "轻触开关 5.1x5.1mm 高2.5mm", "SMD 5.1x5.1mm",
            "v3 修正封装尺寸(原误写 3x4mm)；立创 C318887"),
    "SW2": ("TS-1187A", "轻触开关 5.1x5.1mm 高2.5mm", "SMD 5.1x5.1mm",
            "v3 修正封装尺寸(原误写 3x4mm)；立创 C318887"),
}


def main():
    # ============================================================ 核心板 v3
    cbom, cnets = read_board("核心板")
    for r in cbom:
        if r["Designator"] in CORE_BOM_PATCH:
            pn, vs, pkg, note = CORE_BOM_PATCH[r["Designator"]]
            r["Part_Number"], r["Value_Spec"], r["Package"], r["Notes"] = pn, vs, pkg, note
    log("== 核心板 v3：仅 BOM 4 处改型（U3/U2/L1/SW1-2），网表不动")
    gates("核心板", cbom, cnets)

    # ============================================================ 底板 v3（完整）
    bbom, bnets = read_board("底板")
    REMOVE = {"U2", "U3", "U4", "R22", "R23", "R26", "C31", "R11"}  # TP4056 / DW01A / 8205A / PROG电阻 / 相关阻容
    bn = drop_desigs(bnets, REMOVE)
    for n in ("BAT_NEG", "DW01_VCC", "DW01_CS", "DW01_OD", "DW01_OC", "4G_VBUS"):
        bn.pop(n, None)
    log("== 底板 v3：删 %s（TP4056/DW01A/8205A/相关件 + BAT_NEG/4G_VBUS 网络）" % sorted(REMOVE))

    # —— VSYS / VBAT 拆分
    vsys_nodes = ["U12-15", "U12-16", "L2-2", "U1-42", "U1-43", "U5-VIN", "U5-EN", "U5-PSSYNC",
                  "R25-1", "C4-1", "C5-1", "C6-1", "C18-1", "C20-1", "C21-1",
                  "C43-1", "C44-1", "C46-1", "C47-1", "TP1-1"]
    set_net(bn, "VSYS", vsys_nodes, "v3: 充电IC SYS 输出 = 系统供电(Air780E 42/43 + TPS63020 + 470uF)")
    set_net(bn, "VBAT", ["BT1-1", "U12-13", "U12-14", "R12-1", "C45-1"],
            "v3: 只留电池座 + 充电IC BAT 脚 + 电量检测")
    # —— BQ25606 外围
    set_net(bn, "SW_BQ", ["U12-19", "U12-20", "L2-1", "C40-2"], "BQ25606 SW 开关节点")
    set_net(bn, "BTST", ["U12-21", "C40-1"], "BQ25606 自举")
    set_net(bn, "REGN", ["U12-22", "C41-1", "R33-1"], "BQ25606 REGN 内部 LDO")
    set_net(bn, "PMID", ["U12-23", "C42-1"], "BQ25606 PMID")
    set_net(bn, "TS_N", ["U12-11", "R33-2", "R34-1"], "BQ25606 温度检测(假温敏 10k/10k)")
    set_net(bn, "ILIM_N", ["U12-8", "R31-1"], "BQ25606 输入限流 1.5A")
    set_net(bn, "ICHG_N", ["U12-10", "R32-1"], "BQ25606 充电电流 1.5A")
    set_net(bn, "PG_N", ["U12-7", "R30-1"], "BQ25606 电源好(上拉 3V3)")
    # —— VBUS_5V 加 BQ25606；GND 补各脚；CHG_STAT 换脚
    add_nodes(bn, "VBUS_5V", ["U12-1", "U12-24"])
    add_nodes(bn, "3V3", ["R30-2"])
    add_nodes(bn, "CHG_STAT", ["U12-5"])
    add_nodes(bn, "GND", ["U12-17", "U12-18", "U12-6", "U12-9", "U12-25", "BT1-2",
                          "R31-2", "R32-2", "R34-2", "C41-2", "C42-2", "C43-2", "C44-2",
                          "C45-2", "C46-2", "C47-2", "U13-3", "U13-8", "U14-3", "U14-8"])
    # —— 4G USB 救砖：串 0R + 测试点（测试点在模块侧）
    set_net(bn, "4G_USB_DP", ["U1-59", "R36-1", "TP9-1"], "v3: Air780E USB_DP（串 R36 后进 BTB，TP9 救砖）")
    set_net(bn, "4G_USB_DM", ["U1-60", "R37-1", "TP10-1"], "v3: Air780E USB_DM（串 R37 后进 BTB，TP10 救砖）")
    set_net(bn, "USB_HS_P", ["R36-2", "J1-21"], "")
    set_net(bn, "USB_HS_N", ["R37-2", "J1-20"], "")
    # —— MIPI ESD
    add_nodes(bn, "CSI_D0P", ["U13-1"])
    add_nodes(bn, "CSI_D0N", ["U13-2"])
    add_nodes(bn, "CSI_CLKP", ["U13-4"])
    add_nodes(bn, "CSI_CLKN", ["U13-5"])
    add_nodes(bn, "DSI_D0P", ["U14-1"])
    add_nodes(bn, "DSI_D0N", ["U14-2"])
    add_nodes(bn, "DSI_CLKP", ["U14-4"])
    add_nodes(bn, "DSI_CLKN", ["U14-5"])
    # —— BOM：删 + 加
    bbom_v3 = [r for r in bbom if r["Designator"] not in REMOVE]
    for row in NEW_CARRIER:
        bbom_v3.append({"No": "", "Designator": row[0], "Part_Number": row[1], "Value_Spec": row[2],
                        "Package": row[3], "Qty": row[4], "Mount": row[5], "Notes": row[6]})
    gates("底板-v3完整", bbom_v3, bn)

    # 清理：单节点非 NC 网络（应为 0）
    for tag, nets in (("核心板", cnets), ("底板-v3完整", bn)):
        dead = [n for n, v in nets.items() if len(v) < 2 and not n.startswith("NC_")]
        if dead:
            log("  ⚠️ %s 单节点非NC网络(需人工看): %s" % (tag, dead))

    # ============================================================ 底板 v1 精简（方案 B）
    CUT = {"U6", "U7", "U8", "J4", "J5", "J6", "J7", "R6", "R7", "R10", "R29", "U13", "U14", "J9",
           "C1", "C13", "C14", "C15", "C16", "C19"}   # 后 6 颗是 LCD 各电源轨的本地电容，随 J6 一起去掉
    v1 = drop_desigs(bn, CUT)
    DROP_PREFIX = ("CSI_", "DSI_", "LCD_", "CAM_", "KEY_", "I2S_", "AUDIO_")
    KEEP_NETS = ("KEY_ON",)          # 电源键 SW1 必须保留（名字虽以 KEY_ 开头）
    v1 = collections.OrderedDict(
        (n, v) for n, v in v1.items()
        if (not n.startswith(DROP_PREFIX)) or n in KEEP_NETS)
    # 3V3 拆出 3V3_BTB，中间放 0Ω 隔离跳线 R38（上电先断开单测电源树）
    btb3 = [x for x in v1["3V3"] if desig(x) in ("J1", "J2")]
    rest = [x for x in v1["3V3"] if x not in btb3]
    set_net(v1, "3V3", rest + ["R38-1"], "v3-v1: TPS63020 3V3 输出（与 BTB 间由 R38 0Ω 隔离跳线连接）")
    set_net(v1, "3V3_BTB", btb3 + ["R38-2"], "v3-v1: 只到 BTB 的 3V3（断开 R38 可单测底板电源树）")
    v1bom = [r for r in bbom_v3 if r["Designator"] not in CUT]
    v1bom.append({"No": "", "Designator": "R38", "Part_Number": "0R", "Value_Spec": "0R 1% 隔离跳线",
                  "Package": "0603", "Qty": "1", "Mount": "SMT",
                  "Notes": "3V3↔3V3_BTB 隔离跳线：单测底板电源树时先不贴"})
    log("== 底板 v1 精简版（方案 B）：再删 %s + MIPI/LCD/键扫/音频 全部网络（保留 KEY_ON 电源键）" % sorted(CUT))
    gates("底板-v1精简", v1bom, v1)
    # G5：v1 里每个位号的引脚数不能少于完整版（除被删器件）
    def pinmap(nets):
        m = collections.defaultdict(set)
        for nodes in nets.values():
            for x in nodes:
                d, _, p = x.partition("-")
                m[d].add(p)
        return m
    pm_full, pm_v1 = pinmap(bn), pinmap(v1)
    reduced = {d: (sorted(pm_full[d]), sorted(pm_v1.get(d, set())))
               for d in pm_v1 if len(pm_v1[d]) < len(pm_full.get(d, set())) and d not in ("J1", "J2")}
    btb_used = {x for n in v1.values() for x in n if desig(x) in ("J1", "J2")}
    log("    BTB 用量（v1）       %d / 100 针已用，空 %d 针（本版故意不接外设）" % (len(btb_used), 100 - len(btb_used)))
    log("    G5 v1 引脚数未缩水    " + ("通过" if not reduced else "⚠️ 需看 %s" % reduced))
    for d, (a, b) in reduced.items():
        log("      - %s: 完整版 %s → v1 %s" % (d, ",".join(a), ",".join(b)))

    # ============================================================ 落盘
    DST.mkdir(exist_ok=True)
    cbom_fields = list(cbom[0].keys())
    bbom_fields = list(bbom[0].keys())
    write_board(DST, "核心板-终稿-v3", cbom, cnets, cbom_fields)
    write_board(DST, "底板-终稿-v3", bbom_v3, bn, bbom_fields)
    write_board(DST, "底板-精简v1", v1bom, v1, bbom_fields)

    def stat(tag, bom, nets):
        log("  %-14s 器件 %3d / 网络 %3d / 节点 %4d" %
            (tag, len(bom), len(nets), sum(len(v) for v in nets.values())))

    log("== 统计")
    stat("核心板 v3", cbom, cnets)
    stat("底板 v3 完整", bbom_v3, bn)
    stat("底板 v1 精简", v1bom, v1)
    (DST / "变更日志.md").write_text("# 数据终稿-v3 生成日志\n\n```\n" + "\n".join(LOG) + "\n```\n", encoding="utf-8")
    log("已写出到 %s" % DST)


if __name__ == "__main__":
    main()
