#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 tools/gen_eprj3.py 生成的两张原理图落进一个新工程（esp32p4-v33）。

做法：
  * 复制 `~/文档/LCEDA-Pro/projects/esp32p4-v2` 的骨架（.eprj3 索引 + sch/ 两份 .ecfg + panel），
    页面/schematic 的 uuid 全部沿用 → 客户端能直接打开、P1 页面 uuid 不变（f1c4e6c73b2577db）；
  * 不带 pcb/（旧 PCB 属于 v2 底板，避免误用）；
  * 用 `eprj3/gen/P1-<板>.esch2` 覆盖两份 P1.esch2。

用法: python3 tools/deploy_project.py [--proj esp32p4-v33]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = Path.home() / "文档/LCEDA-Pro/projects"
SRC_PROJ = PROJECTS / "esp32p4-v2"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proj", default="esp32p4-v33")
    ap.add_argument("--keep-pcb", action="store_true", help="连 v2 的 pcb/panel 一起复制并保留索引（诊断用）")
    a = ap.parse_args()
    dst = PROJECTS / a.proj
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "sch" / "核心板").mkdir(parents=True)
    (dst / "sch" / "底板").mkdir(parents=True)

    # 索引文件（改名 + 改 name/content）
    idx = json.loads((SRC_PROJ / "esp32p4-v2.eprj3").read_text(encoding="utf-8"))
    idx["name"] = a.proj
    idx["content"] = "ESP32-P4 核心板+底板 v3.3：由 数据终稿-v3.3 生成，内嵌立创官方符号+封装"
    if not a.keep_pcb:
        # v2 的 pcb/panel 不属于 v3.3：从索引里摘掉，也不复制目录
        prof = idx.get("profile") or {}
        for k in ("pcbs", "panels", "blockSymbols"):
            prof.pop(k, None)
        idx["profile"] = prof
        idx["pcb_count"] = 0
    (dst / ("%s.eprj3" % a.proj)).write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")

    # 两份 .ecfg（SCH 文档头 + META）
    for board in ("核心板", "底板"):
        shutil.copy(SRC_PROJ / "sch" / board / ("%s.ecfg" % board), dst / "sch" / board / ("%s.ecfg" % board))
        shutil.copy(SRC_PROJ / "sch" / board / ("%s.evar" % board), dst / "sch" / board / ("%s.evar" % board)) \
            if (SRC_PROJ / "sch" / board / ("%s.evar" % board)).exists() else None
        gen = ROOT / "eprj3" / "gen" / ("P1-%s.esch2" % board)
        shutil.copy(gen, dst / "sch" / board / "P1.esch2")
        print("  %s → %s (%.2f MB)" % (gen.name, dst / "sch" / board / "P1.esch2",
                                       gen.stat().st_size / 1e6))
    if a.keep_pcb:
        for d in ("pcb", "panel"):
            if (SRC_PROJ / d).exists():
                shutil.copytree(SRC_PROJ / d, dst / d)
    print("新工程: %s" % dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
