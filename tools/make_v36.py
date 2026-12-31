#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据终稿-v3.5 → v3.6：落地第三轮评审定下的三件事（贴装策略 + 充电电流）

  * A3/A7：`J4`(键盘 FPC) / `J5`(摄像头 FPC) / `J6`(屏 FPC) 首版 **DNP**
            （买到的排线实物核完上下接与 Pin1 后才能上 SMT；焊盘/走线保留）
  * `U6` TCA8418 保持 **SMT**（WQFN-24 手焊不如贴片稳，且能顺带验 SYS_I2C / KEY_RST）
  * A8：`R32` 由 `453R`(ICHG 1.49A) 改 **`680R`(ICHG ≈1.0A)**，保守适配 1000~3000mAh 电池

用法: python3 tools/make_v36.py [--src 数据终稿-v3.5] [--dst 数据终稿-v3.6]
"""
import argparse
import collections
import csv
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DNP_DESIG = ["J4", "J5", "J6"]
CHG_RES = {"Designator": "R32", "old": "453R", "new": "680R",
           "value": "680R 1%", "notes": "ICHG: 677/680=1.00A (v3.6 首版保守值；定型大电池后换回 453R=1.49A)"}


def read_csv(p):
    with open(p, encoding="utf-8-sig") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


def write_csv(p, head, rows):
    with open(p, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="数据终稿-v3.5")
    ap.add_argument("--dst", default="数据终稿-v3.6")
    a = ap.parse_args()
    src, dst = ROOT / a.src, ROOT / a.dst
    dst.mkdir(parents=True, exist_ok=True)
    logs, errs = [], []

    bh, brows = read_csv(src / "底板-终稿-v3.5-BOM.csv")
    idx = {n: i for i, n in enumerate(bh)}
    dn, rn = idx["Designator"], idx["Mount"]
    for r in brows:
        d = r[dn].strip()
        if d in DNP_DESIG and r[rn].strip() != "DNP":
            r[rn] = "DNP"
            r[idx["Notes"]] = (r[idx["Notes"]] + " | v3.6 首版 DNP：待排线实物核对 Pin1 与上下接后手焊").strip(" |")
            logs.append("底板 %s: Mount SMT → DNP（首版不贴，焊盘走线保留）" % d)
        if d == CHG_RES["Designator"]:
            if r[idx["Part_Number"]].strip() == CHG_RES["old"]:
                r[idx["Part_Number"]] = CHG_RES["new"]
                r[idx["Value_Spec"]] = CHG_RES["value"]
                r[idx["Notes"]] = CHG_RES["notes"]
                logs.append("底板 R32: %s → %s（ICHG 1.49A → 1.00A）" % (CHG_RES["old"], CHG_RES["new"]))
            else:
                errs.append("R32 期望是 %s，实际 %s" % (CHG_RES["old"], r[idx["Part_Number"]]))
    write_csv(dst / "底板-终稿-v3.6-BOM.csv", bh, brows)

    # 网表 / BTB / 映射表原样
    shutil.copy(src / "底板-终稿-v3.5-网表.csv", dst / "底板-终稿-v3.6-网表.csv")
    shutil.copy(src / "核心板-终稿-v3.5-BOM.csv", dst / "核心板-终稿-v3.6-BOM.csv")
    shutil.copy(src / "核心板-终稿-v3.5-网表.csv", dst / "核心板-终稿-v3.6-网表.csv")
    shutil.copy(src / "BTB-针脚定义表-终稿-v3.5.csv", dst / "BTB-针脚定义表-终稿-v3.6.csv")
    shutil.copy(src / "引脚映射表.csv", dst / "引脚映射表.csv")
    shutil.copy(src / "LCSC-位号映射.csv", dst / "LCSC-位号映射.csv")

    # 门禁：确认改动生效 + DNP 数量
    h2, rows2 = read_csv(dst / "底板-终稿-v3.6-BOM.csv")
    i2 = {n: i for i, n in enumerate(h2)}
    dnp = sorted(r[i2["Designator"]].strip() for r in rows2 if r[i2["Mount"]].strip() == "DNP")
    for d in DNP_DESIG:
        if d not in dnp:
            errs.append("%s 不是 DNP" % d)
    if any(r[i2["Designator"]].strip() == "U6" and r[i2["Mount"]].strip() != "SMT" for r in rows2):
        errs.append("U6 应为 SMT")
    print("=== 数据终稿-v3.6 门禁 ===")
    print("  底板 DNP %d 个: %s" % (len(dnp), ", ".join(dnp)))
    r32 = next(r for r in rows2 if r[i2["Designator"]].strip() == "R32")
    print("  R32 = %s（%s）" % (r32[i2["Part_Number"]], r32[i2["Value_Spec"]]))

    (dst / "变更日志-v3.6.md").write_text(
        "# 变更日志 v3.5 → v3.6（首版贴装策略 + 充电电流）\n\n生成器：`tools/make_v36.py`\n\n"
        + "\n".join("- " + l for l in logs)
        + "\n\n网表未变（只改 BOM 的 Part_Number / Value_Spec / Mount / Notes）。\n"
        + "\n## 为什么\n\n"
        + "* `J4/J5/J6` 三个 FPC 座的排线实物还没核 Pin1 与上下接，首版贴片后改线麻烦且易拆坏 0.5mm 塑料座 → DNP；\n"
        + "* `U6 TCA8418` 保持 SMT：WQFN-24 手焊不如贴片稳，且首版正好用它验 `SYS_I2C` 与 `KEY_RST`；\n"
        + "* `R32` 680R → ICHG=677/680≈1.00A：电池容量未定前，1000~3000mAh 都不会超 1C。\n",
        encoding="utf-8")

    if errs:
        print("\n❌ 门禁未通过：")
        for e in errs:
            print("   ", e)
        return 1
    print("\n✔ 门禁通过，产物在 %s" % dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
