# 核心板 + 底板（ESP32-P4 + Air780E）项目档案

> 长期项目。**唯一事实来源 = `数据终稿-v2/` 六份 CSV**；本文与 `docs/` 只是说明与结论，不改数据。

**本仓库是什么**：一套「可换核心板 + 外设底板」硬件方案的**设计数据包**（PinMap / BOM / 网表 / BTB 针脚定义）
与配套的核对文档，全部经过「四道门」自动校验（结果全 0，命令见第三节）；
外加**由这份 CSV 离线脚本生成、可复现的嘉立创 EDA 专业版工程** `eprj3/esp32p4-v2/`
（两张原理图：核心板 73 器件 / 88 网 / 364 节点，底板 90 器件 / 116 网 / 445 节点，
用编辑器自己导出的 Protel2 网表回比 CSV **100% 一致**，见 `docs/04`）。

**本仓库不是什么**：**没有封装、没有布线的 PCB**（`pcb/*.epcb2` 还是空文件，器件 `Convert to PCB: yes` 但
Footprint 为空），**没有打样**；请当设计参考看，不要直接投板。

## 一、这是什么

「可换核心板 + 外设底板」两板架构，目标：换主控/换屏/换摄像头/加插槽时只动一块。

| 板 | 核心规格 |
|---|---|
| **核心板** | ESP32-P4NRW32X（QFN104/105 焊盘，32MB PSRAM）+ TLV62569（3V3→VDD_HP 1.2V）+ W25Q256（32MB Flash）+ **ESP32-C6-MINI-1U**（WiFi6+BLE，SDIO 接 P4）+ 40M/32.768k 晶振 |
| **底板** | TPS63020 升降压（VBAT→3V3）+ **TP4056** 充电 + DW01A/8205 电池保护 + **Air780E** 4G（VBAT 直供）+ TPS22918（3V3→3V3_PERIPH）+ TCA8418 键盘扫描 + USBLC6-2/SRV05-4 ESD + Type-C + ST7305 屏座 + MIPI 摄像头座 |
| **互联** | 2 × **DF40C-50DP/DS**（0.4mm, 50P×2 = 100 针）：BTB1 = 高速（CSI/DSI/USB）+ 3V3，BTB2 = 控制/I2C/SPI/4G/电源使能 |

**电源约定（SoM 铁律）**：BTB 只传一路 3V3（8 针，64 针位里 8 针）。内核 1.2V、VDDO_FLASH 3V3、VDDO_PSRAM、VDDO_3(2.5V)、VDDO_4 全部由核心板自产 → **换主控不改底板**。

## 二、文件清单（`数据终稿-v2/`，六份，已冻结）

| 文件 | 行数 | 内容 |
|---|---|---|
| `ESP32-P4-PinMap-终稿-v2.csv` | 105 | P4 全部焊盘：脚号/名称/类型/供电域/用途/终点/备注 |
| `核心板-BOM-终稿-v2.csv` | 73 件 | 位号/料号/规格/封装/数量/贴装(SMT·DNP)/备注 |
| `核心板-网表-终稿-v2.csv` | 282 行 / **88 网** | 三元组 `Net,Node A,Node B,Note` |
| `BTB-针脚定义表-终稿-v2.csv` | 100 针 | 两板对接：针号/网络/核心侧终点/底板侧终点/类型 |
| `底板-BOM-终稿-v2.csv` | 90 件（88 电 + 2 外购件） | 同上格式（多一列 No） |
| `底板-网表-终稿-v2.csv` | 344 行 / **116 网** | 三元组 |

## 三、当前状态（2026-12-27 冻结）

**四道校验门全部为 0**（可复现命令）：

```bash
cd 数据终稿-v2
# 校验器来自 hermes_skills 仓库的 pcb-design-data-package 技能
python3 <hermes_skills>/pcb-design-data-package/scripts/validate_design_package.py \
  --core-bom 核心板-BOM-终稿-v2.csv --core-net 核心板-网表-终稿-v2.csv \
  --carrier-bom 底板-BOM-终稿-v2.csv --carrier-net 底板-网表-终稿-v2.csv \
  --external ANT1 ANT2
```

```
[核心板] 网络 88  脚位 364  BOM 73 → 1) 短路 0  2) 被动件缺脚 0  3) 位号差异 0
[底板]   网络 116 脚位 445  BOM 90 → 1) 短路 0  2) 被动件缺脚 0  3) 位号差异 0
  4) BTB 不一致针数 = 0   (100 针侧 vs 100 针侧)
✅ 四道门全部为 0，可以出文件
```

其它已完成的核对见 `docs/01-核对报告.md`（含对照 ESP32-P4 官方手册的 105 脚逐脚比对）。
仍待处理 / 待确认的见 `docs/02-待决与风险清单.md`。
生成 `.eprj3` 的路线取舍见 `docs/03-决策-离线A与B.md`。
**投板前的电气自检清单见 `docs/05-电气自检清单.md`**（`python3 tools/audit_elec.py 数据终稿-v2` 可跑其中的 27 项自动检查：当前 ✅18 / ⚠️10 / ❌1）。

## 三·补、已生成的 `.eprj3` 与网表回归（2026-12-30，走 B 路线离线源文本）

```
tools/gen_esch2.py      CSV → 原理图源文本（SYMBOL/DEVICE/COMPONENT 记录，不登录）
tools/add_nets.js       给每个引脚挂「带网络名的出线」（lceda-pro invoke 的 code-file）
tools/verify_netlist.py 编辑器导出的 Protel2 网表 vs CSV，逐网络比对（退出码=结论）
eprj3/esp32p4-v2/       工程本体：两张原理图 + 空 PCB + panel
eprj3/校验/             两份 Protel2 原始网表 + 校验结果
```

```bash
# 复现（先生成源文本，再用 CLI 开工程跑 add_nets.js，最后校验）
python3 tools/gen_esch2.py <空图页模板 P1.esch2> 数据终稿-v2/核心板-BOM-终稿-v2.csv \
        数据终稿-v2/核心板-网表-终稿-v2.csv <工程>/sch/核心板/P1.esch2 核心板
python3 tools/make_nets_args.py 数据终稿-v2/核心板-网表-终稿-v2.csv 核心板 > nets.json
lceda-pro invoke --session $S --code-file tools/add_nets.js   --args "$(cat nets.json)"
lceda-pro invoke --session $S --code-file tools/export_protel2.js --args '{"pageUuid":"<图页uuid>"}' > out.json
python3 tools/verify_netlist.py 核心板-Protel2网表.txt 数据终稿-v2/核心板-网表-终稿-v2.csv
```

实测结果（见 `eprj3/校验/校验结果.txt`）：

| 板 | 器件 | 网络 | 节点 | 与 CSV |
|---|---|---|---|---|
| 核心板 | 73 | 88 | 364 | 完全一致 88/88 |
| 底板 | 90 | 116 | 445 | 完全一致 116/116 |

坑（`Convert to PCB` 那道隐形门、两板位号重名撞 uuid、headless 需 Xvfb 等）都在 `docs/04`。

## 四、下一步（按顺序）

1. ~~生成核心板 `.eprj3` / 底板 `.eprj3`~~ ✅ 2026-12-30 已完成并网表回归
2. **封装**：器件目前 Footprint 为空 → 要么登录一次把库原子落盘（docs/03 的 C 路线），
   要么用脚本生成 parametric 封装（焊盘尺寸必须人工复核）
3. 导线整理：现在每脚只有 25 单位 stub（靠网络名连通），想直接布板要先排布
4. 8 个「改版回归」任务（换屏 / 换摄像头 / 换 4G / 换核心板 / 挪 DNP …）
5. 打样（还没到这一步）

## 五、存档约定（长期项目）

- **`数据终稿-v2/` 只读**：任何改动先另存为 `数据终稿-v3/`，并在 `docs/` 写一条变更记录（原值→新值 + 依据）。**不许原地改终稿**。
- 每次核对结论写进 `docs/NN-<主题>.md`，编号递增，不覆盖旧文件。
- 本目录用 git 跟踪（`git log` 即变更史）。
- 关键外部资料副本放在 `docs/参考/`（P4 手册文本等），避免链接失效。

## 六、外部依赖（作者本机路径，仅作参考）

| 东西 | 位置 |
|---|---|
| 嘉立创 EDA 专业版 CLI（4.1.140，headless 可用） | 技能 `lceda-cli`（安装与踩坑都在里面） |
| 踩坑记录 | 技能 `lceda-cli` |
| 设计数据包四道门校验器 | 技能 `pcb-design-data-package` 的 `scripts/validate_design_package.py` |
| ESP32-P4 官方手册（中文，95 页文本） | 见 `docs/01-核对报告.md` 里的下载地址；节选文本在 `docs/参考/` |

相关技能仓库：[hermes_skills](https://github.com/congxinjie/hermes_skills)（`pcb-design-data-package`、`lceda-cli`、`pcb-keypad-reverse-engineering`）
