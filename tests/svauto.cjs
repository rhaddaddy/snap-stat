// SnapVault without the file picker (made-up data): the Android window's envelope path, the folder watcher and drag & drop.
const { chromium } = require('playwright');
(async () => {
  const base = 'http://127.0.0.1:' + (process.env.PORT || '8771') + '/';
  const b = await chromium.launch(); const errs = []; const ok = (c, m) => { if (!c) errs.push(m); };
  const csv = (rows) => 'playedAt,result,won,cubes,gameMode,deckName,locations\n' + rows.map((r) => r.join(',')).join('\n');
  const open = async (init) => {
    const ctx = await b.newContext({ viewport: { width: 390, height: 844 } }); const p = await ctx.newPage();
    p.on('pageerror', (e) => errs.push('pageerror ' + e.message));
    if (init) await p.addInitScript(init);
    await p.route('**/*', (r) => (r.request().url().startsWith(base) ? r.continue() : r.abort()));
    await p.goto(base); await p.waitForTimeout(2200);
    if (!(await p.locator('[data-a="signInGoogle"]').count())) await p.evaluate(() => A.signIn());
    await p.locator('[data-a="signInGoogle"]').click(); await p.waitForTimeout(1500);
    await p.evaluate(() => { closeSheet(); if (!S.me.onboarded) { S.me.handle = 'Tester'; S.me.onboarded = true; } go('home/overview'); render(); });
    return p;
  };
  const count = (p) => p.evaluate(() => realMatches().filter((m) => String(m.id).startsWith('svc-')).length);
  const m1 = csv([['2026-11-20T10:00:00Z', 'win', 'true', '2', 'ranked', 'Test Deck', 'Asgard|Bar Sinister'], ['2026-11-20T10:09:00Z', 'loss', 'false', '-1', 'ranked', 'Test Deck', 'Xandar']]);
  const m2 = m1 + '\n' + ['2026-11-21T11:00:00Z', 'win', 'true', '4', 'ranked', 'Test Deck', 'Asgard'].join(',');

  // 1. Android window: two envelopes from the phone's waiting list arrive one after the other and import together
  {
    const p = await open(() => { window.SnapStatNative = { openSnapVault: () => { window.__opened = 1; return true; }, info: () => '{}', ready: () => {}, version: () => '1.99' }; });
    const native = await p.evaluate(() => !!NATIVE && natCan('openSnapVault'));
    if (native) {
      const html = await p.evaluate(() => svSyncPanel());
      ok(/data-a="svaOpen"/.test(html) && /Pick files instead/.test(html) && !/Open SnapVault ↗/.test(html), 'android: panel should offer Get it from SnapVault');
      await p.evaluate(() => A.svaOpen()); ok(await p.evaluate(() => window.__opened === 1), 'android: button should open the window');
    } else console.log('note: fake Android bridge not picked up; testing the envelope path only');
    await p.evaluate(([c]) => {
      const codes = allCards().slice(0, 12).map((x) => x.code || '').filter(Boolean);
      window.__codes = codes.length;
      const data = JSON.stringify({ exportDate: '2026-11-22T00:00:00Z', collection: { cards: codes }, decks: codes.length === 12 ? [{ name: 'Test Deck', id: 'd1', createdAt: '2026-11-01', variations: [{ version: 1, wins: 2, losses: 1, deckCode: btoa(codes.join(',')) }] }] : [] });
      svQuickSync(JSON.stringify({ snapstatSv: 1, name: 'snapvault-data.json', kind: 'json', text: data }));
      svQuickSync(JSON.stringify({ text: c, kind: 'csv', name: 'snapvault-matches.csv', snapstatSv: 1 }));
    }, [m1]);
    await p.waitForTimeout(2200);
    ok((await count(p)) === 2, 'android: 2 matches expected, got ' + (await count(p)));
    ok(await p.evaluate(() => sheetFn === svBothSheet), 'android: the sync summary should open');
    const txt = await p.evaluate(() => document.body.innerText);
    ok(!/undefined|NaN|\[object/.test(txt), 'android: broken words in the summary');
    ok(await p.evaluate(() => document.documentElement.scrollWidth <= 390), 'android: summary wider than the phone');
    // the same files again add nothing
    await p.evaluate(([c]) => { closeSheet(); svQuickSync(JSON.stringify({ snapstatSv: 1, name: 'm.csv', kind: 'csv', text: c })); }, [m1]);
    await p.waitForTimeout(1800); ok((await count(p)) === 2, 'android: same file twice must not add matches');
    // an ordinary decks file still goes the old way
    ok(await p.evaluate(() => { try { svQuickSync('{"collection":{"cards":[]},"decks":[]}'); return true; } catch (e) { return false; } }), 'plain file should still be handled');
    await p.context().close();
  }

  // 2. Computer: watch a folder (a made-up folder), then a new export appears
  {
    const p = await open(() => {
      const files = (window.__files = []);
      const dir = { name: 'SnapVault', kind: 'directory', queryPermission: async () => 'granted', requestPermission: async () => 'granted',
        entries: async function* () { for (const f of files) yield [f.name, { kind: 'file', getFile: async () => f }]; } };
      window.showDirectoryPicker = async () => dir;
    });
    ok(await p.evaluate(() => /data-a="svaWatch"/.test(svSyncPanel())), 'pc: panel should offer Watch a folder');
    await p.evaluate(([c]) => { window.__files.push(new File([c], 'snapvault-matches-2026-11-20.csv', { lastModified: Date.now() - 60000 }), new File(['hello'], 'holiday.csv', { lastModified: Date.now() - 60000 })); }, [m1]);
    // IndexedDB can't store the made-up folder; the watcher must still start
    await p.evaluate(() => A.svaWatch()); await p.waitForTimeout(1500);
    ok((await count(p)) === 2, 'pc: existing export should import on connect, got ' + (await count(p)));
    ok(await p.evaluate(() => /Watching <b>SnapVault<\/b>/.test(svSyncPanel())), 'pc: panel should say it is watching');
    await p.evaluate(([c]) => { closeSheet(); window.__files.push(new File([c], 'snapvault-matches-2026-11-21.csv', { lastModified: Date.now() - 5000 })); }, [m2]);
    await p.waitForTimeout(6500);
    ok((await count(p)) === 3, 'pc: the new export should come in by itself, got ' + (await count(p)));
    await p.evaluate(() => closeSheet()); await p.waitForTimeout(5500);
    ok(await p.evaluate(() => !sheetFn), 'pc: files already read must not import again');
    await p.evaluate(() => A.svaStop()); ok(await p.evaluate(() => /data-a="svaWatch"/.test(svSyncPanel())), 'pc: Stop should go back to Watch a folder');
    // 3. Drop files anywhere
    await p.evaluate(([c]) => {
      const dt = new DataTransfer(); dt.items.add(new File([c + '\n2026-11-23T09:00:00Z,loss,false,-2,ranked,Test Deck,Asgard'], 'snapvault-matches.csv', { type: 'text/csv' }));
      document.body.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }));
    }, [m2]);
    await p.waitForTimeout(1200);
    ok((await count(p)) === 4, 'drop: dropped file should import, got ' + (await count(p)));
    await p.context().close();
  }
  await b.close();
  console.log(errs.length ? 'SVAUTO PROBLEMS:\n' + errs.join('\n') : 'svauto: ALL GOOD');
})();
