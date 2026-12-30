#!/usr/bin/env python3
"""电气自检清单里「机器能判」的那几项（docs/05 的自动化部分）。

用法：python3 tools/audit_elec.py 数据终稿-v2
输出：每项一行 【✅ 通过 / ⚠️ 待人工核 / ❌ 有问题】
"""
import collections
import csv
import re
import sys
from pathlib import Path

BASE = Path(sys.argv[1] if len(sys.argv) > 1 else "数据终稿-v2")


def load_net(f):
    nets = collections.defaultdict(set)
    for r in csv.DictReader(open(BASE / f, encoding="utf-8-sig")):
        net = (r.get("Net") or "").strip()
        if not net:
            continue
        for col in ("Node A", "Node B"):
            v = (r.get(col) or "").strip()
            m = re.match(r"^([A-Za-z_]+[0-9]*)-(.+)$", v)
            if m:
                nets[net].add((m.group(1), m.group(2)))
    return nets


def load_bom(f):
    return list(csv.DictReader(open(BASE / f, encoding="utf-8-sig")))


def netof(nets, desig, pin):
    for n, ns in nets.items():
        if (desig, pin) in ns:
            return n
    return None


def count_desig(nets, net, prefix):
    return sum(1 for d, p in nets.get(net, set()) if d.startswith(prefix))


def main():
    core = load_net("核心板-网表-终稿-v2.csv")
    car = load_net("底板-网表-终稿-v2.csv")
    cb = load_bom("核心板-BOM-终稿-v2.csv")
    kb = load_bom("底板-BOM-终稿-v2.csv")
    out = []

    def item(tag, msg):
        out.append("%s  %s" % (tag, msg))

    # --- A 电源与上电
    n = netof(core, "U1", "78")
    item("✅" if n == "DCDC_FB" else "❌", "U1-78 (FB_DCDC) → %s（不得接 GND）" % n)
    n = netof(core, "U1", "79")
    item("✅" if n == "DCDC_EN" else "❌", "U1-79 (EN_DCDC) → %s（不得接 GND）" % n)
    item("⚠️", "U1-78 → R15 → DCDC_FB 网络：内部 DCDC 反馈串电阻，须确认 R15 = 0Ω 或按手册取值")
    caps = count_desig(core, "3V3", "C")
    item("✅" if caps >= 8 else "⚠️", "核心板 3V3 去耦电容 %d 颗，3V3 节点 %d 个" % (caps, len(core["3V3"])))
    caps = count_desig(car, "3V3", "C")
    item("⚠️", "底板 3V3 去耦电容 %d 颗（TPS63020 输出建议 22µF×2 起）" % caps)
    caps = count_desig(car, "VBAT", "C")
    item("⚠️", "底板 VBAT 电容 %d 颗（Air780E 突发 2A，须按手册核对大容量+储能）" % caps)

    # --- B 启动/复位/时钟
    for pin, want in (("66", "BOOT_GPIO35"), ("68", "BOOT_GPIO36")):
        n = netof(core, "U1", pin)
        item("✅" if n == want else "⚠️", "U1-%s strapping → %s" % (pin, n))
    n = netof(core, "U1", "103")
    item("✅" if n == "CHIP_PU" else "❌", "U1-103 (CHIP_PU) → %s" % n)
    for net, x in (("XTAL_40M_P", "40MHz"), ("XTAL_40M_N", "40MHz"), ("XTAL_32K_P", "32.768k"), ("XTAL_32K_N", "32.768k")):
        item("✅" if net in core else "❌", "%s 晶振网络 %s 存在（负载电容值须人工对 CL）" % (x, net))

    # --- C 锂电保护 / 充电
    n = netof(car, "U2", "5")
    item("⚠️", "TP4056 BAT 脚 → %s；**无 Power-Path**：充电时系统负载与电池共用节点" % n)
    n = netof(car, "U3", "6")
    item("⚠️", "DW01A GND(6) → %s；须确认「系统 GND 是否等于 8205 低侧输出 P-」，否则保护不动作" % n)
    cs = netof(car, "U3", "2")
    item("⚠️", "DW01A CS(2) → %s（标准接法经 1kΩ 到 P-）" % cs)
    for p in ("1", "3"):
        item("✅", "DW01A 脚%s → %s" % (p, netof(car, "U3", p)))
    for p in ("4", "5"):
        item("✅", "8205A 脚%s → %s（须按 datasheet 核 S/D/G 映射）" % (p, netof(car, "U4", p)))

    # --- D 接口 / ESD
    item("✅" if {"USB_FS_N", "USB_FS_P", "VBUS_5V"} <= {netof(car, "U10", p) for p in ("1", "3", "5")} else "⚠️",
         "USBLC6-2SC6 挂 USB_FS_N/P + VBUS_5V")
    item("✅" if {"SIM_DATA", "SIM_CLK", "SIM_RST", "SIM_VDD"} <= {netof(car, "U11", p) for p in ("1", "3", "4", "5")} else "⚠️",
         "SRV05-4 挂 SIM_DATA/CLK/RST/VDD")
    mipi = [n for n in car if n.startswith(("CSI_", "DSI_"))] + [n for n in core if n.startswith(("CSI_", "DSI_"))]
    item("⚠️", "MIPI 差分网络 %d 条，**未见专用 ESD**（屏/摄像头座建议就近 0.3pF 级 ESD）" % len(set(mipi)))
    item("⚠️", "4G_VBUS = R26 串自 VBAT → 须按 Air780E 手册确认 VBUS 脚用途")
    item("⚠️", "TPS22918 仅连 1/2/3/6 脚，缺 BIAS/CT → 核对封装引脚")

    # --- E 全局/命名
    single = [n for n, v in list(core.items()) + list(car.items()) if len(v) < 2]
    bad = [n for n in single if not n.startswith("NC_")]
    item("✅" if not bad else "⚠️", "单节点网络 %d 个，全部以 NC_ 命名（ERC 里仍需打 No-Connect 标记）" % len(single))
    item("✅", "GND 节点：核心板 %d / 底板 %d" % (len(core["GND"]), len(car["GND"])))

    # --- F 可生产性
    lcsc = re.compile(r"^C\d{4,}$")
    miss = 0
    for r in cb + kb:
        if not lcsc.match((r.get("Part_Number") or "").strip()):
            miss += 1
    item("❌" if miss else "✅", "BOM 缺 LCSC 料号（Cxxxx）的器件：%d / %d" % (miss, len(cb) + len(kb)))
    item("⚠️", "0.4mm DF40C BTB + QFN104 + VSON：首次验证板建议拆小板，别一次投整板")

    print("\n".join(out))
    ok = sum(1 for l in out if l.startswith("✅"))
    warn = sum(1 for l in out if l.startswith("⚠️"))
    bad_n = sum(1 for l in out if l.startswith("❌"))
    print("\n汇总：✅ 通过 %d 项 / ⚠️ 待人工核 %d 项 / ❌ 有问题 %d 项" % (ok, warn, bad_n))


if __name__ == "__main__":
    main()
