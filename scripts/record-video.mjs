// Record the demo video (#155): headless Chrome walks through the recorded demo while its
// screencast frames are saved, then ffmpeg joins them into an MP4, a GIF and a poster image.
// The same walk-through as Second look's video, adapted.
//
//   node --experimental-websocket scripts/record-video.mjs [url] [out-dir]     (make video)
//
// Needs Node 20.10+ (WebSocket; built in from 22), google-chrome and ffmpeg. Nothing from npm.
// A visible pointer moves to each thing before it's clicked, so a viewer can follow along.
import { spawn, execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const url = process.argv[2] || 'http://localhost:8765/?demo';
const out = resolve(process.argv[3] || 'docs/demo');
const W = 1440, H = 900;
mkdirSync(out, { recursive: true });
const work = mkdtempSync(join(tmpdir(), 'pulsecheck-video-'));

const chrome = spawn('google-chrome', ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${join(work, 'profile')}`,
  '--no-first-run', '--hide-scrollbars', `--window-size=${W},${H}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
const wsUrl = await new Promise((ok) => chrome.stderr.on('data', (d) => { const m = String(d).match(/ws:\/\/\S+/); if (m) ok(m[0]); }));
const browser = new WebSocket(wsUrl);
await new Promise((ok) => (browser.onopen = ok));
let id = 0;
const pending = new Map();
const frames = [];
let sessionId;
browser.onmessage = (e) => {
  const msg = JSON.parse(e.data);
  if (msg.id && pending.has(msg.id)) pending.get(msg.id)(msg.result ?? msg);
  if (msg.method === 'Page.screencastFrame') {
    frames.push({ data: msg.params.data, t: msg.params.metadata.timestamp });
    send('Page.screencastFrameAck', { sessionId: msg.params.sessionId }, sessionId);
  }
};
function send(method, params = {}, session) {
  return new Promise((ok) => { const n = ++id; pending.set(n, ok); browser.send(JSON.stringify({ id: n, method, params, sessionId: session })); });
}
const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
({ sessionId } = await send('Target.attachToTarget', { targetId, flatten: true }));
const s = (m, p) => send(m, p, sessionId);
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const run = (expr) => s('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });

await s('Page.enable');
await s('Page.setBypassCSP', { enabled: true }); // only for the pointer below, in this browser
await s('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false });
await s('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] });
// The pointer: a dot that glides to an element, pulses, then clicks it.
await s('Page.addScriptToEvaluateOnNewDocument', { source: `
  addEventListener('DOMContentLoaded', () => {
    const dot = document.createElement('div');
    dot.id = 'demo-pointer';
    Object.assign(dot.style, { position: 'fixed', left: '0', top: '0', width: '22px', height: '22px', borderRadius: '50%',
      background: 'rgba(94,224,200,.30)', border: '2px solid #5ee0c8', zIndex: 99999, pointerEvents: 'none',
      transform: 'translate(${W / 2}px, ${H - 60}px)', transition: 'transform .7s cubic-bezier(.4,0,.2,1), box-shadow .25s' });
    document.body.append(dot);
    window.__point = async (sel) => {
      const el = document.querySelector(sel); el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      await new Promise((r) => setTimeout(r, 450));
      const b = el.getBoundingClientRect();
      dot.style.transform = 'translate(' + (b.left + b.width / 2 - 11) + 'px,' + (b.top + b.height / 2 - 11) + 'px)';
      await new Promise((r) => setTimeout(r, 800));
      dot.style.boxShadow = '0 0 0 10px rgba(94,224,200,.20)';
      await new Promise((r) => setTimeout(r, 250));
      dot.style.boxShadow = 'none';
    };
    window.__click = async (sel) => { await window.__point(sel); document.querySelector(sel).click(); };
    window.__scroll = (y) => window.scrollTo({ top: y, behavior: 'smooth' });
  });` });

const click = (sel) => run(`window.__click(${JSON.stringify(sel)})`);
const scroll = (y) => run(`window.__scroll(${y})`);

await s('Page.navigate', { url });
await sleep(2500);
await s('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: W, maxHeight: H, everyNthFrame: 1 });
await sleep(4500);                                  // the answer first: Shop is down
await run(`document.getElementById('demo-pointer').style.opacity = '0'`);
const poster = await s('Page.captureScreenshot', { format: 'jpeg', quality: 88 });
await run(`document.getElementById('demo-pointer').style.opacity = '1'`);
await run(`window.__point('#summary')`); await sleep(3000);       // speed and downtime, in words
await click('.views button[data-view="Weeks"]'); await sleep(3500);
await click('.views button[data-view="Days"]'); await sleep(1500);
// A snapshot (#218): Blog's amber bar, the half-hour its checks failed, then Later, Shop going down.
await run(`(async () => {
  const bar = [...document.querySelectorAll('#chart-checks rect')].at(-2);
  await window.__point('#chart-checks rect:nth-last-of-type(2)');
  const b = bar.getBoundingClientRect();
  bar.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: b.left + b.width / 2, clientY: b.top + b.height / 2 }));
})()`); await sleep(5000);
await click('#snapshot-later'); await sleep(4000);
await click('#snapshot-close'); await sleep(1200);
await scroll(620); await sleep(4000);               // the site cards and their graphs
await scroll(0); await sleep(800);
await click('#cards .card-link'); await sleep(4000); // one site: its chart and failed checks
await scroll(700); await sleep(3500);
await scroll(0); await sleep(600);
await click('[data-nav="incidents"]'); await sleep(4500); // each outage as a timeline
await click('[data-nav="certificates"]'); await sleep(3500); // four numbers, then the timeline
await scroll(700); await sleep(3500);                         // every certificate in one table
await scroll(0); await sleep(600);
await click('[data-nav="tokens"]'); await sleep(2000);       // access tokens (sample ones, #202)
await scroll(520); await sleep(3000);                         // each one: scope, last used, expiry
await scroll(0); await sleep(600);
await click('#profile-button'); await sleep(2000);            // the profile menu
await click('#profile-menu a[href="#/alerts"]'); await sleep(3500); // email and Slack, how long to wait
await click('[data-nav="overview"]'); await sleep(2500);
const stoppedAt = Date.now() / 1000; // the screen may have been still since the last frame
await s('Page.stopScreencast');
await sleep(300);
browser.close(); chrome.kill();

// Each frame lasts until the next one; the last one until the recording stopped.
const list = [];
frames.forEach((f, i) => {
  const file = join(work, `f${String(i).padStart(5, '0')}.jpg`);
  writeFileSync(file, Buffer.from(f.data, 'base64'));
  const next = frames[i + 1]?.t ?? Math.min(stoppedAt, f.t + 8);
  list.push(`file '${file}'`, `duration ${Math.max(0.001, next - f.t).toFixed(4)}`);
});
list.push(`file '${join(work, `f${String(frames.length - 1).padStart(5, '0')}.jpg`)}'`);
writeFileSync(join(work, 'list.txt'), list.join('\n') + '\n');
const mp4 = join(out, 'pulsecheck-demo.mp4');
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', join(work, 'list.txt'),
  '-vf', 'fps=30,format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-crf', '26', '-movflags', '+faststart', '-an', mp4]);
writeFileSync(join(out, 'pulsecheck-demo.jpg'), Buffer.from(poster.data, 'base64'));
// A GIF for the README: GitHub plays a GIF inline, but not an MP4 from the repository.
// 960 px, 8 frames a second, one 96-colour palette: about 2.4 MB, and the text stays readable.
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', mp4, '-vf',
  'fps=8,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle',
  '-loop', '0', join(out, 'pulsecheck-demo.gif')]);
rmSync(work, { recursive: true, force: true });
console.log(`${frames.length} frames → ${mp4}`);
process.exit(0);
