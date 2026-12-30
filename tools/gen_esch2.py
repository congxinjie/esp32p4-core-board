#!/usr/bin/env python3
"""数据终稿-v2 CSV → EasyEDA Pro (.eprj3) 原理图源文本 .esch2

做法（离线、可复现，B 路线）：
  * 以客户端的工程里已生成的空图页 P1.esch2 为模板（图纸符号 SYMBOL / FOOTPRINT / DEVICE / BLOB /
    SCH_PAGE 头都是它自己写的，直接沿用）；
  * 按 BOM + 网表，为每个位号生成 1 个 SYMBOL（矩形本体 + 引脚，引脚号取自网表）、
    1 个 DEVICE、1 条 COMPONENT + 若干 ATTR；
  * 全部按 4.1.140 实测记录字段写，最后交给 `lceda-pro format validate` 兜底。
"""
import csv, hashlib, json, sys
import re
from pathlib import Path

ESC = json.dumps
BOARD = ""   # 板名：写进各 uuid 种子，避免两块板同位置号（U1/U3…）撞 uuid


def h(s, n=16):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:n]


def rec(typ, ticket, rid, body):
    return '{"type":"%s","ticket":%d,"id":"%s"}||%s|' % (typ, ticket, rid, ESC(body, ensure_ascii=False, separators=(",", ":")))


def doc_head(doc_type, uid, ticket=1000, version="1798637600000"):
    return ('{"type":"DOCHEAD","ticket":%d}||%s|' % (ticket, ESC({
        "docType": doc_type, "client": "79230b7e7683d4b6", "uuid": uid,
        "updateTime": 1798637600000, "version": version, "editVersion": "4.1.140",
        "user": {"uuid": uid}}, separators=(",", ":"))))


# ---------------------------------------------------------------- CSV 读取
def read_bom(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    out = []
    for r in rows:
        d = (r.get("Designator") or "").strip()
        if not d:
            continue
        out.append({
            "desig": d,
            "part": (r.get("Part_Number") or "").strip(),
            "value": (r.get("Value_Spec") or "").strip(),
            "pkg": (r.get("Package") or "").strip(),
            "notes": (r.get("Notes") or "").strip(),
        })
    return out


def read_netlist(path):
    """返回 {net: [(desig, pinnum), ...]}（Node A/B 都收，去重）"""
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    nets = {}
    for r in rows:
        net = (r.get("Net") or "").strip()
        if not net:
            continue
        nodes = nets.setdefault(net, [])
        for col in ("Node A", "Node B"):
            v = (r.get(col) or "").strip()
            m = re.match(r"^([A-Za-z_]+[0-9]*)-(.+)$", v)
            if not m:
                continue
            node = (m.group(1), m.group(2))
            if node not in nodes:
                nodes.append(node)
    return nets


# ---------------------------------------------------------------- 记录工厂
PIN_LEN = 10
PITCH = 10
BODY_HALF_W = 25


def symbol_doc(name, pins, uid):
    """pins: [(num, name)] → SYMBOL 文档行"""
    half = (len(pins) + 1) // 2
    left, right = pins[:half], pins[half:]
    rows = max(len(left), len(right), 1)
    half_h = max(rows * PITCH // 2 + PITCH, PITCH)
    top = half_h - PITCH
    part_id = name + ".1"

    L = [doc_head("SYMBOL", uid, ticket=1010)]
    L.append(rec("META", 1011, "META", {"title": name, "description": "", "tags": [],
                                       "docType": 2, "source": ""}))
    L.append(rec("CANVAS", 1012, "CANVAS", {"originX": 0, "originY": 0, "yAxisDirection": "up"}))
    L.append(rec("PART", 1013, part_id, {"BBOX": [-BODY_HALF_W, -half_h, BODY_HALF_W, half_h],
                                         "title": part_id}))

    def attr(tid, z, parent, key, value, x=None, y=None, align=None, value_visible=False):
        return rec("ATTR", tid, "a" + hashlib.md5((uid + key + str(parent) + str(value) + str(z)).encode()).hexdigest()[:12], {
            "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": parent,
            "key": key, "value": value, "keyVisible": False, "valueVisible": value_visible,
            "x": x, "y": y, "rotation": 0, "color": None, "fillColor": None, "fontFamily": None,
            "fontSize": None, "strikeout": False, "underline": False, "italic": False,
            "fontWeight": False, "align": align, "yAxisDirection": "up"})

    L.append(attr(1014, 1, "", "Symbol", name))
    L.append(attr(1015, 2, "", "Designator", "U?"))
    L.append(rec("RECT", 1016, "r" + uid[:12], {
        "partId": part_id, "groupId": "", "locked": False, "zIndex": 3,
        "dotX1": -BODY_HALF_W, "dotY1": -half_h, "dotX2": BODY_HALF_W, "dotY2": half_h,
        "radiusX": 0, "radiusY": 0, "rotation": 0, "strokeColor": None, "strokeStyle": None,
        "fillColor": None, "strokeWidth": None, "fillStyle": None, "yAxisDirection": "up"}))

    z = 4
    for side, col in (("L", left), ("R", right)):
        x = -(BODY_HALF_W + PIN_LEN) if side == "L" else (BODY_HALF_W + PIN_LEN)
        rot = 0 if side == "L" else 180
        for i, (num, pname) in enumerate(col):
            y = top - i * PITCH
            pid = "p" + hashlib.md5((uid + str(num) + side + str(i)).encode()).hexdigest()[:12]
            L.append(rec("PIN", 1020 + z, pid, {
                "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "display": True,
                "x": x, "y": y, "length": PIN_LEN, "rotation": rot, "color": None,
                "pinShape": "NONE", "yAxisDirection": "up"}))
            z += 1
            L.append(rec("ATTR", 1030 + z, "n" + pid[1:], {
                "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": pid,
                "key": "Pin Name", "value": pname, "keyVisible": False, "valueVisible": True,
                "x": x + (PIN_LEN + 3.7) * (1 if side == "L" else -1), "y": y - 5.9, "rotation": 0,
                "color": None, "fillColor": None, "fontFamily": None, "fontSize": None,
                "strikeout": False, "underline": False, "italic": False, "fontWeight": False,
                "align": "LEFT_BOTTOM" if side == "L" else "RIGHT_BOTTOM", "version": "2.0",
                "yAxisDirection": "up"}))
            z += 1
            L.append(rec("ATTR", 1040 + z, "m" + pid[1:], {
                "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": pid,
                "key": "Pin Number", "value": str(num), "keyVisible": False, "valueVisible": True,
                "x": x + (PIN_LEN - 0.5) * (1 if side == "L" else -1), "y": y - 0.9, "rotation": 0,
                "color": None, "fillColor": None, "fontFamily": None, "fontSize": None,
                "strikeout": False, "underline": False, "italic": False, "fontWeight": False,
                "align": "LEFT_BOTTOM" if side == "L" else "RIGHT_BOTTOM", "version": "2.0",
                "yAxisDirection": "up"}))
            z += 1
            L.append(rec("ATTR", 1050 + z, "t" + pid[1:], {
                "partId": part_id, "groupId": "", "locked": False, "zIndex": z, "parentId": pid,
                "key": "Pin Type", "value": "Undefined", "keyVisible": False, "valueVisible": False,
                "x": x, "y": y, "rotation": 0, "color": None, "fillColor": None, "fontFamily": None,
                "fontSize": None, "strikeout": False, "underline": False, "italic": False,
                "fontWeight": False, "align": None, "version": "2.0", "yAxisDirection": "up"}))
            z += 1
    return L, half_h


def device_doc(desig, part, value, pkg, symbol_uid, uid):
    return [doc_head("DEVICE", uid, ticket=1060),
            rec("META", 1061, "META", {
                "title": desig, "tags": [], "source": "", "images": [],
                "attributes": {
                    "Manufacturer Part": part, "Supplier Footprint": pkg,
                    "Add into BOM": "yes", "Convert to PCB": "yes",
                    "Symbol": symbol_uid, "Designator": desig + "?",
                    "Name": value or part, "Description": value,
                }})]


def component_block(desig, part, value, pkg, sym_uid, dev_uid, part_id, x, y, z0):
    cid = h(BOARD + ":cmp:" + desig)
    L = [rec("COMPONENT", 2000 + z0, cid, {
        "partId": part_id, "x": x, "y": y, "rotation": 0, "isMirror": False, "zIndex": z0,
        "attrs": {"Devices": "[]", "Footprints": "[]", "DeviceName": None,
                  "FootprintName": None, "pinClass": {}, "differentialPairClass": {},
                  "Symbols": "[]"}, "yAxisDirection": "up"})]

    def attr(key, val, z, show=False, ax=None, ay=None, align="LEFT_BOTTOM"):
        return rec("ATTR", 3000 + z, h("%s:attr:%s:%s" % (BOARD, desig, key)), {
            "x": ax, "y": ay, "rotation": 0, "color": None, "fontFamily": None,
            "fontSize": None, "fontWeight": False, "italic": False, "underline": False,
            "align": align, "value": val, "keyVisible": None,
            "valueVisible": show, "key": key, "fillColor": None, "parentId": cid,
            "zIndex": z, "strikeout": False, "locked": False, "yAxisDirection": "up"})

    z = z0
    L.append(rec("ATTR", 2100 + z, h("%s:a:uid:%s" % (BOARD, desig)), {
        "x": None, "y": None, "rotation": None, "color": None, "fontFamily": None, "fontSize": None,
        "fontWeight": None, "italic": None, "underline": None, "align": None,
        "value": "gge" + h(BOARD + "uid:" + desig, 6), "keyVisible": None, "valueVisible": None,
        "key": "Unique ID", "fillColor": None, "parentId": cid, "zIndex": z,
        "strikeout": None, "locked": False, "yAxisDirection": "up"}))
    z += 1
    L.append(attr("Symbol", sym_uid, z)); z += 1
    L.append(attr("Device", dev_uid, z)); z += 1
    L.append(attr("Footprint", None, z)); z += 1
    L.append(attr("Designator", desig, z, True, x - 40, y + 30, "LEFT_BOTTOM")); z += 1
    L.append(attr("Name", value or part, z, True, x - 40, y - 30, "LEFT_BOTTOM")); z += 1
    L.append(attr("Description", value, z)); z += 1
    L.append(attr("Manufacturer Part", part, z)); z += 1
    L.append(attr("Supplier Footprint", pkg, z)); z += 1
    L.append(attr("Add into BOM", "yes", z)); z += 1
    L.append(attr("Convert to PCB", "yes", z)); z += 1
    return L


# ---------------------------------------------------------------- 组装
def build(template_text, bom, nets, out_path, log=print, board=""):
    global BOARD
    BOARD = board or ""
    # 模板分文档
    lines = [l for l in template_text.split("\n") if l.strip()]
    docs, cur = [], []
    for l in lines:
        if l.startswith('{"type":"DOCHEAD"'):
            d = json.loads(l.split("||", 1)[1].rstrip("|"))
            cur = [d.get("docType"), [l]]
            docs.append(cur)
        else:
            cur[1].append(l)

    by_type = {}
    for dt, ls in docs:
        by_type.setdefault(dt, []).append(ls)
    base_symbol = by_type["SYMBOL"][0]                 # 图纸符号（保留）
    base_footprint = by_type.get("FOOTPRINT", [])
    base_device = by_type["DEVICE"][0]                 # 图纸符号的器件（保留）
    base_blob = by_type.get("BLOB", [])
    page = by_type["SCH_PAGE"][0]

    # 位号 → 引脚（来自网表）
    pins_of = {}
    for net, nodes in nets.items():
        for desig, pin in nodes:
            pins_of.setdefault(desig, [])
            if pin not in pins_of[desig]:
                pins_of[desig].append(pin)

    symbols, devices, comps = [], [], []
    max_h = 0
    for i, b in enumerate(bom):
        d = b["desig"]
        plist = pins_of.get(d, [])
        if not plist:
            plist = ["1", "2"] if b["part"] else ["1"]
        # 排序：数字优先
        def keyf(p):
            return (0, int(p)) if p.isdigit() else (1, p)
        plist = sorted(plist, key=keyf)
        sym_name = "%s_%s" % (b["part"] or "PART", d)
        sym_uid = h(BOARD + ":sym:" + d)
        dev_uid = h(BOARD + ":dev:" + d)
        pin_pairs = [(p, p) for p in plist]
        L, half_h = symbol_doc(sym_name, pin_pairs, sym_uid)
        symbols.append(L)
        max_h = max(max_h, half_h)
        devices.append(device_doc(d, b["part"], b["value"], b["pkg"], sym_uid, dev_uid))
        col, row = i % 4, i // 4
        comps.append(component_block(d, b["part"], b["value"], b["pkg"], sym_uid, dev_uid,
                                     sym_name + ".1", 200 + col * 900, -200 - row * 1400, 100 + i))

    out = []
    out += base_symbol
    for L in symbols:
        out += L
    for L in base_footprint:
        out += L
    out += base_device
    for L in devices:
        out += L
    for L in base_blob:
        out += L
    page_out = []
    for i, l in enumerate(page):
        page_out.append(l)
        if l.startswith('{"type":"META"') and not any('"type":"CANVAS"' in x for x in page):
            page_out.append(rec("CANVAS", 1, "CANVAS", {"originX": 0, "originY": 0, "yAxisDirection": "up"}))
    out += page_out
    for L in comps:
        out += L

    Path(out_path).write_text("\n".join(out) + "\n", encoding="utf-8")
    log("写出 %s：%d 个器件 / %d 个符号 / %d 行记录" % (out_path, len(comps), len(symbols), len(out)))
    log("最大半高 %d → 建议行距 %d" % (max_h, max_h * 2 + 200))
    return {"components": len(comps), "symbols": len(symbols), "lines": len(out)}


if __name__ == "__main__":
    tpl = sys.argv[1]
    bom_csv, net_csv, out = sys.argv[2], sys.argv[3], sys.argv[4]
    bom = read_bom(bom_csv)
    nets = read_netlist(net_csv)
    print("BOM %d 项 / 网表 %d 条网络" % (len(bom), len(nets)))
    missing = [b["desig"] for b in bom if b["desig"] not in
               {d for nodes in nets.values() for d, _ in nodes}]
    print("网表里没有的位号（%d）：%s" % (len(missing), ", ".join(missing[:20])))
    board = sys.argv[5] if len(sys.argv) > 5 else ""
    build(Path(tpl).read_text(encoding="utf-8"), bom, nets, out, board=board)
