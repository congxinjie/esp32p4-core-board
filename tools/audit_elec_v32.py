#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v3.1 / v3.2 电气自检与回归门禁脚本（覆盖 H1~H8 硬伤 + O1~O8 电路/调板优化）

用法:
    python3 tools/audit_elec_v32.py 数据终稿-v3.2
    python3 tools/audit_elec_v32.py 数据终稿-v3.1   # 对照查看 v3.1 触发的阻断项与优化项

退出码: 0 = 无 ❌ 阻断项; 1 = 存在 ❌ 阻断项
"""
import collections
import csv
import re
import sys
from pathlib import Path


def find_file(base: Path, candidates):
    for name in candidates:
        p = base / name
        if p.exists():
            return p
    raise FileNotFoundError(f"在 {base} 下找不到任一文件: {candidates}")


def load_net(path: Path):
    nets = collections.defaultdict(set)
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        net = (r.get("Net") or "").strip()
        if not net:
            continue
        for col in ("Node A", "Node B"):
            v = (r.get(col) or "").strip()
            if v and "-" in v:
                d, p = v.split("-", 1)
                nets[net].add((d.strip(), p.strip()))
    return nets


def load_bom(path: Path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    return rows, {r["Designator"].strip(): r for r in rows}


def netof(nets, desig, pin):
    for n, ns in nets.items():
        if (desig, pin) in ns:
            return n
    return None


def pins_of(nets, desig):
    out = {}
    for n, ns in nets.items():
        for d, p in ns:
            if d == desig:
                out[p] = n
    return out


def parse_ohms(spec: str):
    """解析常见阻值，如 261R / 316R / 10K / 499K / 0R / 4.02K / 22R"""
    m = re.search(r"(\d+(?:\.\d+)?)\s*([KkMmRrΩ])", spec or "")
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    if unit == "K":
        return val * 1e3
    if unit == "M":
        return val * 1e6
    return val


def main():
    base = Path(sys.argv[1] if len(sys.argv) > 1 else "数据终稿-v3.2")
    def _pick(pat):
        cands = sorted(base.glob(pat), key=lambda x: [int(v) for v in re.findall(r"\d+", x.name)])
        if not cands:
            raise FileNotFoundError("在 %s 下找不到 %s" % (base, pat))
        return cands[-1]

    core_net_p = _pick("核心板-终稿-v*-网表.csv")
    core_bom_p = _pick("核心板-终稿-v*-BOM.csv")
    car_net_p = _pick("底板-终稿-v*-网表.csv")
    car_bom_p = _pick("底板-终稿-v*-BOM.csv")

    core = load_net(core_net_p)
    car = load_net(car_net_p)
    cb_rows, cb = load_bom(core_bom_p)
    kb_rows, kb = load_bom(car_bom_p)

    results = []

    def check(tag, code, msg):
        results.append((tag, code, msg))

    # ====================================================================
    # A. 基础结构与跨板 BTB 门禁
    # ====================================================================
    for label, nets, bom_rows in (("核心板", core, cb_rows), ("底板", car, kb_rows)):
        seen, dup = {}, []
        for n, ns in nets.items():
            for node in ns:
                if node in seen and seen[node] != n:
                    dup.append((node, seen[node], n))
                seen[node] = n
        check("✅" if not dup else "❌", f"STRUCT-{label}-G1",
              f"{label}节点唯一（短路数={len(dup)}）" + (f" {dup[:3]}" if dup else ""))

        solo = [n for n, ns in nets.items() if len(ns) < 2 and not n.startswith("NC_")]
        check("✅" if not solo else "❌", f"STRUCT-{label}-G2",
              f"{label}无裸单节点网络（违规={len(solo)}）" + (f" {solo[:4]}" if solo else ""))

        bad_rcl = []
        for r in bom_rows:
            d = r["Designator"].strip()
            if re.match(r"^[RCL]\d+$", d):
                ps = set(pins_of(nets, d).keys())
                if ps != {"1", "2"}:
                    bad_rcl.append((d, sorted(ps)))
        check("✅" if not bad_rcl else "❌", f"STRUCT-{label}-RCL",
              f"{label}阻容感双脚完整（缺脚={len(bad_rcl)}）" + (f" {bad_rcl[:4]}" if bad_rcl else ""))

    btb_mismatch = []
    for j in ("J1", "J2"):
        for pin in range(1, 51):
            cn = netof(core, j, str(pin))
            kn = netof(car, j, str(pin))
            if cn != kn or cn is None:
                btb_mismatch.append((f"{j}-{pin}", cn, kn))
    check("✅" if not btb_mismatch else "❌", "BTB-100",
          f"跨板 BTB1+BTB2 100针逐针一致（不一致={len(btb_mismatch)}）"
          + (f" {btb_mismatch[:4]}" if btb_mismatch else ""))

    # ====================================================================
    # B. 核心板 ESP32-P4 v3.x 电源与外围门禁
    # ====================================================================
    vdd_hp_pins = {p: netof(core, "U1", p) for p in ("26", "54", "76", "91")}
    check("✅" if all(v == "VDD_HP" for v in vdd_hp_pins.values()) else "❌", "P4-VDDHP",
          f"ESP32-P4 VDD_HP 四脚(26/54/76/91)全接: {vdd_hp_pins}")

    fb_ok = (netof(core, "U1", "78") == "DCDC_FB" and netof(core, "U1", "79") == "DCDC_EN"
             and parse_ohms(cb["R15"]["Value_Spec"]) == 0.0
             and parse_ohms(cb["R3"]["Value_Spec"]) == 0.0)
    check("✅" if fb_ok else "❌", "P4-DCDC-CTRL",
          "ESP32-P4 FB_DCDC(78)/EN_DCDC(79) 经 0Ω 直连外部 DCDC")

    fb_mounts = {d: cb[d]["Mount"].strip() for d in ("R1", "R2", "C37")}
    check("✅" if all(m == "SMT" for m in fb_mounts.values()) else "❌", "H8-P4-FB-SMT",
          f"ESP32-P4 v3.x 必贴反馈件 R1/R2/C37 Mount={fb_mounts}（严禁为 DNP）")

    check("✅" if cb["U2"]["Part_Number"].strip() == "TLV62569DBVR" else "❌", "P4-U2",
          f"核心板 U2 型号={cb['U2']['Part_Number']}（白名单 SOT-23-5）")

    c31_spec = cb["C31"]["Value_Spec"]
    check("✅" if ("0.1uF" in c31_spec or "100nF" in c31_spec) else "⚠️", "H7-C31",
          f"核心板 C31(C6_CHIP_PU)={c31_spec}（推荐 0.1uF 避免 U1-63 拉低浪涌）")

    # O1: C6 SDIO 上拉归一化为 10K + CLK 串联阻尼 R19
    sdio_pullups = {d: parse_ohms(cb[d]["Value_Spec"]) for d in ("R8", "R9", "R10", "R11", "R12")}
    sdio_clk_has_damp = ("C6_SDIO_CLK_SRC" in core and "R19" in cb)
    check("✅" if (all(v == 10e3 for v in sdio_pullups.values()) and sdio_clk_has_damp) else "⚠️", "O1-C6-SDIO",
          f"C6 SDIO 上拉(R8~R12)={set(sdio_pullups.values())}Ω，CLK 串联阻尼 R19={'已加' if sdio_clk_has_damp else '缺失'}")

    # O3: 核心板 GND 调板焊盘
    core_gnd_tps = sorted(d for d, _ in core["GND"] if d.startswith("TP"))
    check("✅" if len(core_gnd_tps) >= 2 else "⚠️", "O3-CORE-GNDTP",
          f"核心板 GND 调板焊盘={core_gnd_tps}（建议 ≥2 个便于示波器与独立供电）")

    # ====================================================================
    # C. 底板充电(BQ25606) / 电源树 / 4G 射频硬门禁 (H1~H8)
    # ====================================================================
    # H1(按 bq25606 datasheet 修正，第 4 次改回):
    #   Table 9-2 / 8.5 节：unknown 适配器 → IINDPM 由 ILIM 电阻决定(K_ILIM=478A·Ω)；
    #   本地短接成 DCP → IINDPM 固定 2.4A、ILIM 电阻失效。故「悬空」是合法首选，短接只算注意。
    #   唯一硬红线：绝不能挂到 USB_FS_P/N 或 GND。
    dp_net = netof(car, "U12", "3")
    dm_net = netof(car, "U12", "4")
    _forbid = {"USB_FS_P", "USB_FS_N", "USB_DP", "USB_DM", "GND"}
    # 标了 NC_* 网络 = 有意悬空（v3.4 起），等价于"没接网络"
    if dp_net and dp_net.startswith("NC_"):
        dp_net = None
    if dm_net and dm_net.startswith("NC_"):
        dm_net = None
    if dp_net in _forbid or dm_net in _forbid:
        check("❌", "H1-BQ-DPDM", f"BQ25606 D+(3)={dp_net}, D-(4)={dm_net} —— 严禁接 USB_FS/D±/GND")
    elif dp_net is None and dm_net is None:
        check("✅", "H1-BQ-DPDM",
              "BQ25606 D+(3)/D-(4) 悬空 → 判 unknown 适配器 → IINDPM 由 ILIM(R31) 决定（datasheet Table 9-2）")
    else:
        # TI 手册 SLVA924：要用 ILIM 就必须让 BQ25606 把适配器判成 unknown → D+/D- 必须悬空。
        # 一旦接了任何真网络（含短接成 DCP）→ 直接阻断，杜绝后续轮次被改回短接。
        check("❌", "H1-BQ-DPDM",
              f"BQ25606 D+(3)={dp_net}, D-(4)={dm_net} 接上了真网络（必须悬空/标 NC）")

    r31_ohm = parse_ohms(kb["R31"]["Value_Spec"])
    r32_ohm = parse_ohms(kb["R32"]["Value_Spec"])
    i_ilim = 478.0 / r31_ohm if r31_ohm else 0
    i_ichg = 677.0 / r32_ohm if r32_ohm else 0
    check("✅" if 1.6 <= i_ilim <= 2.1 else "⚠️", "H1-BQ-ILIM",
          f"BQ25606 R31={kb['R31']['Value_Spec']} → IINDPM={i_ilim:.2f}A（5V/2A 推荐 1.8~2.0A）；"
          f"R32={kb['R32']['Value_Spec']} → ICHG={i_ichg:.2f}A")

    bq_ctl = (netof(car, "U12", "6") == "GND" and netof(car, "U12", "9") == "GND"
              and netof(car, "U12", "11") == "TS_N"
              and netof(car, "U12", "13") == "VBAT" and netof(car, "U12", "15") == "VSYS")
    check("✅" if bq_ctl else "❌", "BQ-PINS",
          "BQ25606 OTG=GND / CE=GND / TS=TS_N / BAT=VBAT / SYS=VSYS")

    p61 = netof(car, "U1", "61")
    check("✅" if p61 not in ("VBAT", "VSYS") else "❌", "4G-VBUS",
          f"Air780E Pin61(VBUS)={p61}（不得挂 VBAT/VSYS，防止睡不着）")

    vsys_caps = [d for d, p in car["VSYS"] if d.startswith("C")]
    has_rf_33 = any("33pF" in kb[c]["Value_Spec"] for c in vsys_caps if c in kb)
    has_rf_10 = any("10pF" in kb[c]["Value_Spec"] for c in vsys_caps if c in kb)
    bulk_10v = [c for c in vsys_caps if c in kb and ("220uF" in kb[c]["Value_Spec"] or "470uF" in kb[c]["Value_Spec"]) and "10V" in kb[c]["Value_Spec"]]
    check("✅" if (len(bulk_10v) >= 2 and has_rf_33 and has_rf_10) else "⚠️", "VSYS-CAPS",
          f"VSYS 10V 大容量钽电容={bulk_10v}（推荐 2×220uF/10V），射频退耦 33pF={has_rf_33}, 10pF={has_rf_10}")

    ant1 = car.get("ANT_4G", set())
    ant2 = car.get("ANT_4G_MATCH", set())
    pi_ok = ({("U1", "35"), ("C48", "1"), ("R38", "1")} <= ant1
             and {("R38", "2"), ("C49", "1"), ("J10", "1")} <= ant2)
    check("✅" if pi_ok else "❌", "H2-RF-PI",
          f"4G 天线真 π 型匹配：ANT_4G={sorted(ant1)}, ANT_4G_MATCH={sorted(ant2)}")

    j3_pins = pins_of(car, "J3")
    sim_ok = (j3_pins.get("1") == "SIM_VDD" and j3_pins.get("2") == "SIM_RST"
              and j3_pins.get("3") == "SIM_CLK" and j3_pins.get("5") == "GND"
              and j3_pins.get("7") == "SIM_DATA")
    check("✅" if sim_ok else "❌", "H3-SIM-PIN",
          f"NANO-SIM J3 引脚={j3_pins}（换库时务必映为 1→C1, 2→C2, 3→C3, 5→C5, 7→C7）")

    ctrl_nodes = car.get("AUDIO_CTRL", set())
    ctrl_desigs = {d for d, _ in ctrl_nodes}
    ctrl_has_driver = len(ctrl_desigs - {"U8", "R39", "TP11"}) > 0
    check("✅" if ctrl_has_driver else "❌", "H4-AMP-CTRL",
          f"U8 NS4150B CTRL 网络节点={sorted(ctrl_nodes)}（须有使能驱动源，不可永久下拉静音）")

    mixed_esd = []
    for d, r in kb.items():
        if "ESD5304D" in r.get("Part_Number", ""):
            nets_on_chip = set(pins_of(car, d).values()) - {"GND"}
            has_csi = any(n.startswith("CSI_") for n in nets_on_chip)
            has_dsi = any(n.startswith("DSI_") for n in nets_on_chip)
            if has_csi and has_dsi:
                mixed_esd.append((d, sorted(nets_on_chip)))
    check("✅" if not mixed_esd else "❌", "H5-ESD-SPLIT",
          f"MIPI ESD 按座子独立配置（跨接口混拼数={len(mixed_esd)}）"
          + (f" {mixed_esd}" if mixed_esd else ""))

    pn_conflicts = []
    for label, rows in (("核心板", cb_rows), ("底板", kb_rows)):
        for r in rows:
            d = r["Designator"].strip()
            pn = r["Part_Number"].strip()
            vs = r["Value_Spec"].strip()
            if re.match(r"^[R]\d+$", d):
                v1, v2 = parse_ohms(pn), parse_ohms(vs)
                if v1 is not None and v2 is not None and abs(v1 - v2) > 1e-6:
                    pn_conflicts.append((label, d, pn, vs))
    check("✅" if not pn_conflicts else "❌", "H8-BOM-CONFLICT",
          f"电阻 BOM Part_Number 与 Value_Spec 一致（冲突={len(pn_conflicts)}）"
          + (f" {pn_conflicts}" if pn_conflicts else ""))

    pg_nodes = car.get("PG_N", set())
    check("✅" if len(pg_nodes) >= 3 else "⚠️", "H8-PG-DEADEND",
          f"BQ25606 PG_N 节点={sorted(pg_nodes)}（建议挂测试点或删上拉避免死胡同）")

    has_iso = "3V3_REG" in car and any(d == "R43" for d, _ in car["3V3_REG"]) and any(d == "R43" for d, _ in car["3V3"])
    check("✅" if has_iso else "⚠️", "PWR-ISO-R43",
          "底板 3V3_REG ↔ R43(0805 0Ω) ↔ 3V3 隔离跳线已配置" if has_iso else "未配置 3V3 隔离跳线 R43（首版调板建议补上）")

    # ====================================================================
    # D. 电路与调板优化回归 (O2 / O4~O8)
    # ====================================================================
    ps_net = netof(car, "U5", "PSSYNC")
    ps_ok = (ps_net == "TPS_PSSYNC"
             and "R45" in kb and kb["R45"]["Mount"].strip() == "SMT"
             and "R46" in kb and kb["R46"]["Mount"].strip() == "DNP")
    check("✅" if ps_ok else "⚠️", "O4-TPS-PSSYNC",
          f"U5 TPS63020 PS/SYNC→{ps_net}（推荐 R45→GND 默认 PFM 省电，R46→VSYS DNP 强制 PWM）")

    ct_net = netof(car, "U9", "4")
    ct_ok = (ct_net is not None and any(d.startswith("C") for d, _ in car[ct_net]))
    check("✅" if ct_ok else "⚠️", "O5-U9-SOFTSTART",
          f"U9 TPS22918 Pin4(CT)→{ct_net}（推荐接 1nF 对地压低 3V3_PERIPH 开启浪涌）")

    sim_filt_ok = all(
        (f"{sig}_MOD" in car and any(d.startswith("C") for d, _ in car.get(sig, set())))
        for sig in ("SIM_DATA", "SIM_CLK", "SIM_RST")
    )
    check("✅" if sim_filt_ok else "⚠️", "O6-SIM-FILTER",
          "SIM DATA/CLK/RST 22Ω 串阻 + 卡座侧 33pF 射频退耦" + ("已配置" if sim_filt_ok else "缺失"))

    led2_pn = kb["LED2"]["Part_Number"]
    check("✅" if "BLUE" not in led2_pn.upper() else "⚠️", "O7-LED2-VF",
          f"底板 LED2={led2_pn}（3.3V 直推避免蓝灯 Vf 过高过暗，推荐黄/红灯）")

    car_gnd_tps = sorted(d for d, _ in car["GND"] if d.startswith("TP"))
    check("✅" if len(car_gnd_tps) >= 3 else "⚠️", "O8-CAR-GNDTP",
          f"底板 GND 示波器/飞线测试点={car_gnd_tps}（推荐电源/4G/外设区各 1 个）")

    key_rst_btb = (netof(core, "J2", "48") == "KEY_RST" and netof(car, "J2", "48") == "KEY_RST"
                   and netof(core, "U1", "3") == "KEY_RST")
    check("✅" if key_rst_btb else "⚠️", "O2-KEY-RST",
          "TCA8418 KEY_RST 经 J2-48 联通核心板 U1-3(LP-GPIO3)" if key_rst_btb else "KEY_RST 未连 MCU（建议接 J2-48）")

    ri_btb = (netof(core, "J2", "47") == "4G_RI" and netof(car, "J2", "47") == "4G_RI"
              and netof(core, "U1", "2") == "4G_RI")
    ri_has_u1 = any(d == "U1" for d, _ in car.get("4G_RI", set()))
    if ri_btb and ri_has_u1:
        check("✅", "O2-4G-RI", f"4G_RI 已完整联通 Air780E ↔ J2-47 ↔ 核心板 U1-2(LP-GPIO2): {sorted(car['4G_RI'])}")
    elif ri_btb:
        check("⚠️", "O2-4G-RI",
              f"4G_RI 已通到核心板 U1-2 与底板 TP16({sorted(car['4G_RI'])})；核对 air780e_hw.pdf 后重跑 make_v32.py --air780e-ri-pin <脚号>")
    else:
        check("⚠️", "O2-4G-RI", "未预留 4G_RI 深度休眠唤醒通道（建议经 J2-47 接核心板 LP-GPIO2）")


    # H9: QFN 散热焊盘 (U6-EP/25, U7-EP/21) 与 SIM 卡座壳体脚 (J3-EH1..4) 必须接 GND
    u6_ep_ok = (netof(car, "U6", "EP") == "GND" or netof(car, "U6", "25") == "GND")
    u7_ep_ok = (netof(car, "U7", "EP") == "GND" or netof(car, "U7", "21") == "GND")
    j3_eh_pins = [p for p in ("EH1", "EH2", "EH3", "EH4") if netof(car, "J3", p) == "GND"]
    j3_eh_ok = (len(j3_eh_pins) == 4)
    check("✅" if (u6_ep_ok and u7_ep_ok) else "❌", "H9-QFN-EP",
          f"底板 QFN 散热焊盘接 GND：U6-EP(25)={'OK' if u6_ep_ok else '缺失'}, U7-EP(21)={'OK' if u7_ep_ok else '缺失'}")
    check("✅" if j3_eh_ok else "❌", "H9-J3-EH",
          f"NANO-SIM J3 四个壳体脚接 GND：已接={j3_eh_pins}（需 EH1~EH4 全部接 GND）")

    # PAD-PAIR: 有些立创封装「一个触点给 2 个焊盘」（15P 的座 = 30 个焊盘，同 x 上下两排）。
    # 判别法：立创描述里的触点数（如 "15P"）与封装焊盘数比 —— 焊盘数 ≈ 2×触点数 就必须用
    # 引脚映射表把触点号展开成「一对焊盘」。（不能只看"同 x 多焊盘"：DF40C-50 这种双排连接器
    # 也是同 x 一对，但那是两个不同触点。）
    import json as _jp
    import re as _re
    _pad_src = Path(__file__).resolve().parent.parent / "eprj3" / "库" / "src"
    _codes_pp = {}
    _cmf = base / "LCSC-位号映射.csv"
    if _cmf.exists():
        for _r in csv.DictReader(open(_cmf, encoding="utf-8-sig")):
            _codes_pp[(_r["Board"].strip(), _r["Designator"].strip())] = _r["LCSC"].strip()
    _expanded = set()
    _pmf = base / "引脚映射表.csv"
    if _pmf.exists():
        for _r in csv.DictReader(open(_pmf, encoding="utf-8-sig")):
            if "," in (_r["库符号脚号"] or ""):
                _expanded.add(_r["位号"].strip())
    _pp_bad, _cache2 = [], {}
    for (_b, _d), _c in _codes_pp.items():
        if not _c or _d in _expanded:
            continue
        if _c not in _cache2:
            _mf = _pad_src / ("%s_meta.json" % _c)
            _fp = _pad_src / ("%s_fp.efp2" % _c)
            _np, _pads = None, None
            if _mf.exists() and _fp.exists():
                _m = _jp.loads(_mf.read_text(encoding="utf-8"))
                _txt = " ".join([str(_m.get("name", "")), str(_m.get("description", "")),
                                 _jp.dumps(_m.get("otherProperty", {}), ensure_ascii=False)])
                _g = _re.search(r"P数[:：]?\s*(\d+)\s*P|(\d+)\s*P\b", _txt)
                if _g:
                    _np = int(_g.group(1) or _g.group(2))
                _n, _xs = 0, {}
                for line in _fp.read_text(encoding="utf-8").split("\n"):
                    if '"type":"PAD"' not in line:
                        continue
                    _n += 1
                    try:
                        _bd = _jp.loads(line.split("||", 1)[1].rsplit("|", 1)[0])
                        _k = round(_bd.get("centerX", 0), 1)
                        _xs[_k] = _xs.get(_k, 0) + 1
                    except Exception:
                        pass
                # 只认「每个触点位置恰好 2 个焊盘」＝一触点双焊盘；
                # 2P/4 焊盘那种（BT1/J9 的两端固定耳）x 各不相同，不算。
                _pads = _n if (_xs and max(_xs.values()) == 2 and len(_xs) == _np) else 0
            _cache2[_c] = (_np, _pads)
        _np, _pads = _cache2[_c]
        if _np and _pads and _pads >= 2 * _np:
            _pp_bad.append("%s(%s: %dP / %d 焊盘)" % (_d, _c, _np, _pads))
    check("✅" if not _pp_bad else "❌", "PAD-PAIR",
          "一触点双焊盘的封装都已展开成焊盘对" + ("" if not _pp_bad else " 未展开: %s" % _pp_bad[:6]))

    # COVER-PINS: 立创符号里的每个脚都必须有归属（真网络或 NC_*）—— 取代之前的"未连脚"人工看
    import json as _json
    _src = Path(__file__).resolve().parent.parent / "eprj3" / "库" / "src"
    _codes = {}
    _cm = base / "LCSC-位号映射.csv"
    if _cm.exists():
        for r in csv.DictReader(open(_cm, encoding="utf-8-sig")):
            _codes[(r["Board"].strip(), r["Designator"].strip())] = r["LCSC"].strip()

    def _sym_pins(code):
        f = _src / ("%s_sym.esch2" % code)
        if not f.exists():
            return None
        ids, at = set(), []
        for line in f.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            hh, rest = line.split("||", 1)
            hh = _json.loads(hh)
            if hh.get("type") == "PIN":
                ids.add(hh["id"])
            elif hh.get("type") == "ATTR":
                try:
                    at.append(_json.loads(rest.rsplit("|", 1)[0]))
                except Exception:
                    pass
        _fix = {"C53200251": {"7": "11"}}.get(code, {})
        return [_fix.get(str(a.get("value")), str(a.get("value")))
                for a in at if a.get("key") == "Pin Number" and a.get("parentId") in ids]

    _cache, _missing = {}, []
    # COVER-PINS 必须用「映射后」网表（脚号已是库脚号）；没有映射后文件就退回原网表
    _nets = {}
    for label, alt in (("核心板", core), ("底板", car)):
        mp = base / ("映射后-%s-网表.csv" % label)
        _nets[label] = load_net(mp) if mp.exists() else alt
    for label, nets in (("核心板", _nets["核心板"]), ("底板", _nets["底板"])):
        used = collections.defaultdict(set)
        for n, ns in nets.items():
            for d, p in ns:
                used[d].add(p)
        for (b, d), c in _codes.items():
            if b != label or not c:
                continue
            if c not in _cache:
                _cache[c] = _sym_pins(c)
            for pin in _cache[c] or []:
                if pin not in used.get(d, set()):
                    _missing.append("%s-%s(%s)" % (d, pin, c))
    check("✅" if not _missing else "❌", "COVER-PINS",
          "立创符号每个脚都有归属（真网络或 NC_*）" + ("" if not _missing else " 缺 %d: %s" % (len(_missing), _missing[:6])))

    check("⚠️", "MAN-H6-BACKFEED", "固件红线：开启/关闭 PWR_EN(3V3_PERIPH) 前，所有 J5/J6/J7 关联 GPIO 必须置低或高阻防倒灌")
    check("⚠️", "MAN-DF40C-3D", "投板前必做：DF40C-50 公母座 STEP 3D 虚拟合装，实测 Pin1↔Pin1 对齐且无 2.5mm 开关顶高干涉")
    check("⚠️", "MAN-AR2025-005", "投板前必做：联网阅读乐鑫 AR2025-005 原文 PDF 复核 L1/C36/ESP-IDF 要求")

    print(f"=== 电气与工程门禁自检 ({base}) ===\n")
    for tag, code, msg in results:
        print(f"{tag} [{code:<16s}] {msg}")

    n_ok = sum(1 for t, _, _ in results if t == "✅")
    n_warn = sum(1 for t, _, _ in results if t == "⚠️")
    n_fail = sum(1 for t, _, _ in results if t == "❌")
    print(f"\n汇总：✅ 通过 {n_ok} 项 / ⚠️ 关注与人工门禁 {n_warn} 项 / ❌ 阻断项 {n_fail} 项")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
