// 33) 开页面 → 每个引脚加带网络名的出线 → 读网表
const { designators, pinnets } = __CLI__.args;
const schName = __CLI__.args.sch || '核心板';
await eda.dmt_Project.waitForReady(undefined, 30000);
let schem = [];
for (let i = 0; i < 20; i++) {
  schem = (await eda.dmt_Schematic.getAllSchematicsInfo()) || [];
  if (schem.length >= 2) break;
  await new Promise(r => setTimeout(r, 1000));
}
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
const page = (pages || []).find(p => p.name === 'P1' && String(p.parentSchematicUuid || '').length);
let pageUuid = null;
for (const s of schem) {
  if (s.name === schName) { pageUuid = ((s.page || [])[0] || {}).uuid; break; }
}
if (!pageUuid) throw new Error('找不到页面 ' + schName + '/P1');
const tab = await eda.dmt_EditorControl.openDocument(pageUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });

const ident = { projectId, schematicName: schName, pageName: 'P1' };
let added = 0; const failed = [], missing = [];
for (const d of designators) {
  const r = await eda.sch_SourcePrimitiveComponent.get({ ...ident, designator: d });
  if (!r || !r.ok) { missing.push(d + ':' + (r && r.error && r.error.code)); continue; }
  const comp = r.value;
  for (const pin of (comp.pins || [])) {
    const net = (pinnets[d] || {})[String(pin.pinNumber)];
    if (!net) continue;
    const dir = pin.x < comp.x ? -1 : (pin.x > comp.x ? 1 : -1);
    const res = await eda.sch_SourcePrimitiveWire.add({ ...ident, line: [[pin.x, pin.y], [pin.x + dir * 25, pin.y]], net });
    if (res && res.ok) added++; else failed.push(d + '-' + pin.pinNumber + ':' + (res && res.error && res.error.code));
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId, timeoutMs: 120000 });
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
const s = String(await eda.sch_Netlist.getNetlist('JLCEDA'));
let comps = 0, nets = 0;
try { const j = JSON.parse(s); comps = Object.keys(j.components || {}).length; nets = Object.keys(j.nets || {}).length; } catch (e) { }
return { pageUuid, added, failedCount: failed.length, failed: failed.slice(0, 6), missing: missing.slice(0, 4), netlistComps: comps, netlistNets: nets, netlistLen: s.length };
