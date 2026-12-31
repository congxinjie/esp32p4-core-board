// 给「未使用引脚」打 No-Connect 标记（代替 NC_* 短线）
// args: { sch: '核心板', ncPins: { 'U5': ['14'], 'U1': ['2','3',...] } }
// 依据 eda.sch_SourcePin.setNoConnect（4.1.116+）：No-Connect 是引脚的图页覆盖属性，
// 只作用于这个器件实例，不会改动符号模板（所以同符号其他实例不受影响）。
const { ncPins } = __CLI__.args;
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
let done = 0;
const missing = [], failed = [];
for (const d of Object.keys(ncPins)) {
  const r = await eda.sch_SourcePrimitiveComponent.get({ ...ident, designator: d });
  if (!r || !r.ok || !r.value) { missing.push(d + ':' + (r && r.error && r.error.code)); continue; }
  const c = r.value;
  const pinMap = new Map((c.pins || []).map(p => [String(p.pinNumber), p.pinId]));
  for (const pn of ncPins[d]) {
    const pinId = pinMap.get(String(pn));
    if (!pinId) { missing.push(d + '.' + pn); continue; }
    const res = await eda.sch_SourcePin.setNoConnect({ ...ident, primitiveId: c.primitiveId, pinId, noConnect: true });
    if (res && res.ok) done++; else failed.push(d + '.' + pn + ':' + (res && res.error && res.error.code));
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId, timeoutMs: 120000 });
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
return { pageUuid, marked: done, failedCount: failed.length, failed: failed.slice(0, 8), missing: missing.slice(0, 8) };
