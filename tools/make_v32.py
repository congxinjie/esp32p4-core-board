#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.1 → v3.2 全量补丁生成器

包含：
  1) 第二轮评审硬伤修复 (H1~H8 + C4 升级 2×220uF/10V + R43 0805 隔离跳线)
  2) 电路与调板优化 (O1~O8)：
     - O1 核心板: ESP32-C6 SDIO 上拉 R8~R12 归一化为 10K；C6_SDIO_CLK 串 22R 阻尼电阻 R19
     - O2 双板 BTB2: 启用 J2-48 接 KEY_RST(TCA8418 硬件复位 ↔ U1-3/LP-GPIO3)；
                     启用 J2-47 接 4G_RI(↔ U1-2/LP-GPIO2，底板默认挂 TP16，核对 air780e_hw.pdf 后
                     可传 --air780e-ri-pin <脚号> 自动接入 Air780E)
     - O3 核心板: 补 1.5mm GND 调板焊盘 TP10
     - O4 底板: U5(TPS63020) PS/SYNC 改为 0R 二选一跳线(R45→GND 默认省电 PFM, R46→VSYS DNP 强制 PWM)
     - O5 底板: U9(TPS22918) Pin4(CT) 对地加 1nF 软启动电容 C57，压低 3V3_PERIPH 开启浪涌
     - O6 底板: SIM 三线(DATA/CLK/RST) 串 22R(R47~R49) + 卡座侧并 33pF 射频退耦(C58~C60)
     - O7 底板: LED2 改黄色 0603(Vf≈2.0V，3.3V/470R 下约 2.8mA，与红灯 LED1 区分)
     - O8 底板: 补 3 个 1.5mm GND 调试焊盘(TP13 电源区 / TP14 4G区 / TP15 外设区)

用法:
    python3 tools/make_v32.py
    python3 tools/make_v32.py --src 数据终稿-v3.1 --dst 数据终稿-v3.2
    # 核对 air780e_hw.pdf 确认 MAIN_RI 脚号后（例如 XX）直接连入 Air780E:
    python3 tools/make_v32.py --air780e-ri-pin XX
"""
import argparse
import collections
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_bom(path: Path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader), list(reader.fieldnames or [])


def read_nets(path: Path):
    nets = collections.OrderedDict()
    notes = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            n = (r.get("Net") or "").strip()
            if not n:
                continue
            nt = (r.get("Note") or "").strip()
            if nt and n not in notes:
                notes[n] = nt
            lst = nets.setdefault(n, [])
            for col in ("Node A", "Node B"):
                v = (r.get(col) or "").strip()
                if v and v not in lst:
                    lst.append(v)
    return nets, notes


def write_bom(path: Path, rows, fieldnames):
    has_no = "No" in fieldnames
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for idx, r in enumerate(rows, 1):
            row = {k: r.get(k, "") for k in fieldnames}
            if has_no:
                row["No"] = str(idx)
            w.writerow(row)


def write_nets(path: Path, nets, notes):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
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


def add_nodes(nets, net_name, new_nodes):
    lst = nets.setdefault(net_name, [])
    for x in new_nodes:
        if x not in lst:
            lst.append(x)


def remove_nodes(nets, net_name, drop_nodes):
    if net_name not in nets:
        return
    drop_set = set(drop_nodes)
    nets[net_name] = [x for x in nets[net_name] if x not in drop_set]
    if not nets[net_name]:
        del nets[net_name]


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
    bdes = {r["Designator"].strip() for r in bom_rows}
    ndes = {x.split("-", 1)[0] for nodes in nets.values() for x in nodes}
    miss_bom = sorted(ndes - bdes)
    orphan = sorted(d for d in (bdes - ndes) if d not in ("ANT1", "ANT2"))
    bad = [x for nodes in nets.values() for x in nodes if not re.match(r"^[A-Za-z_]+[0-9]+-.+$", x)]

    checks = [
        ("G1 节点唯一", not dup, dup[:5]),
        ("G2 无裸单节点网络", not solo, solo[:6]),
        ("G3 网表位号都在BOM", not miss_bom, miss_bom[:6]),
        ("G3b BOM无孤立件", not orphan, orphan[:6]),
        ("G4 节点格式合法", not bad, bad[:5]),
    ]
    print(f"  [门禁 {tag}]")
    for name, ok, detail in checks:
        print(f"    {name:<18s} {'通过' if ok else f'失败 {detail}'}")
    return all(ok for _, ok, _ in checks)


def patch_core(cbom, cnets, cnotes, logs):
    """核心板 v3.1 -> v3.2 补丁（H7/H8 + O1/O2/O3）"""
    by_des = {r["Designator"].strip(): r for r in cbom}

    def add_core_item(des, pn, spec, pkg, qty, mount, notes):
        if des in by_des:
            raise ValueError(f"核心板 BOM 位号已存在: {des}")
        row = {
            "Designator": des,
            "Part_Number": pn,
            "Value_Spec": spec,
            "Package": pkg,
            "Qty": qty,
            "Mount": mount,
            "Notes": notes,
        }
        cbom.append(row)
        by_des[des] = row

    # H7: C31 从 1uF 降为 0.1uF，避免 U1-63 软件拉低复位 C6 时瞬态大电流冲击 GPIO
    c31 = by_des["C31"]
    c31["Part_Number"] = "0.1uF"
    c31["Value_Spec"] = "0.1uF 16V X5R"
    c31["Package"] = "0402"
    c31["Notes"] = "C6_CHIP_PU 复位延时电容(v3.2 从 1uF 降为 0.1uF 防 U1-63 拉低浪涌)"
    logs.append("核心板 H7: C31 1uF → 0.1uF 16V X5R (0402)")

    # H8: 锁死 v3.x 必贴/DNP/PAD 属性，防止上游脚本回退覆盖
    for d in ("R1", "R2", "C37"):
        by_des[d]["Mount"] = "SMT"
    by_des["R18"]["Mount"] = "DNP"
    for d, r in by_des.items():
        if d.startswith("TP"):
            r["Mount"] = "PAD"
    logs.append("核心板 H8: 显式锁死 R1/R2/C37=SMT、R18=DNP、TP1~TP9=PAD")

    # O1a: ESP32-C6 SDIO 上拉 R8~R12 (及 R18 DNP) 从 51K 归一化为 10K
    for d in ("R8", "R9", "R10", "R11", "R12", "R18"):
        by_des[d]["Part_Number"] = "10K"
        by_des[d]["Value_Spec"] = "10K 1%"
        if d != "R18":
            by_des[d]["Notes"] += " (v3.2 51K→10K 提升上升沿并归一化 BOM)"
    # O1b: C6_SDIO_CLK 靠近 P4(U1-84) 串 22R 阻尼电阻 R19
    remove_nodes(cnets, "C6_SDIO_CLK", ["U1-84"])
    cnets["C6_SDIO_CLK_SRC"] = ["U1-84", "R19-1"]
    cnotes["C6_SDIO_CLK_SRC"] = "v3.2(O1): P4 侧 SDIO_CLK 出口(紧靠 U1-84 经 R19 阻尼)"
    add_nodes(cnets, "C6_SDIO_CLK", ["R19-2"])
    add_core_item(
        "R19", "22R", "22R 1%", "0402", "1", "SMT",
        "v3.2(O1) C6_SDIO_CLK 串联阻尼电阻(紧靠 U1-84 防 40MHz 时钟振铃，可换 0R)"
    )
    logs.append("核心板 O1: R8~R12/R18 51K→10K 归一化；新增 R19(22R 0402) 串联在 C6_SDIO_CLK")

    # O2: 启用 BTB2 闲置针 J2-47 (4G_RI ↔ LP-GPIO2) 与 J2-48 (KEY_RST ↔ LP-GPIO3)
    cnets.pop("NC_J2_47", None)
    cnets.pop("NC_J2_48", None)
    cnets["4G_RI"] = ["U1-2", "J2-47"]
    cnotes["4G_RI"] = "v3.2(O2): 4G RI 深度休眠唤醒输入(接 P4 LP-GPIO2/U1-2)"
    cnets["KEY_RST"] = ["U1-3", "J2-48"]
    cnotes["KEY_RST"] = "v3.2(O2): TCA8418 键盘芯片硬件复位控制(接 P4 LP-GPIO3/U1-3)"
    logs.append("核心板 O2: 启用 J2-47→4G_RI(U1-2/LP-GPIO2)、J2-48→KEY_RST(U1-3/LP-GPIO3)")

    # O3: 补 1.5mm GND 调板焊盘 TP10
    add_core_item(
        "TP10", "TESTPAD", "1.5mm 焊盘", "PAD", "1", "PAD",
        "v3.2(O3) 核心板主 GND 调板/示波器地夹焊盘(配 TP1 3V3 可独立供电测试)"
    )
    add_nodes(cnets, "GND", ["TP10-1"])
    logs.append("核心板 O3: 新增 1.5mm GND 调板焊盘 TP10")

    return cbom, cnets, cnotes


def patch_carrier(bbom, bnets, bnotes, logs, air780e_ri_pin=None):
    """底板 v3.1 -> v3.2 补丁（H1~H8 + C4/R43 + O2/O4~O8）"""
    by_des = {r["Designator"].strip(): r for r in bbom}

    def add_bom_item(des, pn, spec, pkg, qty, mount, notes):
        if des in by_des:
            raise ValueError(f"底板 BOM 位号已存在: {des}")
        row = {
            "No": "",
            "Designator": des,
            "Part_Number": pn,
            "Value_Spec": spec,
            "Package": pkg,
            "Qty": qty,
            "Mount": mount,
            "Notes": notes,
        }
        bbom.append(row)
        by_des[des] = row

    # 1. H1(修正): R31 316R → 261R(1.83A)；**D+/D- 保持悬空，不短接**
    #    依据 bq25606 datasheet Table 9-2 + 8.5 节：D+/D- 无有效 BC1.2 特征 → 判 unknown 适配器
    #    → IINDPM 由 ILIM 电阻决定（K_ILIM=478A·Ω，261Ω→1.83A）；若短接成 DCP 则固定 2.4A、R31 失效。
    by_des["R31"]["Part_Number"] = "261R"
    by_des["R31"]["Value_Spec"] = "261R 1%"
    by_des["R31"]["Notes"] = "ILIM: IINDPM=478/261=1.83A (v3.2 适配 5V/2A 充电头)"
    by_des["U12"]["Notes"] = (
        "ILIM 261R=1.83A输入限流; ICHG 453R=1.49A充电(小电池可换680R=1A); "
        "VSET悬空=4.208V; TS 10k/10k假温敏; CE=GND常开; OTG=GND禁; D+/D-悬空(unknown→ILIM限流；禁接USB_FS、禁短接DCP)"
    )
    logs.append("底板 H1(修正): R31 316R(1.51A) → 261R(1.83A)；D+/D- 保持悬空（短接成 DCP 会固定 2.4A 使 ILIM 失效）")

    # 2. H2: 4G 天线 π 型匹配拓扑修正（C48 移至模块侧 ANT_4G）
    remove_nodes(bnets, "ANT_4G_MATCH", ["C48-1"])
    add_nodes(bnets, "ANT_4G", ["C48-1"])
    bnotes["ANT_4G"] = "v3.2(H2): 4G 天线 π 型匹配模块侧(U1-35 + C48对地 + R38-1)"
    bnotes["ANT_4G_MATCH"] = "v3.2(H2): 4G 天线 π 型匹配座子侧(R38-2 + C49对地 + J10-1)"
    by_des["C48"]["Notes"] = "v3.2(H2) 4G 天线 π 型匹配模块侧对地焊盘(ANT_4G)"
    by_des["C49"]["Notes"] = "v3.2(H2) 4G 天线 π 型匹配天线座侧对地焊盘(ANT_4G_MATCH)"
    logs.append("底板 H2: C48-1 从 ANT_4G_MATCH 移回 ANT_4G，形成真 π 型匹配(C48-R38-C49)")

    # 3. H3: NANO-SIM J3 明确 ISO7816 C1/C2/C3/C5/C7 映射注释
    by_des["J3"]["Notes"] = (
        "4G SIM1 卡槽(v3.2明确映射: 1->C1/VCC, 2->C2/RST, 3->C3/CLK, 5->C5/GND, 7->C7/IO; 外壳脚接GND)"
    )
    logs.append("底板 H3: 更新 J3 备注明确 7→C7(SIM_DATA)，防误映射成 C6/外壳脚")

    # 4. H4: U8(NS4150B) CTRL 通过 R44(0R, DNP) 接入 SPARE_GPIO0
    add_bom_item(
        "R44", "0R", "0R 1%", "0402", "1", "DNP",
        "v3.2(H4) SPARE_GPIO0→AUDIO_CTRL 选通电阻(贴音频时上件，实现软件控功放使能)"
    )
    add_nodes(bnets, "SPARE_GPIO0", ["R44-1"])
    add_nodes(bnets, "AUDIO_CTRL", ["R44-2"])
    bnotes["AUDIO_CTRL"] = "v3.2(H4): 经 R44(DNP) 接 SPARE_GPIO0 控使能，R39 10K 默认下拉静音防 POP"
    logs.append("底板 H4: 新增 R44(0R DNP) 桥接 SPARE_GPIO0 ↔ AUDIO_CTRL，解决 U8 贴片后永久静音")

    # 5. H5: 拆分跨接口 ESD U15 → U15 专护 CSI_D1(J5旁)，新增 U16 专护 DSI_D1(J7旁)
    remove_nodes(bnets, "DSI_D1P", ["U15-4"])
    remove_nodes(bnets, "DSI_D1N", ["U15-5"])
    by_des["U15"]["Notes"] = "v3.2(H5) CSI 座 J5 旁专护 CSI_D1(1/2脚，不跨座混接 DSI；预留焊盘 DNP)"
    add_bom_item(
        "U16", "ESD5304D", "4通道 MIPI ESD(5V,0.3pF)", "DFN2510-10", "1", "DNP",
        "v3.2(H5) DSI 座 J7 旁专护 DSI_D1(1/2脚，从原 U15 拆出；预留焊盘 DNP；立创 C5350875)"
    )
    add_nodes(bnets, "DSI_D1P", ["U16-1"])
    add_nodes(bnets, "DSI_D1N", ["U16-2"])
    add_nodes(bnets, "GND", ["U16-3", "U16-8"])
    logs.append("底板 H5: 拆分 U15；U15 专护 CSI_D1(J5旁)，新增 U16(ESD5304D DNP) 专护 DSI_D1(J7旁)")

    # 6. C4 升级为 2×220uF 10V Case-D (C444818)
    by_des["C4"]["Part_Number"] = "220uF"
    by_des["C4"]["Value_Spec"] = "220uF 10V 聚合物钽电容(低ESR)"
    by_des["C4"]["Notes"] = "VSYS/4G 脉冲储能电容1(v3.2 与 C56 并联=440uF/10V/ESR~20mΩ；立创 C444818)"
    add_bom_item(
        "C56", "220uF", "220uF 10V 聚合物钽电容(低ESR)", "Case-D (7343)", "1", "SMT",
        "VSYS/4G 脉冲储能电容2(v3.2 与 C4 并联=440uF/10V/ESR~20mΩ；立创 C444818)"
    )
    add_nodes(bnets, "VSYS", ["C56-1"])
    add_nodes(bnets, "GND", ["C56-2"])
    logs.append("底板 C4: 470uF/10V(缺货) → 2×220uF/10V Case-D (C4 + 新增 C56，立创 C444818)")

    # 7. H8a: 修正 R20 Part_Number 字段冲突 (1K -> 470R)
    by_des["R20"]["Part_Number"] = "470R"
    by_des["R20"]["Value_Spec"] = "470R 1%"
    logs.append("底板 H8: 修正 R20 Part_Number 1K → 470R (对齐 Value_Spec 与 C881342)")

    # 8. H8b: PG_N 补测试点 TP12
    add_bom_item(
        "TP12", "TESTPAD", "1.0mm 焊盘", "PAD", "1", "PAD",
        "v3.2(H8) BQ25606 PG# 电源好测试点"
    )
    add_nodes(bnets, "PG_N", ["TP12-1"])
    logs.append("底板 H8: 新增 TP12(PAD) 挂入 PG_N，消除无观测端点的死胡同网络")

    # 9. R43: 0805 0R 隔离跳线（3V3_REG ↔ 3V3）
    reg_nodes = ["U5-VOUT", "R1-1", "C22-1", "C23-1", "C24-1", "TP2-1"]
    missing_reg = [x for x in reg_nodes if x not in bnets.get("3V3", [])]
    if missing_reg:
        raise RuntimeError(f"拆出 3V3_REG 时未在 3V3 中找到节点: {missing_reg}")
    remove_nodes(bnets, "3V3", reg_nodes)
    bnets["3V3_REG"] = reg_nodes + ["R43-1"]
    bnotes["3V3_REG"] = "v3.2: TPS63020 输出侧(断开 R43 可空载单测 3.30V)"
    add_nodes(bnets, "3V3", ["R43-2"])
    add_bom_item(
        "R43", "0R", "0R 1% 隔离跳线(>=2A)", "0805", "1", "SMT",
        "v3.2 3V3_REG↔3V3 电源隔离跳线(0805过流余量足；首版调试可先不贴单测底板电源树)"
    )
    logs.append("底板 R43: 新增 0805 0R 隔离跳线，拆出 3V3_REG ↔ 3V3")

    # 10. O4: U5(TPS63020) PS/SYNC 改为 0R 二选一跳线（默认 R45→GND 省电 PFM；备选 R46→VSYS 强制 PWM）
    remove_nodes(bnets, "VSYS", ["U5-PSSYNC"])
    bnets["TPS_PSSYNC"] = ["U5-PSSYNC", "R45-1", "R46-1"]
    bnotes["TPS_PSSYNC"] = "v3.2(O4): TPS63020 模式选择(默认 R45=0R→GND 省电 PFM；R46=DNP→VSYS 强制 PWM)"
    add_nodes(bnets, "GND", ["R45-2"])
    add_nodes(bnets, "VSYS", ["R46-2"])
    add_bom_item(
        "R45", "0R", "0R 1%", "0402", "1", "SMT",
        "v3.2(O4) TPS63020 PS/SYNC 下拉到 GND(默认省电 PFM 模式，降低待机静耗；立创 C325377)"
    )
    add_bom_item(
        "R46", "0R", "0R 1%", "0402", "1", "DNP",
        "v3.2(O4) TPS63020 PS/SYNC 上拉到 VSYS(强制 PWM 备选位，与 R45 二选一)"
    )
    logs.append("底板 O4: TPS63020 PS/SYNC 拆出 TPS_PSSYNC，默认 R45(0R SMT→GND 省电)，R46(0R DNP→VSYS 强制 PWM)")

    # 11. O5: U9(TPS22918) Pin4(CT) 补 1nF 软启动电容 C57
    bnets["TPS22918_CT"] = ["U9-4", "C57-1"]
    bnotes["TPS22918_CT"] = "v3.2(O5): TPS22918 软启动斜率控制(1nF→上升时间 ~1.3ms，抑制 3V3_PERIPH 开启浪涌)"
    add_nodes(bnets, "GND", ["C57-2"])
    add_bom_item(
        "C57", "1nF", "1nF 50V X7R", "0402", "1", "SMT",
        "v3.2(O5) TPS22918 Pin4(CT) 软启动电容(压低 21uF+ 外设负载开启浪涌至 ~50mA)"
    )
    logs.append("底板 O5: 新增 C57(1nF 0402) 接 U9-4(TPS22918 CT) 对地，软启动防 3V3 塌陷")

    # 12. O6: SIM 三线串 22R 电阻(R47~R49) + 卡座侧并 33pF 射频退耦(C58~C60)
    sim_specs = [
        ("SIM_DATA", "SIM_DATA_MOD", "U1-11", "R47", "C58"),
        ("SIM_CLK",  "SIM_CLK_MOD",  "U1-13", "R48", "C59"),
        ("SIM_RST",  "SIM_RST_MOD",  "U1-12", "R49", "C60"),
    ]
    for net_slot, net_mod, mod_node, r_des, c_des in sim_specs:
        remove_nodes(bnets, net_slot, [mod_node])
        bnets[net_mod] = [mod_node, f"{r_des}-1"]
        bnotes[net_mod] = f"v3.2(O6): Air780E 侧 {net_slot}，经 {r_des}(22R) 到 SIM 座"
        add_nodes(bnets, net_slot, [f"{r_des}-2", f"{c_des}-1"])
        add_nodes(bnets, "GND", [f"{c_des}-2"])
        add_bom_item(
            r_des, "22R", "22R 1%", "0402", "1", "SMT",
            f"v3.2(O6) {net_slot} 串联限流/阻尼电阻(防 ESD 脉冲与射频干扰)"
        )
        add_bom_item(
            c_des, "33pF", "33pF 50V C0G", "0402", "1", "SMT",
            f"v3.2(O6) {net_slot} 卡座侧射频退耦电容(紧贴 J3 防 4G 发射掉卡；复用 C46 料号 C382724)"
        )
    logs.append("底板 O6: SIM_DATA/CLK/RST 串 R47~R49(22R) + 卡座侧并 C58~C60(33pF C0G)")

    # 13. O7: LED2 改黄色 0603 (Vf≈2.0V，3.3V/470R 下约 2.8mA，避免蓝灯直推过暗)
    by_des["LED2"]["Part_Number"] = "LED-YELLOW-0603"
    by_des["LED2"]["Value_Spec"] = "黄色4G网络灯(Vf~2.0V)"
    by_des["LED2"]["Notes"] = "Air780E NET_STATUS 指示(v3.2 由蓝灯改黄灯，3.3V/470R 下约 2.8mA 且与红灯 LED1 区分)"
    logs.append("底板 O7: LED2 由蓝灯改 LED-YELLOW-0603 (Vf≈2.0V)，解决 3.3V 直推亮度不足")

    # 14. O8: 补 3 个 1.5mm GND 调试焊盘（电源区 / 4G区 / 外设区）
    for tp_des, area in (("TP13", "电源区"), ("TP14", "4G调试区"), ("TP15", "外设/音频区")):
        add_bom_item(
            tp_des, "TESTPAD", "1.5mm 焊盘", "PAD", "1", "PAD",
            f"v3.2(O8) 底板 GND 示波器地夹/飞线测试点({area})"
        )
        add_nodes(bnets, "GND", [f"{tp_des}-1"])
    logs.append("底板 O8: 新增 3 个 1.5mm GND 调板焊盘 TP13(电源区)/TP14(4G区)/TP15(外设区)")

    # 15. O2 底板侧: 启用 J2-48(KEY_RST) 与 J2-47(4G_RI)
    bnets.pop("NC_J2_48", None)
    add_nodes(bnets, "KEY_RST", ["J2-48"])
    bnotes["KEY_RST"] = "v3.2(O2): TCA8418 硬件复位，经 J2-48 连核心板 U1-3(LP-GPIO3)，R29 10K 上拉"

    bnets.pop("NC_J2_47", None)
    add_bom_item(
        "TP16", "TESTPAD", "1.0mm 焊盘", "PAD", "1", "PAD",
        "v3.2(O2) 4G_RI 唤醒信号测试/预留焊盘(核对 air780e_hw.pdf 后用 --air780e-ri-pin 接入 U1)"
    )
    ri_nodes = ["J2-47", "TP16-1"]
    if air780e_ri_pin:
        pin_str = str(air780e_ri_pin).strip()
        ri_node = f"U1-{pin_str}"
        used = {x for nodes in bnets.values() for x in nodes}
        if ri_node in used:
            raise ValueError(f"--air780e-ri-pin 指定的 {ri_node} 已被底板网表占用，请核对 air780e_hw.pdf！")
        ri_nodes.append(ri_node)
        bnotes["4G_RI"] = f"v3.2(O2): Air780E {ri_node}(MAIN_RI) → J2-47 → 核心板 LP-GPIO2 深度休眠唤醒"
        logs.append(f"底板 O2: 启用 J2-48→KEY_RST；启用 J2-47→4G_RI 并接入 Air780E {ri_node} + TP16")
    else:
        bnotes["4G_RI"] = "v3.2(O2): 已直通核心板 LP-GPIO2 并引出 TP16；待核对 air780e_hw.pdf 后传 --air780e-ri-pin 接 U1"
        logs.append("底板 O2: 启用 J2-48→KEY_RST；启用 J2-47→4G_RI(暂挂 TP16，未盲填未核实 Air780E 脚号)")

    bnets["4G_RI"] = ri_nodes

    return bbom, bnets, bnotes


def rebuild_btb_table(src_btb_path: Path, dst_btb_path: Path, cnets, bnets):
    old_tbl = {}
    if src_btb_path.exists():
        with open(src_btb_path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                old_tbl[(r["Connector"].strip(), r["Pin"].strip())] = r

    c_j1, c_j2 = btb_map(cnets, "J1"), btb_map(cnets, "J2")
    b_j1, b_j2 = btb_map(bnets, "J1"), btb_map(bnets, "J2")

    core_side = {
        n: (", ".join(x for x in nodes if not x.startswith(("J1-", "J2-")))[:50] or f"Core {n}")
        for n, nodes in cnets.items()
    }
    car_side = {
        n: (", ".join(x for x in nodes if not x.startswith(("J1-", "J2-")))[:50] or f"Carrier {n}")
        for n, nodes in bnets.items()
    }

    extra_meta = {
        "4G_RI":   ("LP_GPIO_In", "v3.2(O2) 4G RI 深度休眠唤醒(P4 U1-2/LP-GPIO2)"),
        "KEY_RST": ("GPIO_Out",   "v3.2(O2) TCA8418 键盘硬件复位(P4 U1-3/LP-GPIO3)"),
    }

    rows = []
    for conn, bmap, pref in (("BTB1", b_j1, "J1"), ("BTB2", b_j2, "J2")):
        for pin in range(1, 51):
            node = f"{pref}-{pin}"
            net = bmap.get(node, "")
            o = old_tbl.get((conn, str(pin)), {})
            if net in extra_meta:
                typ, note = extra_meta[net]
            else:
                typ = o.get("Type", "NC" if net.startswith("NC_") else "")
                note = o.get("Notes", "")
            rows.append({
                "Connector": conn,
                "Pin": str(pin),
                "Net": net,
                "Core Side Endpoint": core_side.get(net, ""),
                "Carrier Side Endpoint": car_side.get(net, ""),
                "Type": typ,
                "Notes": note,
            })
    with open(dst_btb_path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["Connector", "Pin", "Net", "Core Side Endpoint", "Carrier Side Endpoint", "Type", "Notes"],
        )
        w.writeheader()
        w.writerows(rows)

    same_j1 = len(c_j1) == 50 and len(b_j1) == 50 and all(c_j1.get(p) == b_j1.get(p) for p in b_j1)
    same_j2 = len(c_j2) == 50 and len(b_j2) == 50 and all(c_j2.get(p) == b_j2.get(p) for p in b_j2)
    return same_j1 and same_j2


def main():
    parser = argparse.ArgumentParser(description="从 v3.1 生成 v3.2 数据终稿（含 H1~H8 与 O1~O8 优化）")
    parser.add_argument("--src", type=Path, default=ROOT / "数据终稿-v3.1", help="v3.1 输入目录")
    parser.add_argument("--dst", type=Path, default=ROOT / "数据终稿-v3.2", help="v3.2 输出目录")
    parser.add_argument(
        "--air780e-ri-pin",
        type=str,
        default=None,
        help="核对 air780e_hw.pdf 后填入 Air780E MAIN_RI 物理脚号（如 20），自动接入 4G_RI 网络；不填则暂挂 TP16",
    )
    args = parser.parse_args()

    src, dst = args.src, args.dst
    dst.mkdir(parents=True, exist_ok=True)
    logs = []

    cbom, cbom_fields = read_bom(src / "核心板-终稿-v3.1-BOM.csv")
    cnets, cnotes = read_nets(src / "核心板-终稿-v3.1-网表.csv")
    bbom, bbom_fields = read_bom(src / "底板-终稿-v3.1-BOM.csv")
    bnets, bnotes = read_nets(src / "底板-终稿-v3.1-网表.csv")

    cbom, cnets, cnotes = patch_core(cbom, cnets, cnotes, logs)
    bbom, bnets, bnotes = patch_carrier(bbom, bnets, bnotes, logs, air780e_ri_pin=args.air780e_ri_pin)

    ok_core = gates("核心板 v3.2", cbom, cnets)
    ok_car = gates("底板 v3.2", bbom, bnets)
    ok_btb = rebuild_btb_table(
        src / "BTB-针脚定义表-终稿-v3.1.csv",
        dst / "BTB-针脚定义表-终稿-v3.2.csv",
        cnets,
        bnets,
    )
    print(f"  [跨板门禁] BTB1+BTB2 逐针一致(100/100): {'通过' if ok_btb else '失败'}")

    write_bom(dst / "核心板-终稿-v3.2-BOM.csv", cbom, cbom_fields)
    write_nets(dst / "核心板-终稿-v3.2-网表.csv", cnets, cnotes)
    write_bom(dst / "底板-终稿-v3.2-BOM.csv", bbom, bbom_fields)
    write_nets(dst / "底板-终稿-v3.2-网表.csv", bnets, bnotes)

    c_nodes = sum(len(v) for v in cnets.values())
    b_nodes = sum(len(v) for v in bnets.values())
    c_dnp = sum(1 for r in cbom if r.get("Mount", "").strip() == "DNP")
    b_dnp = sum(1 for r in bbom if r.get("Mount", "").strip() == "DNP")

    log_lines = [
        "# 数据终稿-v3.2 变更日志",
        "",
        "## 变更项",
        *[f"- {line}" for line in logs],
        "",
        "## 规模统计",
        f"- 核心板 v3.2：{len(cbom)} 器件（{c_dnp} DNP）/ {len(cnets)} 网络 / {c_nodes} 节点",
        f"- 底板 v3.2：{len(bbom)} 器件（{b_dnp} DNP）/ {len(bnets)} 网络 / {b_nodes} 节点",
        f"- 跨板 BTB 逐针一致：{'通过 (100/100)' if ok_btb else '失败'}",
    ]
    (dst / "变更日志-v3.2.md").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    print("\n== v3.2 生成完成 ==")
    print(f"  核心板 v3.2: {len(cbom)} 器件 ({c_dnp} DNP) / {len(cnets)} 网络 / {c_nodes} 节点")
    print(f"  底板   v3.2: {len(bbom)} 器件 ({b_dnp} DNP) / {len(bnets)} 网络 / {b_nodes} 节点")
    print(f"  输出目录   : {dst}")
    if not (ok_core and ok_car and ok_btb):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
