const pageUuid = __CLI__.args.pageUuid;
let tab = null;
try { tab = await eda.dmt_EditorControl.openDocument(pageUuid); } catch (e) {}
await new Promise(r => setTimeout(r, 2500));
try { await eda.dmt_EditorControl.zoomToAllPrimitives(); } catch (e) {}
await new Promise(r => setTimeout(r, 1500));
return { ok: true };
