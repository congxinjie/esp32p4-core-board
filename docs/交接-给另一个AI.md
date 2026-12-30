# 交接说明：ESP32-P4 核心板 + 底板（第一次用 AI + 嘉立创EDA 专业版画板）

> 用途：请另一个 AI 审我当前的方向、步骤和待决问题，给改进建议。
> 原则：下面每一条都标了「已验证（有实测输出）」或「未验证（只是判断）」。

## 1. 一句话背景

我（本科生，第一次用这种方式画 PCB）在做一块 **ESP32-P4 核心板 + 底板**（类似手机：核心板 = SoM，底板 = 载板）。
数据（引脚/网络）由之前的 AI 会话逐脚对 ESP32-P4 手册整理成 CSV，再由脚本离线生成嘉立创 EDA 专业版工程 `.eprj3`，
现在走到「取官方器件库、换真符号/封装」这一步，PCB 一点没画。

**目标产品**：ESP32-P4 主控 + 4G（Air780E）+ WiFi6（ESP32-C6 模组）+ 屏/摄像头（MIPI）+ 键盘矩阵 + 音频，
两板用两个 DF40C-50（0.4mm，共 100 针）BTB 对接。后续要求：换屏/换摄像头/换核心板不用重画底板。

## 2. 现状：已完成且验证过

| 项 | 状态 | 证据 |
|---|---|---|
| 设计数据包 `数据终稿-v2/` | 6 份 CSV：PinMap、核心板 BOM(73)、核心板网表(88 网/364 节点)、底板 BOM(90)、底板网表(116 网/445)、BTB 针脚表(100 针) | 四道门（短路/位号差/BTB 针数/单节点）全 0 |
| `.eprj3` 工程 | `esp32p4-v2`：两张原理图（核心板 73 器件 + 底板 90 器件），器件含内嵌方块符号（只有脚号），每脚一根 25 单位带网名短线 | `format validate` 0 error |
| **网表回归** | 用编辑器导出的 Protel2 网表与 CSV 逐网络比对：**核心板 88/88、底板 116/116 完全一致** | `tools/verify_netlist.py`，最近一次在 4.1.148 上重跑通过 |
| 立创料号映射 | 56 个唯一键 → C 号全有解；145/163 位号已配号（余 16 测试点 + 2 外购天线） | `LCSC映射-候选-v1.csv`、`docs/06` |
| 官方库源文本 | 56 组 `*_sym.esch2` + `*_fp.efp2`（官方符号/封装原文，未改）已存档 | `eprj3/库/src/` 3.1 MB |
| 工具链 | `lceda-pro` CLI 4.1.148（已登录在线库）、Xvfb :99、python 脚本全套 | `tools/`、`docs/04` |

仓库（公开，可读）：`github.com/congxinjie/esp32p4-core-board`（数据包 + 工程 + docs/01–06 + tools），
技能库 `github.com/congxinjie/hermes_skills`（lceda-cli / pcb-design-data-package 等 19 个技能）。

## 3. 已验证的硬约束（踩过的坑，会决定流程）

1. **CLI 必须 `export DISPLAY=:99`（Xvfb）+ `open --no-headless true`**；`--headless true` 必报 `BRIDGE_NOT_READY`。
2. **登录后默认模式变 ONLINE**：`open --path <本地.eprj3>` 会**静默**停在起始页（不报错，`getCurrentProjectInfo()` 返回 undefined）。必须显式 `--mode half_offline`。
3. **器件库 API 只在 ONLINE 会话真生效**：半离线会话里 `lib_Device.getByLcscIds()` 返回 `undefined`（静默空），`lib_Device.search` 只返回缓存里不相干的件。
   现在做法：开一个 ONLINE 裸编辑器会话专门查库/取源文本，另一个 HALF_OFFLINE 会话写工程。
4. **符号库写接口不可用**（`lib_Symbol.updateDocumentSource` 恒返回 false）→ 只能走「自己写 `.esch2` 源文本 + 内嵌 SYMBOL/DEVICE 记录」的离线路线。
5. `.esch2` 记录格式：`{"type":…,"ticket":n,"id":…}||{…}|\n`；模板取自客户端自己存空页。
6. 编辑器导出的 Protel2 网表是四行式（`(` / 网名 / `位号-脚` / `)`），是回归判据的权威来源。
7. 两板位号会重名（核心板 U3=Flash，底板 U3=DW01A）→ 生成器 uuid 必须加板名前缀，否则编辑器会把两个符号合并成一个。
8. 页面 uuid 会随版本变化，脚本不要硬编码（用 `dmt_Schematic.getAllSchematicPagesInfo()` 现查）。

## 4. 当前待决问题（希望重点评审）

### A. 6 个器件选型/封装冲突（刚刚取库发现的）

| # | 位号 | 冲突 | 我的倾向 |
|---|---|---|---|
| 1 | 核心板 U3 Flash | BOM 写 `W25Q256JVFIQ` + SOIC-8，但立创库该型号是 **SOIC-16-300mil（16 脚）**，图上只有 8 脚 | 换 `MX25L25635FZ2I-10G` C382735（WSON-8 256Mb）或降 128Mb SOIC-8 |
| 2 | 核心板 U2 内核降压 | BOM 写 `TLV62569DDCR`（实为 SOT-563 6 脚），图上用 5 脚 SOT-23-5 | 改 `TLV62569DBVR` C141836（SOT-23-5） |
| 3 | 核心板 L1 | 要求 2.2uH ≥2A，但 2520 封装库里最高 1.9A/2.6A(sat) | 接受 1.9A 或放到 3015/4020 |
| 4 | SW1/SW2 ×3 | `TS-1187A` 实际 5.1×5.1mm，BOM 写 3×4mm | 选 C318887（高 2.5mm） |
| 5 | 底板 J5 | 库里 `1-1734248-5` 是 15P/1mm，BOM 当 0.5mm FPC 用 | 待按排线确认 |
| 6 | 底板 J4 | 18P 0.5mm 有卧贴下接/卧贴抽屉/交错脚立贴三种 | 暂选卧贴下接 |

### B. 网表引脚标识与库符号不一致（换符号前必须先建映射表）

- TPS63020 / TCA8418 / ES8311 / NS4150B：我们网表用**引脚名**（EN/FB/COL0/AVDD…），库符号用**数字**（1–15 / 1–25 / 1–21 / 1–8）。
  可用库 `getGeometry` 的 `pinName↔pinNumber` 自动建映射。
- NANO-SIM (J3)：我们用数字 1/2/3/5/7，库里是 C1/C2/C3/C5/C6/C7/7/8/9/10（7 号脚用途未确认）。
- TYPE-C-16P (J8)：我们叫 `SHIELD`，库里外壳脚是 1/2/3/4。
- 其余 139 个位号的数字引脚与库符号全对得上（含 ESP32-P4 104 脚、DF40C 两组 50 脚）。

### C. 电气清单里未解决的项（`docs/05-电气自检清单.md`，自动 27 项：✅18/⚠️10/❌1）

- **C1** TP4056 无 Power-Path：充电时系统负载与电池共用 BAT 节点，4G 突发 2A 会抢充电电流 → 要么换带路径管理的充电 IC，要么充电时用 PWR_EN 关 4G。
- **C2（高危）** DW01A 的 GND 脚接 `BAT_NEG`，CS 脚经 R22 接 `GND` → 只有「系统 GND == 8205 低侧输出 P-」时保护才成立；若 GND 就是 BAT_NEG，则保护 MOS 被短接、保护完全失效。
- **A2** ESP32-P4 的 `FB_DCDC`（U1-78）经 R15 串进 DCDC 反馈网络 → R15 是否应为 0Ω。
- **D3** 14 条 MIPI 差分网络没有任何专用 ESD。
- **D4** `4G_VBUS` 是 R26 从 VBAT 串过来的（Air780E 该脚用途待确认）。
- **D5** TPS22918 只连了 1/2/3/6 脚。
- 底板 3V3 只有 4 颗电容、VBAT 只有 6 颗电容（4G 突发 2A）。

## 5. 接下来的计划（请评审顺序是否正确）

1. 拍板 A 的 6 项 → 更新 BOM/CSV；
2. 生成 `引脚映射表.csv`（pinName→pinNumber），把 6 个器件的脚号改成库里的；
3. 把 `eprj3/库/src/` 的官方符号+封装内嵌进工程库，替换方块符号，按映射重挂网名；
4. 回归 `verify_netlist.py` 必须仍是 88/88 + 116/116 → 跑 ERC → padcheck（焊盘重叠/板边）；
5. 定设计规则（层数、100Ω MIPI 差分、4G 天线 50Ω 净空）→ 预布局（先放结构件：Type-C、BTB、天线座、按键、FPC）→ 布线 → DRC；
6. **第一次打样先做小板**（核心板最小系统 或 底板电源+4G），上电验证后再合整板。

## 6. 想请你回答的问题

1. 上面第 5 节的**顺序有没有错**？有没有该提前做而现在在做的事（比如先把电源树/上电时序算清楚再动符号，或先做 4 层叠层规划）？
2. **两板 100 针 0.4mm BTB + QFN-104** 对第一次打板是不是风险过高？该不该把第一版砍成单板（只核心板 or 只底板电源+4G）？
3. **C1（无 Power-Path）** 在 4G 2A 突发 + TP4056 1A 的场合，最小代价的正确做法是什么？（换 IC？加理想二极管？软件限制？）
4. **C2 的 DW01A + 8205A 低侧保护**：CS 到底该接哪、系统 GND 与 P- 的关系怎么画才不会把保护短死？请给出正确的连接方式。
5. **ESP32-P4 的 FB_DCDC/EN_DCDC 与外部 3.3V→1.2V 降压的关系**：既然 P4 内部有 DCDC，我们外挂 TLV62569 给内核供电是否重复/错误？正确接法是什么？
6. 引脚映射与符号替换流程有没有更稳的做法（例如直接让 EDA 的「器件标准化/替换」来做，而不是我脚本改源文本）？
7. 还有哪些「第一次画板会死在这里」的门禁是我现在没有的？

## 7. 关键文件索引

```
~/核心板/
  docs/01-核对报告.md            数据包与 ESP32-P4 手册逐脚核对
  docs/02-待决与风险清单.md
  docs/03-决策-离线A与B.md       .eprj3 生成的三条路线对比（B 离线源文本 / C 登录取库）
  docs/04-生成eprj3实录.md       五个坑 + 流水线命令
  docs/05-电气自检清单.md        投板前门禁（自动 27 项 + 人工 20 项）
  docs/06-取库与料号映射.md      本轮：56/56 键、6 个待决、6 个引脚标识冲突
  数据终稿-v2/*.csv              6 份数据 + LCSC映射-候选-v1.csv
  eprj3/库/src/                  56 组官方符号/封装源文本
  tools/gen_esch2.py             CSV → .esch2（模板驱动）
  tools/make_nets_args.py / add_nets.js   逐脚带网名出线
  tools/export_protel2.js / verify_netlist.py   网表导出 + 回归
  tools/audit_elec.py            电气自动检查（✅18/⚠️10/❌1）
~/文档/LCEDA-Pro/projects/esp32p4-v2/   实际工程（.eprj3 文件夹格式）
```

复现命令：

```bash
export DISPLAY=:99
lceda-pro open --path ~/文档/LCEDA-Pro/projects/esp32p4-v2/esp32p4-v2.eprj3 \
               --no-headless true --mode half_offline      # 写工程用
lceda-pro open --mode online --no-headless true            # 查库/取符号封装用
python3 tools/verify_netlist.py <protel2导出.txt> 数据终稿-v2/核心板-网表-终稿-v2.csv
python3 tools/audit_elec.py 数据终稿-v2
```
