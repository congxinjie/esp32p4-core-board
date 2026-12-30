#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.1 → v3.2 补丁生成器（固化第二轮评审 H1~H8 修复 + C4 升级 + R43 隔离跳线）

用法:
    # 在仓库根目录或 tools/ 下运行（默认读 数据终稿-v3.1，写 数据终稿-v3.2）
    python3 tools/make_v32.py

    # 也可显式指定输入/输出目录
    python3 tools/make_v32.py --src 数据终稿-v3.1 --dst 数据终稿-v3.2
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
    # 若存在 No 列，重新顺序编号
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
    """核心板 v3.1 -> v3.2 补丁"""
    by_des = {r["Designator"].strip(): r for r in cbom}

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

    return cbom, cnets, cnotes


def patch_carrier(bbom, bnets, bnotes, logs):
    """底板 v3.1 -> v3.2 补丁"""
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

    # 1. H1(修正): R31 316R(1.51A) → 261R(1.83A)；**D+/D- 保持悬空**，不短接
    #    依据 bq25606 datasheet Table 9-2 与 8.5 节：D+/D- 无有效 BC1.2 特征 → 判为 unknown 适配器
    #    → IINDPM 由 ILIM 电阻决定（K_ILIM=478A·Ω，261Ω→1.83A）；若把 D+/D- 短接成 DCP，
    #    输入限流会固定成 2.4A，R31 反而失效（对一个 5V/2A 充电头偏激进）。
    by_des["R31"]["Part_Number"] = "261R"
    by_des["R31"]["Value_Spec"] = "261R 1%"
    by_des["R31"]["Notes"] = "ILIM: IINDPM=478/261=1.83A (适配 5V/2A 充电头；unknown 适配器时生效)"
    by_des["U12"]["Notes"] = (
        "ILIM 261R=1.83A输入限流; ICHG 453R=1.49A充电(小电池可换680R=1A); "
        "VSET悬空=4.208V; TS 10k/10k假温敏; CE=GND常开; OTG=GND禁; "
        "D+/D- 悬空(判 unknown→按 ILIM 限流；严禁接 USB_FS、也不要短接成 DCP)"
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

    # 4. H4: U8(NS4150B) CTRL 通过 R44(0R, DNP) 接入 SPARE_GPIO0，保留 R39 下拉防开机 POP 音
    add_bom_item(
        "R44", "0R", "0R 1%", "0402", "1", "DNP",
        "v3.2(H4) SPARE_GPIO0→AUDIO_CTRL 选通电阻(贴音频时上件，实现软件控功放使能)"
    )
    add_nodes(bnets, "SPARE_GPIO0", ["R44-1"])
    add_nodes(bnets, "AUDIO_CTRL", ["R44-2"])
    bnotes["AUDIO_CTRL"] = "v3.2(H4): 经 R44(DNP) 接 SPARE_GPIO0 控使能，R39 10K 默认下拉静音防 POP"
    logs.append("底板 H4: 新增 R44(0R DNP) 桥接 SPARE_GPIO0 ↔ AUDIO_CTRL，解决 U8 贴片后永久静音")

    # 5. H5: 拆分跨接口 ESD U15 → U15 专护 CSI_D1(紧靠 J5)，新增 U16 专护 DSI_D1(紧靠 J7)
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

    # 8. H8b: PG_N 补测试点 TP12，消除死胡同网络
    add_bom_item(
        "TP12", "TESTPAD", "1.0mm 焊盘", "PAD", "1", "PAD",
        "v3.2(H8) BQ25606 PG# 电源好测试点"
    )
    add_nodes(bnets, "PG_N", ["TP12-1"])
    logs.append("底板 H8: 新增 TP12(PAD) 挂入 PG_N，消除无观测端点的死胡同网络")

    # 9. H8c: 补回 0805 0R 隔离跳线 R43（3V3_REG ↔ 3V3），同时保持 BTB 100/100 网络名不变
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
    logs.append("底板 R43: 新增 0805 0R 隔离跳线，拆出 3V3_REG(TPS63020输出+反馈+滤波+TP2) ↔ 3V3(负载与BTB)")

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

    rows = []
    for conn, bmap, pref in (("BTB1", b_j1, "J1"), ("BTB2", b_j2, "J2")):
        for pin in range(1, 51):
            node = f"{pref}-{pin}"
            net = bmap.get(node, "")
            o = old_tbl.get((conn, str(pin)), {})
            rows.append({
                "Connector": conn,
                "Pin": str(pin),
                "Net": net,
                "Core Side Endpoint": core_side.get(net, ""),
                "Carrier Side Endpoint": car_side.get(net, ""),
                "Type": o.get("Type", "NC" if net.startswith("NC_") else ""),
                "Notes": o.get("Notes", ""),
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
    parser = argparse.ArgumentParser(description="从 v3.1 生成 v3.2 数据终稿")
    parser.add_argument("--src", type=Path, default=ROOT / "数据终稿-v3.1", help="v3.1 输入目录")
    parser.add_argument("--dst", type=Path, default=ROOT / "数据终稿-v3.2", help="v3.2 输出目录")
    args = parser.parse_args()

    src, dst = args.src, args.dst
    dst.mkdir(parents=True, exist_ok=True)
    logs = []

    cbom, cbom_fields = read_bom(src / "核心板-终稿-v3.1-BOM.csv")
    cnets, cnotes = read_nets(src / "核心板-终稿-v3.1-网表.csv")
    bbom, bbom_fields = read_bom(src / "底板-终稿-v3.1-BOM.csv")
    bnets, bnotes = read_nets(src / "底板-终稿-v3.1-网表.csv")

    cbom, cnets, cnotes = patch_core(cbom, cnets, cnotes, logs)
    bbom, bnets, bnotes = patch_carrier(bbom, bnets, bnotes, logs)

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
    b_dnp = sum(1 for r in bbom if r.get("Mount", "").strip() == "DNP")

    log_lines = [
        "# 数据终稿-v3.2 变更日志",
        "",
        "## 变更项",
        *[f"- {line}" for line in logs],
        "",
        "## 规模统计",
        f"- 核心板 v3.2：{len(cbom)} 器件 / {len(cnets)} 网络 / {c_nodes} 节点",
        f"- 底板 v3.2：{len(bbom)} 器件（{b_dnp} DNP）/ {len(bnets)} 网络 / {b_nodes} 节点",
        f"- 跨板 BTB 逐针一致：{'通过 (100/100)' if ok_btb else '失败'}",
    ]
    (dst / "变更日志-v3.2.md").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    print("\n== v3.2 生成完成 ==")
    print(f"  核心板 v3.2: {len(cbom)} 器件 / {len(cnets)} 网络 / {c_nodes} 节点")
    print(f"  底板   v3.2: {len(bbom)} 器件 ({b_dnp} DNP) / {len(bnets)} 网络 / {b_nodes} 节点")
    print(f"  输出目录   : {dst}")
    if not (ok_core and ok_car and ok_btb):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
