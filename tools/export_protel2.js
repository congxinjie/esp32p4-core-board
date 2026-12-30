// 导出某张原理图图页的 Protel2 网表（lceda-pro invoke 的 code-file）
// 用法：lceda-pro invoke --session $S --code-file tools/export_protel2.js \
//         --args '{"pageUuid":"<图页 uuid>"}' > out.json  然后把 value.text 落成 txt
const pageUuid = __CLI__.args.pageUuid;
if (!pageUuid) throw new Error('需要 pageUuid');
const tab = await eda.dmt_EditorControl.openDocument(pageUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
const t = String(await eda.sch_Netlist.getNetlist('Protel2'));
return { len: t.length, text: t };
