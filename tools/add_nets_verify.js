// 加网络线 + 自查补漏（add_nets.js 的加强版）
// 背景：eda.sch_SourcePrimitiveWire.add 会偶发"返回 ok 但没真写进去"（v3.3 底板 568 根只落 553 根）。
// 做法：先按 args 加一遍 → 读回全部导线，看每个引脚坐标上有没有导线端点 → 没落上的再补，最多 3 轮。
const { designators, pinnets } = __CLI__.args;
const schName = __CLI__.args.sch || '核心板';
await eda.dmt_Project.waitForReady(undefined, 30000);
let schem = [];
for (let i = 0; i < 20; i++) {
  schem = (await eda.dmt_Schematic.getAllSchematicsInfo()) || [];
  if (schem.length >= 2) break;
  await new Promise(r => setTimeout(r, 1000));
}
const pi = (await eda.dmt_Project.getCurrentProjectInfo()) || {};
const projectId = pi.uuid;
let pageUuid = null;
for (const s of schem) if (s.name === schName) { pageUuid = ((s.page || [])[0] || {}).uuid; break; }
if (!pageUuid) throw new Error('找不到页面 ' + schName + '/P1');
const tab = await eda.dmt_EditorControl.openDocument(pageUuid);
if (tab) { try { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000); } catch (e) {} }
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });

const ident = { projectId, schematicName: schName, pageName: 'P1' };

// 收集全部引脚（位号 → [{pinNumber,x,y}]）
const comps = {};
const allPins = [];
for (const d of designators) {
  const r = await eda.sch_SourcePrimitiveComponent.get({ ...ident, designator: d });
  if (r && r.ok && r.value) {
    comps[d] = { x: r.value.x, y: r.value.y, pins: r.value.pins || [] };
    for (const p of (r.value.pins || [])) allPins.push({ x: p.x, y: p.y, ref: d, num: String(p.pinNumber) });
  }
}
// 引线长度必须短于"同方向上最近的另一个引脚"，否则会踩到邻居（U12 引脚是 10mil 间距）
const nearestGap = (pin, dir) => {
  let best = Infinity;
  for (const q of allPins) {
    if (q.ref === pin.ref && q.num === pin.num) continue;
    if (Math.abs(q.y - pin.y) > 0.6) continue;
    const dx = (q.x - pin.x) * dir;
    if (dx > 0.6 && dx < best) best = dx;
  }
  return best;
};
const stubLen = (pin, dir) => {
  const gap = nearestGap(pin, dir);
  for (const c of [20, 15, 10, 7.5, 5, 3.5, 2.5]) if (c < gap - 1) return c;
  return 2.5;
};

const eq = (a, b) => Math.abs(a - b) < 0.51;
async function wireEndpoints() {
  const all = await eda.sch_PrimitiveWire.getAll(ident);
  const arr = (all && all.value ? all.value : all) || [];
  const ends = new Map();                        // "x,y" → net
  for (const w of arr) {
    const L = w.line || [];
    for (let i = 0; i + 1 < L.length; i += 2) ends.set(Math.round(L[i]) + ',' + Math.round(L[i + 1]), String(w.net));
  }
  return { ends, total: arr.length };
}

async function pass(addMissing) {
  let added = 0, failed = [], missing = 0;
  const { ends } = await wireEndpoints();
  for (const d of designators) {
    const c = comps[d];
    if (!c) { failed.push(d + ':nocomp'); continue; }
    for (const pin of c.pins) {
      const net = (pinnets[d] || {})[String(pin.pinNumber)];
      if (!net) continue;
      const key = Math.round(pin.x) + ',' + Math.round(pin.y);
      if (ends.has(key)) continue;               // 已经有导线端点
      missing++;
      if (!addMissing) continue;
      const dir = pin.x < c.x ? -1 : (pin.x > c.x ? 1 : -1);
      const len = stubLen(pin, dir);
      const res = await eda.sch_SourcePrimitiveWire.add({ ...ident, line: [[pin.x, pin.y], [pin.x + dir * len, pin.y]], net });
      if (res && res.ok) added++; else failed.push(d + '-' + pin.pinNumber + ':' + (res && res.error && res.error.code));
    }
  }
  await eda.sch_SourceDocument.waitForPersistReady({ projectId, timeoutMs: 120000 });
  await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
  return { missing, added, failed: failed.slice(0, 8) };
}

const rounds = [];
rounds.push(await pass(true));                 // 第一遍：全量加
for (let i = 0; i < 3; i++) {
  const chk = await pass(false);
  rounds.push({ checkMissing: chk.missing });
  if (chk.missing === 0) break;
  rounds.push(await pass(true));               // 补漏
}
const final = await pass(false);
const { total } = await wireEndpoints();
return { pageUuid, rounds, finalMissing: final.missing, wires: total };
