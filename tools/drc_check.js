// 客户端自带 DRC（eda.sch_Drc.check）汇总：按 type/rule 计数
const pageUuid = __CLI__.args.pageUuid;
let tab = null;
try { tab = await eda.dmt_EditorControl.openDocument(pageUuid); } catch (e) { tab = null; }
if (tab) { try { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000); } catch (e) {} }
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 90000 });
await new Promise(r => setTimeout(r, 1500));
const res = await eda.sch_Drc.check(true, false, true);
const list = Array.isArray(res && res.value) ? res.value : [];
const tab2 = {}, ex = {};
for (const e of list) {
  const k = String(e.type) + '/' + String(e.rule);
  tab2[k] = (tab2[k] || 0) + 1;
  if (!ex[k]) ex[k] = ((e.primitives || []).map(p => p.name).slice(0, 6)).join(',');
}
return { total: list.length, table: tab2, examples: ex };
