// Renders clips described in a JSON file. Usage: node render.mjs jobs.json
// Each job: {clip, video, times?, stills?, visibility?}. Frames are piped to ffmpeg as PNG.
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path'; import { spawn } from 'node:child_process'; import { once } from 'node:events';
import { chromium } from 'playwright-core';
const ROOT = path.resolve(import.meta.dirname, '..');
const { jobs, ffmpeg, chrome } = JSON.parse(fs.readFileSync(process.argv[2]));
const types = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.html': 'text/html', '.svg': 'image/svg+xml', '.gltf': 'model/gltf+json', '.jpg': 'image/jpeg' };
const server = http.createServer((q, r) => { const p = path.join(ROOT, decodeURIComponent(new URL(q.url, 'http://x').pathname));
  if (!p.startsWith(ROOT) || !fs.statSync(p, { throwIfNoEntry: false })?.isFile()) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'content-type': types[path.extname(p)] || 'application/octet-stream' }); fs.createReadStream(p).pipe(r); });
server.listen(0, '127.0.0.1'); await once(server, 'listening');
const browser = await chromium.launch({ executablePath: chrome, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
try {
  for (const job of jobs) {
    const page = await browser.newPage(); page.on('pageerror', e => { console.error('PAGE', e.message); process.exitCode = 1; });
    page.on('console', m => { if (m.type() === 'error') console.error('CONSOLE', m.text()); });
    await page.goto(`http://127.0.0.1:${server.address().port}/render/index.html`); await page.waitForFunction(() => window.ready);
    await page.evaluate(c => window.setupClip(c), job.clip);
    const start = Date.now(); let n = 0;
    for (const [t, out] of job.stills || []) { fs.writeFileSync(out, Buffer.from(await page.evaluate(t => window.frame(t), t), 'base64')); n++; }
    if (job.video) {
      const fps = job.clip.fps, total = Math.round(job.clip.duration * fps);
      const ff = spawn(ffmpeg, ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-c:v', 'png', '-i', '-', '-c:v', 'libx264', '-preset', 'slow', '-crf', String(job.clip.crf ?? 18), '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-map_metadata', '-1', job.video], { stdio: ['pipe', 'inherit', 'inherit'] });
      for (let i = 0; i < total; i++) { const b = Buffer.from(await page.evaluate(t => window.frame(t), i / fps), 'base64'); if (!ff.stdin.write(b)) await once(ff.stdin, 'drain'); n++; }
      ff.stdin.end(); const [code] = await once(ff, 'close'); if (code) throw new Error('ffmpeg failed');
    }
    if (job.visibility) fs.writeFileSync(job.visibility.out, JSON.stringify(await page.evaluate(ts => ts.map(t => window.visibility(t)), job.visibility.times)));
    console.log(JSON.stringify({ id: job.clip.id, frames: n, seconds: (Date.now() - start) / 1000 })); await page.close();
  }
} finally { await browser.close(); server.close(); }
