# 04 · 从 CSV 生成 `.eprj3` 并做网表回归（已完成，2026-12-30）

> 结论：`eprj3/esp32p4-v2/` 是一个**自包含、离线可复现**的嘉立创 EDA 专业版工程（4.1.140），
> 两张原理图各自按 `数据终稿-v2/` 生成，用编辑器**自己导出的 Protel2 网表**回比 CSV：
>
> | 板 | 器件 | 网络 | 节点 | 与 CSV 一致 |
> |---|---|---|---|---|
> | 核心板 | 73 | 88 | 364 | **88/88 网络、364/364 节点** |
> | 底板 | 90 | 116 | 445 | **116/116 网络、445/445 节点** |
>
> 证据：`eprj3/校验/校验结果.txt`、两份 Protel2 原文本。
> 未登录、未联网（`HALF_OFFLINE`），走的是 `docs/03` 里的 **B 路线**（离线源文本）。

## 一、四步流水线

| 步 | 干什么 | 命令 / 文件 |
|---|---|---|
| 1 | 建空工程（一张空图页当模板） | CLI：`createProject('esp32p4-v2', …, 'eprj3')` → `open --path <.eprj3>` → `dmt_Schematic.createSchematic()` ×2 + `modifySchematicName` |
| 2 | CSV → 原理图源文本 | `python3 tools/gen_esch2.py <空P1.esch2模板> <BOM.csv> <网表.csv> <输出 P1.esch2> [板名]` |
| 3 | 每个引脚挂网络名 | `aix` 无关：`lceda-pro invoke --code-file tools/add_nets.js --args <designators/pinnets/sch>` |
| 4 | 回归 | 导出 Protel2 → `python3 tools/verify_netlist.py <protel2.txt> <网表.csv>`（退出码 0 才算过） |

`gen_esch2.py` 做的事：解析 BOM + 网表 → 每个位号生成 1 个 SYMBOL（矩形本体 + 引脚，**引脚号取自网表节点**）、
1 个 DEVICE、1 条 COMPONENT + 一串 ATTR，全部按 4.1.140 实测记录字段写；
板子自带的图纸符号（`Drawing-Symbol_A4`）的 SYMBOL/FOOTPRINT/DEVICE/BLOB 段直接沿用模板。

`add_nets.js` 做的事：逐个位号 `sch_SourcePrimitiveComponent.get` 拿引脚坐标 →
`sch_SourcePrimitiveWire.add({line:[[x,y],[x±25,y]], net: 网络名})`。
**连通靠网络名**（每段导线带 `net`，同名即同网），不是靠图形真接通——所以 364/445 根 stub 都有效。

## 二、踩坑清单（全部本机实测）

1. **`open --headless true` 在本机报 `BRIDGE_NOT_READY`**（`command space not ready in render`）。
   必须 `export DISPLAY=:99`（Xvfb 已在跑）+ **`open --no-headless true`** 才行。CLI 的
   `open` 会拉起无头窗口，20 秒等不到命令空间就放弃，进程却留在那儿——下次先 `pkill` 再开。
2. **`lib_Symbol.updateDocumentSource` 在离线会话恒返回 `false`**：连「拿客户端自己生成的骨架源码
   原样写回」都是 `false`，`openInEditor` 也拿不到 tabId。⇒ **不能靠库 API 造符号**，只能写 `.esch2` 源文本。
3. **`sch_SourcePrimitiveComponent.add` 用工程库器件会失败**：`符号 xxx 没有可用 PART（parts=0）`
   —— 离线 `lib_Symbol.create` 建出来的是空符号。而**系统库离线只有极少量缓存器件**
   （搜 `ESP32-P4NRW32X` / `TLV62569DDCR` / `W25Q256JVFIQ` 全是 0 命中），覆盖不了我们的 BOM。
4. **`"Convert to PCB": "no"` 的器件不进网表**。这是隐形门：第一版 73 个器件全在，编辑器
   `get` 也能读到，但 `sch_Netlist.getNetlist('JLCEDA')` 里 `components: {}` 是空的；
   把该属性改成 `yes` 后立刻变成 73 个。**DEVICE META 和 COMPONENT 的 ATTR 两处都要改。**
5. **位号在两块板重名 → uuid 撞**。符号/器件/图元的 id 若只用位号做种子，核心板的 `U3`（W25Q256）
   和底板的 `U3`（DW01A）会得到同一个 uuid，编辑器把两个符号**合并**成一个 8 脚、2 个 PART 的怪符号，
   底板少 7 个引脚进网表。⇒ 所有 uuid/id 种子必须**带板名前缀**（脚本里 `BOARD` 变量）。
6. **`sch_Netlist.getNetlist()` 是「当前激活图页」的网表**：`openDocument(页 uuid)` 哪页给哪页。
   页面切换后要 `waitForAllDocsConsistent`。
7. **Protel2 段落格式**是四段式：`(` / 网络名 / `位号-脚 ...`（每行可多列）/ `)`。
   按 `( 网络名` 一行解析会得到 0 条网络。
8. **工程树异步**：项目刚打开那几十秒，`getAllSchematicsInfo()` 可能返回空数组或 `undefined`
   （脚本里 `s.page[0].uuid` 会 `TypeError`）。`waitForReady` 之后仍要**轮询重试**。

## 三、还没做的

- **封装（Footprint）**：器件目前 `Footprint` 为空、`Convert to PCB: yes`。
  要把工程用去画 PCB，得补封装：要么登录一次把库原子落盘成离线资产（`docs/03` 的 **C 路线**），
  要么继续用脚本生成 parametric 封装（QFN104/LGA-109/DF40C 这些是硬活，且**焊盘尺寸必须人工复核**）。
- **PCB**：`pcb/核心板-PCB.epcb2` 还是空文件（底板那块 `createPcb()` 当时返回 undefined，未建）。
- **导线是 stub**：每脚只有 25 单位的小短线、靠网络名连通。想让人打开就能看懂/直接布板，
  需要一次真正的布线排布（这一步纯排版，可脚本化）。

## 四、文件清单

```
tools/gen_esch2.py        CSV → 原理图源文本（含 docs 里所有坑的处理）
tools/add_nets.js         给引脚挂网络名出线（lceda-pro invoke 的 code-file）
tools/verify_netlist.py   Protel2 网表 vs CSV 逐网络比对（退出码即结论）
eprj3/esp32p4-v2/         生成的工程（.eprj3 + sch/核心板 + sch/底板 + pcb + panel）
eprj3/校验/               Protel2 原始网表 + 校验结果
```
