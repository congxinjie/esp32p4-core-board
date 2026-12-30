// 导出某张原理图图页的 Protel2 网表（lceda-pro invoke 的 code-file）
// 用法：lceda-pro invoke --session $S --code-file tools/export_protel2.js \
//         --args '{"pageUuid":"<图页 uuid>"}' > out.json  然后把 value.text 落成 txt
const pageUuid = __CLI__.args.pageUuid;
if (!pageUuid) throw new Error('需要 pageUuid');
// 注意：4.1.148 起 openDocument 可能返回 undefined（页面照样被激活），不能直接喂给 waitForDocumentReady
let tab = null;
try { tab = await eda.dmt_EditorControl.openDocument(pageUuid); } catch (e) { tab = null; }
if (tab) { try { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000); } catch (e) {} }
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
const t = String(await eda.sch_Netlist.getNetlist('Protel2'));
return { tabOk: !!tab, len: t.length, text: t };
