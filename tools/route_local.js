// B1 第二步：把「两脚都在同一页、且没有碰撞风险」的网络，用正交走线（Z 形）直接连起来，
// 取代原来两根各自独立的短引线；连不了的继续保留短引线 + 网络名。
// 碰撞判据（任一不满足就放弃该网络，保留短引线）：
//   ① 路径上不能压到第三个引脚；
//   ② 不能与已有导线段共线重叠（共线重叠会合网，垂直交叉没关系）；
//   ③ 竖直通道必须落在两个引脚各自的「朝外」侧，不许穿过符号体内。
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

// 引脚坐标
const comps = {}, allPins = [];
const pinIndex = {};                       // "x,y" -> {d, num}
for (const d of designators) {
  const r = await eda.sch_SourcePrimitiveComponent.get({ ...ident, designator: d });
  if (r && r.ok && r.value) {
    comps[d] = { x: r.value.x, y: r.value.y, pins: r.value.pins || [] };
    for (const p of (comps[d].pins)) {
      allPins.push({ x: p.x, y: p.y, d, num: String(p.pinNumber) });
      pinIndex[Math.round(p.x) + ',' + Math.round(p.y)] = { d, num: String(p.pinNumber) };
    }
  }
}
// net -> [ {d,pin} ]
const netPins = {};
for (const d of designators) {
  for (const [pin, net] of Object.entries(pinnets[d] || {})) {
    (netPins[net] = netPins[net] || []).push({ d, pin });
  }
}
const EPS = 0.6;
const segsOfWires = async () => {
  const all = await eda.sch_PrimitiveWire.getAll(ident);
  const arr = (all && all.value ? all.value : all) || [];
  const segs = [];
  for (const w of arr) {
    const L = w.line || [];
    for (let i = 0; i + 1 < L.length; i++) {
      segs.push({ x1: L[i][0], y1: L[i][1], x2: L[i + 1][0], y2: L[i + 1][1], id: w.primitiveId || w.id, net: w.net });
    }
  }
  return segs;
};
const wireAtPin = (segs, p) => segs.filter(s => (Math.abs(s.x1 - p.x) < EPS && Math.abs(s.y1 - p.y) < EPS));
const collinearOverlap = (a, b) => {
  const ah = Math.abs(a.y1 - a.y2) < EPS, bh = Math.abs(b.y1 - b.y2) < EPS;
  if (ah !== bh) return false;                       // 一横一竖 → 只是交叉，不连
  if (ah) {
    if (Math.abs(a.y1 - b.y1) > EPS) return false;
    const [a0, a1] = [Math.min(a.x1, a.x2), Math.max(a.x1, a.x2)];
    const [b0, b1] = [Math.min(b.x1, b.x2), Math.max(b.x1, b.x2)];
    return Math.min(a1, b1) - Math.max(a0, b0) > 1;   // 重叠长度 > 1 才算
  }
  if (Math.abs(a.x1 - b.x1) > EPS) return false;
  const [a0, a1] = [Math.min(a.y1, a.y2), Math.max(a.y1, a.y2)];
  const [b0, b1] = [Math.min(b.y1, b.y2), Math.max(b.y1, b.y2)];
  return Math.min(a1, b1) - Math.max(a0, b0) > 1;
};
const segHitsPin = (seg, p, skip) => {
  // 段是否经过该引脚坐标
  const h = Math.abs(seg.y1 - seg.y2) < EPS;
  if (h) {
    if (Math.abs(p.y - seg.y1) > EPS) return false;
    const lo = Math.min(seg.x1, seg.x2) - EPS, hi = Math.max(seg.x1, seg.x2) + EPS;
    return p.x > lo && p.x < hi;
  }
  if (Math.abs(p.x - seg.x1) > EPS) return false;
  const lo = Math.min(seg.y1, seg.y2) - EPS, hi = Math.max(seg.y1, seg.y2) + EPS;
  return p.y > lo && p.y < hi;
};

let segs = await segsOfWires();
let routed = 0, skipped = {};
const skippedNet = [];
for (const [net, pins] of Object.entries(netPins)) {
  if (pins.length !== 2) continue;
  const [A, B] = pins;
  const ca = comps[A.d], cb = comps[B.d];
  const pa = allPins.find(p => p.d === A.d && p.num === String(A.pin));
  const pb = allPins.find(p => p.d === B.d && p.num === String(B.pin));
  if (!ca || !cb || !pa || !pb) continue;
  const dirA = pa.x < ca.x ? -1 : (pa.x > ca.x ? 1 : 0);
  const dirB = pb.x < cb.x ? -1 : (pb.x > cb.x ? 1 : 0);
  if (!dirA || !dirB) { skipped['noDir'] = (skipped['noDir'] || 0) + 1; continue; }
  const STEP = 150;
  let mx;
  if (dirA === dirB) mx = dirA > 0 ? Math.max(pa.x, pb.x) + STEP : Math.min(pa.x, pb.x) - STEP;
  else {
    const inside = (m) => ((m - pa.x) * dirA > EPS) && ((m - pb.x) * dirB > EPS);
    const mid = (pa.x + pb.x) / 2;
    if (!inside(mid)) { skipped['noChannel'] = (skipped['noChannel'] || 0) + 1; continue; }
    mx = mid;
  }
  mx = Math.round(mx / 10) * 10;
  const pts = [[pa.x, pa.y], [mx, pa.y], [mx, pb.y], [pb.x, pb.y]];
  // 去掉零长段
  const P = [pts[0]];
  for (let i = 1; i < pts.length; i++) {
    const q = P[P.length - 1];
    if (Math.abs(pts[i][0] - q[0]) > EPS || Math.abs(pts[i][1] - q[1]) > EPS) P.push(pts[i]);
  }
  const newSegs = [];
  for (let i = 0; i + 1 < P.length; i++) newSegs.push({ x1: P[i][0], y1: P[i][1], x2: P[i + 1][0], y2: P[i + 1][1] });
  // ① 压到别的引脚？
  let bad = false;
  for (const s of newSegs) {
    for (const p of allPins) {
      if (p === pa || p === pb) continue;
      if (segHitsPin(s, p)) { bad = true; break; }
    }
    if (bad) break;
  }
  if (bad) { skipped['hitsPin'] = (skipped['hitsPin'] || 0) + 1; skippedNet.push(net); continue; }
  // ② 与已有导线共线重叠？
  const sa = wireAtPin(segs, pa), sb = wireAtPin(segs, pb);
  const dropIds = new Set([...sa, ...sb].filter(s => s.id).map(s => s.id));
  const others = segs.filter(s => !dropIds.has(s.id));
  for (const s of newSegs) {
    for (const o of others) if (collinearOverlap(s, o)) { bad = true; break; }
    if (bad) break;
  }
  if (bad) { skipped['overlap'] = (skipped['overlap'] || 0) + 1; skippedNet.push(net); continue; }
  // 执行：删两根短引线 → 加 Z 形折线
  if (dropIds.size) { try { await eda.sch_PrimitiveWire.delete([...dropIds]); } catch (e) {} }
  const res = await eda.sch_SourcePrimitiveWire.add({ ...ident, line: P, net });
  if (res && res.ok) { routed++; segs = segs.filter(s => !dropIds.has(s.id)); for (const s of newSegs) segs.push(s); }
  else { skipped['addFail'] = (skipped['addFail'] || 0) + 1; skippedNet.push(net); }
  if (routed % 20 === 0) await new Promise(r => setTimeout(r, 200));
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId, timeoutMs: 180000 });
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
return { routed, skipped, skippedSample: skippedNet.slice(0, 10) };
