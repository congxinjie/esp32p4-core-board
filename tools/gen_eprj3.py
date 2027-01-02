#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.3 CSV → EasyEDA Pro 原理图（.esch2），**内嵌立创官方符号 + 封装**。

与上一代 tools/gen_esch2.py 的区别：
  * 旧：每个位号画一个矩形“方块符号”，脚号取自网表 → 只能验证网络连通；
  * 新：按 `LCSC-位号映射.csv` 把 `eprj3/库/src/<C号>_sym.esch2`（SYMBOL 文档）与
        `<C号>_fp.efp2`（FOOTPRINT 文档）**整份内嵌**进原理图文件，COMPONENT 的
        Symbol / Device / Footprint 属性分别指向它们；脚号用 `映射后-*-网表.csv`
        （脚标识已按 `引脚映射表.csv` 展开成真实库脚号）。
  * 没有立创料号的件（测试点 / 外购天线 / NC 焊盘）仍用方块符号兜底。

用法：
    python3 tools/gen_eprj3.py --board 核心板|底板 [--out <目录>]
产物：<临时目录>/P1.esch2（随后由 tools/deploy_project.py 落进新工程）
"""
import argparse
import collections
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_dens = sorted(ROOT.glob("数据终稿-v*"), key=lambda p: [int(x) for x in re.findall(r"\d+", p.name)])
BASE = _dens[-1] if _dens else ROOT / "数据终稿-v3.3"
SRC = ROOT / "eprj3" / "库" / "src"
TEMPLATE_PROJ = Path.home() / "文档/LCEDA-Pro/projects/esp32p4-v2"
DRAWING_SYMBOL_UUID = "b1bd943559eb0f68"     # 图纸符号（Draeing-Symbol_A4）
DRAWING_PART_ID = "pid8a0e77bacb214e"

ESC = json.dumps


def h(s, n=16):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:n]


def rec(typ, ticket, rid, body):
    return '{"type":"%s","ticket":%d,"id":"%s"}||%s|' % (
        typ, ticket, rid, ESC(body, ensure_ascii=False, separators=(",", ":")))


# ------------------------------------------------------------------ 文档切分
def split_docs(lines):
    out, cur = [], None
    for l in lines:
        if not l.strip():
            continue
        hh, rest = l.split("||", 1)
        head = json.loads(hh)
        if head.get("type") == "DOCHEAD":
            body = json.loads(rest.rstrip("|")) if rest.strip().startswith("{") else {}
            cur = {"docType": body.get("docType"), "uuid": body.get("uuid"), "head": l, "lines": []}
            out.append(cur)
        elif cur is not None:
            cur["lines"].append(l)
    return out


# ------------------------------------------------------------------ id 改名
def prefix_ids(lines, prefix):
    """把一份库文档里的 id / parentId / partId / lineGroup… 统一加前缀，避免多份内嵌文档撞 id。"""
    parsed = []
    ids = set()
    for l in lines:
        hh, rest = l.split("||", 1)
        head = json.loads(hh)
        raw = rest.rsplit("|", 1)[0]
        body = None
        if raw.strip().startswith("{"):
            try:
                body = json.loads(raw)
            except Exception:
                body = None
        if head.get("id"):
            ids.add(head["id"])
        parsed.append((head, body, rest))

    def pfx(v):
        return prefix + v if isinstance(v, str) and v in ids else v

    out = []
    for head, body, rest in parsed:
        if head.get("id"):
            head["id"] = pfx(head["id"])
        if isinstance(body, dict):
            for k, v in list(body.items()):
                if isinstance(v, str) and v in ids:
                    body[k] = prefix + v
        out.append(ESC(head, separators=(",", ":")) + "||" +
                   (ESC(body, ensure_ascii=False, separators=(",", ":")) if body is not None else rest.rsplit("|", 1)[0]) + "|")
    return out


# ------------------------------------------------------------------ 库文档
def lib_title(code, key="name"):
    f = SRC / ("%s_meta.json" % code)
    if not f.exists():
        return code
    try:
        m = json.load(open(f))
    except Exception:
        return code
    return (m.get(key) or m.get("name") or code)


def meta_line(title, doc_type=None):
    body = {"title": title, "description": "", "tags": [], "source": ""}
    if doc_type is not None:
        body["docType"] = doc_type
    return rec("META", 1, "META", body)


# 立创库里偶有「符号脚号 ≠ 封装焊盘号」的坑（本轮实测 C53200251 NANO-SIM：符号有脚 7，
# 封装却有焊盘 11）。这里在嵌入前按封装号修正，避免客户端 DRC 报 error/PIN2PAD。
LIB_PIN_FIX = {"C53200251": {"7": "11"}}


def lib_symbol(code):
    p = SRC / ("%s_sym.esch2" % code)
    if not p.exists():
        return None
    lines = [l for l in p.read_text(encoding="utf-8").split("\n") if l.strip()]
    docs = split_docs(lines)
    if not docs:
        return None
    d = docs[0]
    body = [meta_line(lib_title(code), 2)] + prefix_ids(d["lines"], code[-4:] + "_")
    fix = LIB_PIN_FIX.get(code)
    if fix:
        out = []
        for l in body:
            if '"Pin Number"' in l:
                for old, new in fix.items():
                    if ('"value":"%s"' % old) in l:
                        l = l.replace('"value":"%s"' % old, '"value":"%s"' % new)
            out.append(l)
        body = out
    # 符号名 / partId
    part_id, bbox = None, [0, 0, 0, 0]
    for l in body:
        hh, rest = l.split("||", 1)
        if json.loads(hh).get("type") == "PART":
            b = json.loads(rest.rsplit("|", 1)[0])
            part_id, bbox = b.get("title"), b.get("BBOX", bbox)
    return {"uuid": d["uuid"], "head": d["head"], "lines": body, "partId": part_id, "bbox": bbox}


def lib_footprint(code):
    p = SRC / ("%s_fp.efp2" % code)
    if not p.exists():
        return None
    lines = [l for l in p.read_text(encoding="utf-8").split("\n") if l.strip()]
    docs = split_docs(lines)
    if not docs:
        return None
    d = docs[0]
    return {"uuid": d["uuid"], "head": d["head"],
            "lines": [meta_line(lib_title(code, "fpName"), None)] + prefix_ids(d["lines"], code[-4:] + "_")}


# ------------------------------------------------------------------ 方块兜底符号
def block_symbol(name, pins, uid):
    """无料号的件（测试点/天线/NC 焊盘）用方块符号"""
    part = name + ".1"
    L = ['{"type":"DOCHEAD","ticket":1010}||%s|' % ESC({
        "docType": "SYMBOL", "client": "79230b7e7683d4b6", "uuid": uid,
        "updateTime": 1798637600000, "version": "1798637600000", "editVersion": "4.1.148",
        "user": {"uuid": uid}}, separators=(",", ":")),
         rec("META", 1011, "META", {"title": name, "description": "", "tags": [], "docType": 2, "source": ""}),
         rec("CANVAS", 1012, "CANVAS", {"originX": 0, "originY": 0, "yAxisDirection": "up"}),
         rec("PART", 1013, part, {"BBOX": [-15, -10, 15, 10], "title": part})]
    z = 3
    for i, pin in enumerate(pins):
        x, y = -25, -5 + i * 10
        pid = "p" + h(uid + str(pin))
        L.append(rec("PIN", 1020 + z, pid, {
            "partId": part, "groupId": "", "locked": False, "zIndex": z, "display": True,
            "x": x, "y": y, "length": 10, "rotation": 0, "color": None, "pinShape": "NONE",
            "yAxisDirection": "up"}))
        z += 1
        for key, val, zz in (("Pin Name", str(pin), 1), ("Pin Number", str(pin), 2), ("Pin Type", "Undefined", 3)):
            L.append(rec("ATTR", 1030 + z, "%s%s" % (key[4:5].lower(), pid[1:]), {
                "partId": part, "groupId": "", "locked": False, "zIndex": z + zz, "parentId": pid,
                "key": key, "value": val, "keyVisible": False, "valueVisible": key != "Pin Type",
                "x": x + 13, "y": y, "rotation": 0, "color": None, "fillColor": None,
                "fontFamily": None, "fontSize": None, "strikeout": False, "underline": False,
                "italic": False, "fontWeight": False, "align": "LEFT_BOTTOM", "version": "2.0",
                "yAxisDirection": "up"}))
            z += 1
    return {"uuid": uid, "head": L[0], "lines": L[1:], "partId": part, "bbox": [-15, -10, 15, 10]}




def synth_footprint(kind, uid):
    """给没有立创料号的件（测试点 / NC 焊盘）合成最小封装。
    做法：**克隆一份真实立创封装文档**（保留 LAYER/ACTIVE_LAYER/CANVAS/META 等全部记录，
    这样字段完整、schema 一定过），只把 PAD 记录换成我们要的（坐标单位 mil）。
    kind = 'testpad' → 1 个 1.5mm 圆焊盘；'r0402' → 0402 双焊盘。"""
    sample = None
    for f in sorted(SRC.glob("*_fp.efp2")):
        docs = split_docs([l for l in f.read_text(encoding="utf-8").split("\n") if l.strip()])
        if docs and docs[0]["docType"] == "FOOTPRINT":
            sample = docs[0]
            break
    if sample is None:
        return None
    lines = list(sample["lines"])
    # 取一条真实 PAD 记录当模板
    pad_tpl = None
    for l in lines:
        if '"type":"PAD"' in l:
            pad_tpl = json.loads(l.split("||", 1)[1].rsplit("|", 1)[0])
            break
    keep = [l for l in lines if '"type":"PAD"' not in l]
    if kind == "testpad":
        pads = [("1", 0, 0, "ELLIPSE", 60, 60)]
    else:
        pads = [("1", -20, 0, "RECT", 24, 28), ("2", 20, 0, "RECT", 24, 28)]
    out = []
    # 去掉 PAD 自带的 ELE_PLACEHOLDER（dataType PAD），计数保持自洽
    keep = [l for l in keep if not ('"ELE_PLACEHOLDER"' in l and '"PAD"' in l)]
    for i, (num, cx, cy, shape, w, h) in enumerate(pads):
        body = dict(pad_tpl or {})
        body.update({"num": num, "centerX": cx, "centerY": cy, "defaultPad": {
            "padType": shape, "width": w, "height": h, "radius": 0},
            "topSolderExpansion": 2, "bottomSolderExpansion": 2,
            "topPasteExpansion": 0, "bottomPasteExpansion": 0,
            "netName": "", "layerId": 1, "hole": None,
            "zIndex": 12, "locked": False})
        out.append(rec("PAD", 500 + i, "sp%d" % (i + 1), body))
    head = '{"type":"DOCHEAD","ticket":1070}||%s|' % ESC({
        "docType": "FOOTPRINT", "client": "79230b7e7683d4b6", "uuid": uid,
        "updateTime": 1798637600000, "version": "1798637600000", "editVersion": "4.1.148",
        "user": {"uuid": uid}}, separators=(",", ":"))
    # 换掉原 META 的 title
    fixed = []
    for l in keep:
        if '"type":"META"' in l:
            continue
        fixed.append(l)
    meta = rec("META", 1071, "META", {"title": "TESTPAD-1P" if kind == "testpad" else "LAND-0402",
                                      "description": "", "tags": [], "source": ""})
    return {"uuid": uid, "head": head, "lines": [meta] + fixed + out}



# ---------------------------------------------------------------- B1 功能分区布局
# 主器件 → 功能块；无源件按"连通性多数"挂到所属块（免得手工逐个指）
BLOCK_MAJOR = {
    "核心板": {
        "U1": "1 ESP32-P4 主控", "Y1": "1 ESP32-P4 主控", "Y2": "1 ESP32-P4 主控",
        "SW1": "1 ESP32-P4 主控", "SW2": "1 ESP32-P4 主控",
        "U4": "2 ESP32-C6 无线", "U3": "3 QSPI Flash", "U2": "4 3V3 电源", "L1": "4 3V3 电源",
        "J1": "5 BTB 连接器 J1", "J2": "5 BTB 连接器 J2",
    },
    "底板": {
        "U1": "1 4G Air780E", "J3": "1 4G Air780E", "J9": "1 4G Air780E", "J10": "1 4G Air780E",
        "LED1": "1 4G Air780E", "LED2": "1 4G Air780E",
        "U12": "2 充电 BQ25606", "BT1": "2 充电 BQ25606", "SW1": "2 充电 BQ25606",
        "U5": "3 电源 TPS63020", "L1": "3 电源 TPS63020", "L2": "3 电源 TPS63020", "U9": "3 电源 TPS63020",
        "U6": "4 键盘扫描 TCA8418", "U7": "5 音频 ES8311", "U8": "5 音频 ES8311",
        "J5": "5 音频 ES8311", "J6": "5 音频 ES8311", "J7": "5 音频 ES8311",
        "J8": "6 USB Type-C", "U10": "6 USB Type-C", "U11": "6 USB Type-C", "Q1": "6 USB Type-C", "Q2": "6 USB Type-C",
        "U13": "7 MIPI 屏 ESD", "U14": "7 MIPI 屏 ESD", "U15": "7 MIPI 屏 ESD", "U16": "7 MIPI 屏 ESD", "J4": "7 MIPI 屏 ESD",
        "J1": "8 BTB 连接器 J1", "J2": "8 BTB 连接器 J2",
    },
}


def assign_blocks(board, designators, nets):
    majors = BLOCK_MAJOR.get(board, {})
    votes = collections.defaultdict(collections.Counter)
    for _net, nodes in nets.items():
        ds = [n.split("-")[0] for n in nodes]
        for d in ds:
            for other in ds:
                if other != d and other in majors:
                    votes[d][majors[other]] += 1
    out = {}
    for d in designators:
        if d in majors:
            out[d] = majors[d]
        elif d.startswith("TP"):
            out[d] = "9 测试点"
        elif votes[d]:
            out[d] = votes[d].most_common(1)[0][0]
        else:
            out[d] = "0 其他"
    return out


SHEET = {                        # 名称: (图幅, 宽 mil, 高 mil, 排版可用宽)
    "核心板": ("A4", 11693, 8268, 10900),
    "底板": ("A2", 23386, 16535, 21500),
}


def block_layout(board, items, geom, block_of, MARGIN=400, PITCH_X=300, PITCH_Y=300, SHEET_W=11000):
    """items: [(designator, bw, bh)]；返回 {d: (x, y)}（y 向上为正，全部落在图框内）"""
    blocks = collections.OrderedDict()
    for d, bw, bh in items:
        blocks.setdefault(block_of[d], []).append((d, bw, bh))
    pos, titles = {}, []
    bx, by, row_h = MARGIN, MARGIN, 0                # y 向下为正，最后统一翻成 y-up
    max_y = 0
    for name in sorted(blocks):
        group = blocks[name]
        mw = max(g[1] for g in group) + PITCH_X
        mh = max(g[2] for g in group) + PITCH_Y
        cols = max(1, int((SHEET_W - 2 * MARGIN) // mw))
        cols = min(cols, max(1, int(len(group) ** 0.5 + 0.999)))   # 尽量方一点
        cols = min(cols, 5)
        gw = cols * mw
        gh = ((len(group) + cols - 1) // cols) * mh + 500
        if bx + gw > SHEET_W - MARGIN:                        # 换行
            bx, by, row_h = MARGIN, by + row_h + 700, 0
        titles.append((name, bx, by))
        for i, (d, bw, bh) in enumerate(group):
            cx = bx + (i % cols) * mw + mw / 2
            cy = by + 700 + (i // cols) * mh
            pos[d] = (cx, cy)
            max_y = max(max_y, cy)
        bx += gw + 700
        row_h = max(row_h, gh)
    H = max_y + MARGIN + 400
    for d in pos:                                          # 翻成 y 向上、全部为正
        x, cy = pos[d]
        pos[d] = (round(x / 10) * 10, round((H - cy) / 10) * 10)
    titles = [(n, round(x / 10) * 10, round((H - y) / 10) * 10) for n, x, y in titles]
    return pos, titles

# ------------------------------------------------------------------ 数据
def read_csv(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def load_nets(p):
    nets = collections.OrderedDict()
    for r in read_csv(p):
        n = (r["Net"] or "").strip()
        for x in ((r["Node A"] or "").strip(), (r["Node B"] or "").strip()):
            if n and x and x not in nets.setdefault(n, []):
                nets[n].append(x)
    return nets


# ------------------------------------------------------------------ 生成
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", required=True, choices=["核心板", "底板"])
    ap.add_argument("--out", default=str(ROOT / "eprj3" / "gen"))
    a = ap.parse_args()
    board = a.board
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)

    bom = read_csv(sorted(BASE.glob("%s-终稿-v*-BOM.csv" % board))[-1])
    nets = load_nets(sorted(BASE.glob("映射后-%s-网表.csv" % board))[-1])
    codes = {r["Designator"].strip(): r["LCSC"].strip()
             for r in read_csv(BASE / "LCSC-位号映射.csv")
             if r["Board"].strip() == board and r["LCSC"].strip().startswith("C")}
    meta = {}
    for f in SRC.glob("*_meta.json"):
        meta[f.name.split("_")[0]] = json.load(open(f))

    # 模板：取出 图纸符号 / 图纸符号的器件 / 标题块 BLOB / 页骨架
    # 每块板必须用自己的模板（页面 uuid 不同：核心板 f1c4e6c73b2577db / 底板 d0601dc1b1540cfd）；
    # 用错会让两块板出现同一个页面 uuid，客户端直接报「文件名重复」加载失败。
    tpl_p1 = TEMPLATE_PROJ / "sch" / board / "P1.esch2"
    tpl_lines = [l for l in tpl_p1.read_text(encoding="utf-8").split("\n") if l.strip()]
    tdocs = split_docs(tpl_lines)
    draw_sym = next(d for d in tdocs if d["docType"] == "SYMBOL" and d["uuid"] == DRAWING_SYMBOL_UUID)
    blobs = [d for d in tdocs if d["docType"] == "BLOB"]
    page = next(d for d in tdocs if d["docType"] == "SCH_PAGE")
    # 图纸符号对应的 DEVICE（模板里第一个 DEVICE 文档，其 Symbol 指向图纸符号）
    draw_dev = None
    for d in tdocs:
        if d["docType"] != "DEVICE":
            continue
        for l in d["lines"]:
            if '"Symbol"' in l and DRAWING_SYMBOL_UUID in l:
                draw_dev = d
                break
        if draw_dev:
            break

    # 页骨架：META / CANVAS / 图纸符号那个 COMPONENT 及其 ATTR
    keep, draw_cid = [], None
    for l in page["lines"]:
        hh, rest = l.split("||", 1)
        head = json.loads(hh)
        t = head.get("type")
        if t in ("META", "CANVAS"):
            keep.append(l)
        elif t == "COMPONENT":
            b = json.loads(rest.rsplit("|", 1)[0])
            if b.get("partId") == DRAWING_PART_ID:
                draw_cid = head["id"]
                keep.append(l)
        elif t == "ATTR":
            b = json.loads(rest.rsplit("|", 1)[0])
            if draw_cid and b.get("parentId") == draw_cid:
                keep.append(l)

    # 每板内嵌：每个唯一 C 号一份 SYMBOL + 一份 FOOTPRINT
    uniq_codes = sorted(set(codes.values()))
    sym_docs, fp_docs, symbol_of = [], [], {}
    seen_sym, seen_fp = set(), set()
    for c in uniq_codes:
        s = lib_symbol(c)
        if s is None:
            print("  !! %s 缺符号源，跳过（该件将用方块符号）" % c)
            continue
        if s["uuid"] not in seen_sym:          # 同 uuid 只内嵌一份
            sym_docs.append(s)
            seen_sym.add(s["uuid"])
        symbol_of[c] = s
        f = lib_footprint(c)
        if f is not None and f["uuid"] not in seen_fp:
            fp_docs.append(f)
            seen_fp.add(f["uuid"])

    # 引脚（方块符号兜底时要脚号）
    pins_of = collections.defaultdict(list)
    for net, nodes in nets.items():
        for node in nodes:
            d, _, pin = node.partition("-")
            if pin not in pins_of[d]:
                pins_of[d].append(pin)

    # 器件 + 组件
    devices, comps, fallback_symbols, synth_fps = [], [], [], []
    skipped = []
    # B1：先按符号尺寸算功能分区坐标（见 block_layout），再一次性落记录
    geom_items = []
    for b in bom:
        d0 = b["Designator"].strip()
        if (b.get("Mount") or "").strip().upper() == "MECH":
            continue
        c0 = codes.get(d0)
        s0 = symbol_of.get(c0)
        bw0 = ((s0["bbox"][2] - s0["bbox"][0]) if s0 else 60) or 60
        bh0 = ((s0["bbox"][3] - s0["bbox"][1]) if s0 else 60) or 60
        geom_items.append((d0, bw0, bh0))
    block_of = assign_blocks(board, [g[0] for g in geom_items], nets)
    pos_of, block_titles = block_layout(board, geom_items, {g[0]: (g[1], g[2]) for g in geom_items},
                                        block_of, SHEET_W=SHEET.get(board, ("A4", 0, 0, 10900))[3])
    for i, b in enumerate(bom):
        d = b["Designator"].strip()
        # A2：Mount=MECH 的外购件（天线尾线 ANT1/ANT2）不进原理图（它们没有焊盘，只留在 BOM 采购清单）
        if (b.get("Mount") or "").strip().upper() == "MECH":
            skipped.append(d)
            continue
        code = codes.get(d)
        sym = symbol_of.get(code)
        fb_fp = None
        if sym is None:                                   # 无料号 → 方块符号兜底 + 最小封装
            uid = h("%s:sym:" % board + d)
            fb = block_symbol("%s_%s" % (b["Part_Number"] or "PART", d),
                              sorted(pins_of.get(d, ["1"]), key=lambda x: (0, int(x)) if x.isdigit() else (1, x)), uid)
            fallback_symbols.append(fb)
            sym = fb
            kind = "testpad" if d.startswith("TP") else "r0402"
            fp_uid = h("synthfp:%s" % kind)
            if fp_uid not in {f["uuid"] for f in synth_fps}:
                synth_fps.append(synth_footprint(kind, fp_uid))
            fb_fp = {"uuid": fp_uid}
        else:
            symbol_of_key = code
        bw = (sym["bbox"][2] - sym["bbox"][0]) or 60
        bh = (sym["bbox"][3] - sym["bbox"][1]) or 60
        x, y = pos_of[d]                    # B1 功能分区坐标（block_layout 算好的）

        # --- DEVICE 文档（每器件一个）
        dev_uid = h("%s:dev:%s" % (board, d))
        fp = lib_footprint(code) if code else fb_fp
        attrs = {
            "Symbol": sym["uuid"],
            "Designator": d,
            "Name": (b["Value_Spec"] or b["Part_Number"]),
            "Description": (b["Value_Spec"] or ""),
            "Manufacturer Part": (b["Part_Number"] or ""),
            "Supplier Footprint": (b["Package"] or ""),
            "Add into BOM": "yes" if b["Mount"].strip() == "SMT" else "no",
            "Convert to PCB": "yes",
        }
        if fp is not None:
            attrs["Footprint"] = fp["uuid"]
        if code:
            attrs["Supplier Part"] = code
            m = meta.get(code) or {}
            if m.get("name"):
                attrs["Manufacturer Part"] = m["name"]
            if (m.get("otherProperty") or {}).get("Manufacturer"):
                attrs["Manufacturer"] = m["otherProperty"]["Manufacturer"]
        devices.append(('{"type":"DOCHEAD","ticket":1060,"id":""}||%s|' % ESC({
            "docType": "DEVICE", "client": "79230b7e7683d4b6", "uuid": dev_uid,
            "updateTime": 1798637600000, "version": "1798637600000", "editVersion": "4.1.148",
            "user": {"uuid": dev_uid}}, separators=(",", ":")),
            rec("META", 1061, "META", {"title": d, "tags": [], "source": "", "images": [],
                                       "attributes": attrs})))

        # --- COMPONENT + ATTR
        cid = h("%s:cmp:%s" % (board, d))
        comps.append(rec("COMPONENT", 2000 + i, cid, {
            "partId": sym["partId"], "x": x, "y": y, "rotation": 0, "isMirror": False,
            "zIndex": 100 + i, "attrs": {"Devices": "[]", "Footprints": "[]", "DeviceName": None,
                                         "FootprintName": None, "pinClass": {},
                                         "differentialPairClass": {}, "Symbols": "[]"},
            "yAxisDirection": "up"}))

        def cattr(key, val, z, show=False, ax=None, ay=None, align="LEFT_BOTTOM"):
            return rec("ATTR", 3000 + z, h("%s:attr:%s:%s" % (board, d, key)), {
                "x": ax, "y": ay, "rotation": 0, "color": None, "fontFamily": None,
                "fontSize": None, "fontWeight": False, "italic": False, "underline": False,
                "align": align, "value": val, "keyVisible": None, "valueVisible": show,
                "key": key, "fillColor": None, "parentId": cid, "zIndex": z,
                "strikeout": False, "locked": False, "yAxisDirection": "up"})

        z = 0
        comps.append(rec("ATTR", 2100 + i, h("%s:a:uid:%s" % (board, d)), {
            "x": None, "y": None, "rotation": None, "color": None, "fontFamily": None,
            "fontSize": None, "fontWeight": None, "italic": None, "underline": None, "align": None,
            "value": "gge" + h("%suid:%s" % (board, d), 6), "keyVisible": None, "valueVisible": None,
            "key": "Unique ID", "fillColor": None, "parentId": cid, "zIndex": z,
            "strikeout": None, "locked": False, "yAxisDirection": "up"}))
        z += 1
        comps.append(cattr("Symbol", sym["uuid"], z)); z += 1
        comps.append(cattr("Device", dev_uid, z)); z += 1
        comps.append(cattr("Footprint", fp["uuid"] if fp else None, z)); z += 1
        comps.append(cattr("Designator", d, z, True, x - 40, y + 30)); z += 1
        comps.append(cattr("Name", b["Value_Spec"] or b["Part_Number"], z, True, x - 40, y - 30)); z += 1
        comps.append(cattr("Description", b["Value_Spec"], z)); z += 1
        comps.append(cattr("Manufacturer Part", b["Part_Number"], z)); z += 1
        comps.append(cattr("Supplier Footprint", b["Package"], z)); z += 1
        comps.append(cattr("Supplier Part", code, z)); z += 1
        comps.append(cattr("Add into BOM", "yes" if b["Mount"].strip() == "SMT" else "no", z)); z += 1
        comps.append(cattr("Convert to PCB", "yes", z)); z += 1

    # ------------------------------------------------------------------ 组装
    # B1：功能块标题（页面级 TEXT，只作阅读辅助，不参与电气）
    title_recs = []
    for ti, (name, tx, ty) in enumerate(block_titles):
        title_recs.append(rec("TEXT", 7000 + ti, h("%s:title:%s" % (board, name)), {
            "x": tx, "y": ty + 380, "rotation": 0, "color": None, "fontFamily": None,
            "fontSize": 12, "fontWeight": True, "italic": False, "underline": False,
            "align": "LEFT_BOTTOM", "value": name, "fillColor": None, "zIndex": 900 + ti,
            "strikeout": False, "underline": False, "groupId": "", "locked": False}))
    out = []
    out.append(draw_sym["head"]); out += draw_sym["lines"]
    for s in sym_docs:
        out.append(s["head"]); out += s["lines"]
    for fb in fallback_symbols:
        out.append(fb["head"]); out += fb["lines"]
    for f in fp_docs + synth_fps:
        out.append(f["head"]); out += f["lines"]
    if draw_dev:
        out.append(draw_dev["head"]); out += draw_dev["lines"]
    for dev in devices:
        out.append(dev[0]); out.append(dev[1])
    for bl in blobs:
        out.append(bl["head"]); out += bl["lines"]
    _sz, _w, _hh, _ = SHEET.get(board, ("A4", 11693, 8268, 10900))
    def _set_attr(l, key, val):
        if ('"key":"%s"' % key) in l and '"value":null' in l:
            return l.replace('"value":null', '"value":%s' % json.dumps(val), 1)
        return l
    keep = [_set_attr(_set_attr(_set_attr(l, "Size", _sz), "Width", str(_w)), "Height", str(_hh)) for l in keep]
    out.append(page["head"]); out += keep
    out += comps
    out += title_recs          # 必须落在页面文档内（放在 page head 之前会被算进上一份文档）

    path = outdir / ("P1-%s.esch2" % board)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("[%s] %d 器件（MECH 跳过 %d 个: %s）| 官方符号 %d / 官方封装 %d / 方块兜底 %d | 记录 %d 行 → %s"
          % (board, len(bom) - len(skipped), len(skipped), ",".join(skipped) or "无",
             len(sym_docs), len(fp_docs), len(fallback_symbols), len(out), path.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
