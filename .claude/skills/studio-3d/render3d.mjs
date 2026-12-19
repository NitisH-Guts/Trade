#!/usr/bin/env node
// Render a react-three-fiber scene (three.js + @react-three/rapier physics + @react-three/postprocessing effects)
// to an MP4, frame by frame, with a fake clock so every run gives the same frames.
//
//   node render3d.mjs --scene=scene.jsx --out=out/scene.mp4 [--seconds=4] [--fps=30] [--width=1920] [--height=1080]
//                     [--still=2.5]   (one PNG at that time instead of a video)   [--keep-frames]
//
// The scene file's default export is a React component that returns a <Canvas>. Only the canvas is recorded
// (HTML on top of it is not), so put titles in the edit or draw them in 3D.
// Libraries come from the pinned repos in video-studio/repos, one copy each, so versions never clash.
import { execFileSync } from 'node:child_process';
import { mkdirSync, writeFileSync, rmSync, existsSync, readdirSync } from 'node:fs';
import { dirname, resolve, join } from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const arg = Object.fromEntries(process.argv.slice(2).map(a => { const [k, ...v] = a.replace(/^--/, '').split('='); return [k, v.length ? v.join('=') : true]; }));
if (!arg.scene || !arg.out) { console.error('usage: node render3d.mjs --scene=scene.jsx --out=out.mp4 [--seconds=4 --fps=30 --width=1920 --height=1080 --still=T --keep-frames]'); process.exit(2); }
const fps = +(arg.fps ?? 30), W = +(arg.width ?? 1920), H = +(arg.height ?? 1080);
const still = arg.still !== undefined ? +arg.still : null;
const frames = still !== null ? 1 : Math.round(+(arg.seconds ?? 4) * fps);

const here = dirname(fileURLToPath(import.meta.url));
const root = execFileSync('git', ['-C', here, 'rev-parse', '--show-toplevel'], { encoding: 'utf8' }).trim();
const R = join(root, 'video-studio/repos/pmndrs');
const NM = join(R, 'react-three-rapier/node_modules'), PNM = join(R, 'react-postprocessing/node_modules');
for (const p of [join(NM, 'esbuild'), join(R, 'react-postprocessing/dist/index.js')])
  if (!existsSync(p)) { console.error(`missing ${p}\nrun: bash video-studio/setup.sh rapier postfx`); process.exit(1); }

// One copy of each shared library: React, three.js and fiber from the rapier workspace, effects from react-postprocessing.
const alias = {
  react: join(NM, 'react'), 'react-dom': join(NM, 'react-dom'), three: join(NM, 'three'),
  '@react-three/fiber': join(NM, '@react-three/fiber'), '@react-three/rapier': join(NM, '@react-three/rapier'),
  '@react-three/drei': join(NM, '@react-three/drei'), '@react-three/postprocessing': join(R, 'react-postprocessing'),
  postprocessing: join(PNM, 'postprocessing'), maath: join(PNM, 'maath'), n8ao: join(PNM, 'n8ao'),
};
const work = resolve(arg.out + '.build'); rmSync(work, { recursive: true, force: true }); mkdirSync(join(work, 'frames'), { recursive: true });
const scene = resolve(arg.scene);
writeFileSync(join(work, 'entry.jsx'), `import React from 'react'; import { createRoot } from 'react-dom/client'; import Scene from ${JSON.stringify(scene)};
createRoot(document.getElementById('root')).render(<Scene />);`);
const esbuild = createRequire(join(NM, 'x.js'))('esbuild');
await esbuild.build({ entryPoints: [join(work, 'entry.jsx')], bundle: true, format: 'iife', outfile: join(work, 'app.js'), alias, nodePaths: [NM, PNM],
  jsx: 'automatic', loader: { '.js': 'jsx', '.png': 'dataurl', '.jpg': 'dataurl', '.glb': 'dataurl', '.hdr': 'dataurl' }, define: { 'process.env.NODE_ENV': '"production"' }, logLevel: 'error' });
writeFileSync(join(work, 'index.html'), `<!doctype html><meta charset=utf-8><style>html,body{margin:0;width:${W}px;height:${H}px;overflow:hidden;background:#000}#root{width:100%;height:100%}</style><div id=root></div><script src=app.js></script>`);

const { chromium } = createRequire(import.meta.url)('playwright');
const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
const errors = []; page.on('pageerror', e => errors.push(e.message)); page.on('console', m => m.type() === 'error' && errors.push(m.text()));
// Keep each WebGL picture readable after it is drawn, so frames are read straight from the canvas.
await page.addInitScript(() => { const g = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (t, o) { return g.call(this, t, /webgl/.test(t) ? { ...o, preserveDrawingBuffer: true } : o); }; });
const grab = async () => Buffer.from((await page.evaluate(() => document.querySelector('canvas').toDataURL('image/png'))).split(',')[1], 'base64');
await page.clock.install({ time: 0 });
await page.clock.pauseAt(1000);                                          // time stands still; only runFor moves it
await page.goto('file://' + join(work, 'index.html'));
// Wait (in real time) for the canvas, and for the scene to say it is ready if it uses window.__sceneReady.
await page.waitForFunction(() => document.querySelector('canvas') && window.__sceneReady !== false, null, { timeout: 60000 });
await new Promise(r => setTimeout(r, 1500));                             // wasm / textures finish loading (real time; the page clock is paused)
const step = 1000 / fps;
// React reveals freshly loaded content on a timer, which only runs when the clock moves. Tick until the
// picture first changes from the empty page, so frame 0 is the scene's first visible frame.
const blank = await grab();
let warm = 0;
for (; warm < 10000 && (await grab()).equals(blank); warm += step) await page.clock.runFor(step);
if (warm >= 10000) console.log('warning: the picture never changed in 10 s of scene time');
if (still !== null) await page.clock.runFor(Math.max(step, still * 1000));
const t0 = Date.now();
for (let i = 0; i < frames; i++) {
  if (still === null) await page.clock.runFor(step);
  writeFileSync(join(work, 'frames', String(i).padStart(5, '0') + '.png'), await grab());
  if (i % fps === 0) process.stdout.write(`\rframe ${i + 1}/${frames}`);
}
await browser.close();
console.log(`\rframes ${frames} in ${((Date.now() - t0) / 1000).toFixed(1)}s`);
if (errors.length) console.log('page errors:\n  ' + errors.slice(0, 5).join('\n  '));

mkdirSync(dirname(resolve(arg.out)), { recursive: true });
if (still !== null) execFileSync('cp', [join(work, 'frames/00000.png'), resolve(arg.out)]);
else execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-framerate', String(fps), '-i', join(work, 'frames/%05d.png'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-movflags', '+faststart', resolve(arg.out)]);
if (!arg['keep-frames']) rmSync(work, { recursive: true, force: true });
console.log('wrote', resolve(arg.out));
