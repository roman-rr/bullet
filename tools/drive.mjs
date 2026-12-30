// tools/drive.mjs <address> <file with one async function> [more files...]
// Opens the address in a private headless Chrome, runs each function in the page in turn (the page is
// reloaded between them, so what a page remembers can be checked), and prints what each returns.
// With SHOT=<file.png> it also saves a picture of the page at the end.
// With FRAMES=<n> (and EVERY=<ms>, 300 if not given) it saves n pictures in a row, <file>-0.png onwards: motion, frame by frame.
// DPR=2 opens the page as a high-density screen does; SIZE=1600,1000 sets the window.
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [address, ...files] = process.argv.slice(2);
const profile = mkdtempSync(join(tmpdir(), 'bullet-drive-'));
const port = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', [
  '--headless=new', '--disable-gpu', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, `--window-size=${process.env.SIZE || '1600,1000'}`, `--force-device-scale-factor=${process.env.DPR || 1}`, address,
], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  let page = null;
  for (let i = 0; i < 60 && !page; i++) {
    await sleep(250);
    try {
      page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === 'page');
    } catch { /* not up yet */ }
  }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0;
  const waiting = new Map();
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (waiting.has(msg.id)) waiting.get(msg.id)(msg), waiting.delete(msg.id);
  };
  const send = (method, params = {}) => new Promise((r) => (waiting.set(++id, r), ws.send(JSON.stringify({ id, method, params }))));
  const ready = async () => {
    for (let i = 0; i < 120; i++) {
      const got = await send('Runtime.evaluate', { expression: 'Boolean(window.bullet)' });
      if (got.result?.result?.value) return;
      await sleep(250);
    }
  };
  for (const [n, file] of files.entries()) {
    if (n) await send('Page.reload');
    await ready();
    const got = await send('Runtime.evaluate', { expression: `(${readFileSync(file, 'utf8')})()`, awaitPromise: true, returnByValue: true });
    console.log(JSON.stringify(got.result?.exceptionDetails?.exception?.description ?? got.result?.result?.value, null, 1));
  }
  if (process.env.SHOT) {
    // SHOT=<file.png>: a picture of the page as the last function left it
    await sleep(300);
    const frames = Number(process.env.FRAMES || 0);
    for (let i = 0; i < Math.max(1, frames); i++) {
      const shot = await send('Page.captureScreenshot', { format: 'png' });
      writeFileSync(frames ? process.env.SHOT.replace(/\.png$/, `-${i}.png`) : process.env.SHOT, Buffer.from(shot.result.data, 'base64'));
      if (frames) await sleep(Number(process.env.EVERY || 300));
    }
  }
  ws.close();
} finally {
  chrome.kill();
  await sleep(300);
  rmSync(profile, { recursive: true, force: true });
}
