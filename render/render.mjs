#!/usr/bin/env node
/**
 * Editorial Motion v11 — Deterministic Headless Renderer
 * Captures frames from demo HTML via Playwright Chromium (?export=1) and pipes
 * directly into FFmpeg (h264_nvenc with automatic libx264 fallback), with
 * Google Drive --resume segment caching, --stills QA, and audio mixing.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

function printHelp() {
  console.log(`Usage: node render/render.mjs --demo <demo.html> [options]

Options:
  --demo <path>          Path to demo HTML file (required)
  --assets <dir>         Path to assets directory (default: auto-detect near demo)
  --engine-dir <dir>     Path to engine directory (default: ../engine)
  --out <file.mp4>       Final output MP4 path (default: <work-dir>/<demo>.mp4)
  --work-dir <dir>       Working/cache directory for staging, stills, and segments
  --fps <num>            Output frame rate (default: 30)
  --frame-format <fmt>   Frame pipe format: png (default) or jpeg (4-5x faster for long-form)
  --workers <num>        Parallel browser worker tabs when --resume is set (default: 1)
  --stills               Capture 1 PNG per scene midpoint into work-dir and exit 0
  --preview-clips        Render short 3-5s preview clips per scene type (allowed before APPROVAL.json)
  --manifest <file.json> Path to scene_manifest.json (required; auto-detected beside --demo)
  --approval <file.json> Path to APPROVAL.json (required for full render; auto-detected beside manifest)
  --max-seconds <num>    Limit render duration for fast smoke tests (default: 0 = full)
  --resume               Render per-scene segments (seg_00.mp4..) and skip valid existing ones
  --remux-only           Skip browser/video rendering; remix audio onto existing seg_*.mp4 without touching fingerprint
  --timing <file.json>   Optional audio-first timing.json from align_tts.py (overrides scene start/dur)
  --vo <audio>           Optional voiceover file (.wav / .mp3)
  --vo-lufs <num>        Target integrated loudness for VO stem in LUFS (default: -16)
  --bgm-below-vo-lu <n>  Target BGM loudness in LU below VO when --vo is set (default: 20)
  --sfx-below-vo-db <n>  Target SFX true peak in dB below VO peak (default: 15; boom capped in TP & LUFS)
  --target-lufs <num>    Target integrated loudness for final 2-pass loudnorm master (default: -14)
  --true-peak <num>      Maximum true peak for final master in dBTP (default: -1.5)
  --bgm-duck-db <num>    Legacy alias (ignored when target-based --bgm-below-vo-lu is active)
  --print-font-checks    Print parsed visual_catalog.json font self-test plan as JSON and exit 0
  --help                 Show this help text
`);
}

function parseArgs(argv) {
  const opts = {
    demo: null,
    assets: null,
    engineDir: path.resolve(__dirname, '../engine'),
    out: null,
    workDir: null,
    fps: 30,
    frameFormat: 'png',
    workers: 1,
    stills: false,
    previewClips: false,
    manifest: null,
    approval: null,
    maxSeconds: 0,
    resume: false,
    remuxOnly: false,
    timing: null,
    vo: null,
    voLufs: -16,
    bgmBelowVoLu: 20,
    sfxBelowVoDb: 15,
    targetLufs: -14,
    truePeak: -1.5,
    bgmDuckDb: -16,
    printFontChecks: false,
    help: false
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') {
      opts.help = true;
      continue;
    }
    if (arg === '--print-font-checks') {
      opts.printFontChecks = true;
      continue;
    }
    if (arg === '--stills') {
      opts.stills = true;
      continue;
    }
    if (arg === '--preview-clips') {
      opts.previewClips = true;
      continue;
    }
    if (arg === '--resume') {
      opts.resume = true;
      continue;
    }
    if (arg === '--remux-only') {
      opts.remuxOnly = true;
      continue;
    }

    let key = arg;
    let val = null;
    const eq = arg.indexOf('=');
    if (eq !== -1) {
      key = arg.slice(0, eq);
      val = arg.slice(eq + 1);
    } else if (arg.startsWith('--')) {
      val = argv[++i];
    }

    switch (key) {
      case '--demo': opts.demo = val; break;
      case '--assets': opts.assets = val; break;
      case '--engine-dir': opts.engineDir = val; break;
      case '--out': opts.out = val; break;
      case '--work-dir': opts.workDir = val; break;
      case '--fps': opts.fps = Number(val); break;
      case '--frame-format': opts.frameFormat = String(val || 'png').toLowerCase(); break;
      case '--workers': opts.workers = Math.max(1, Math.floor(Number(val) || 1)); break;
      case '--max-seconds': opts.maxSeconds = Number(val); break;
      case '--manifest': opts.manifest = val; break;
      case '--approval': opts.approval = val; break;
      case '--timing': opts.timing = val; break;
      case '--vo': opts.vo = val; break;
      case '--vo-lufs': opts.voLufs = Number(val); break;
      case '--bgm-below-vo-lu': opts.bgmBelowVoLu = Number(val); break;
      case '--sfx-below-vo-db': opts.sfxBelowVoDb = Number(val); break;
      case '--target-lufs': opts.targetLufs = Number(val); break;
      case '--true-peak': opts.truePeak = Number(val); break;
      case '--bgm-duck-db': opts.bgmDuckDb = Number(val); break;
      default:
        throw new Error(`Unknown argument: ${arg}`);
    }
  }

  return opts;
}

// === VIDEO_CODE_FINGERPRINT_START ===

function safeRemoveLinkOrDir(targetPath) {
  if (!fs.existsSync(targetPath)) {
    try {
      const st = fs.lstatSync(targetPath);
      if (st.isSymbolicLink()) fs.unlinkSync(targetPath);
    } catch {
      // Does not exist
    }
    return;
  }
  const st = fs.lstatSync(targetPath);
  if (st.isSymbolicLink()) {
    fs.unlinkSync(targetPath);
  } else {
    fs.rmSync(targetPath, { recursive: true, force: true });
  }
}

function resolveAssetsDir(explicitAssets, demoAbs) {
  if (explicitAssets) {
    const abs = path.resolve(explicitAssets);
    if (!fs.existsSync(abs)) {
      console.warn(`[WARN] Specified --assets directory does not exist: ${abs}`);
    }
    return abs;
  }
  const candidates = [
    path.join(path.dirname(demoAbs), 'assets'),
    path.resolve(path.dirname(demoAbs), '../assets'),
    path.resolve(__dirname, '../assets')
  ];
  for (const c of candidates) {
    if (fs.existsSync(c) && fs.statSync(c).isDirectory()) return c;
  }
  return candidates[0];
}

function stageWorkspace({ demoAbs, engineDirAbs, assetsAbs, demoStem }) {
  // Stage on local OS temp SSD (not Google Drive) so symlinks work cleanly with zero 37-file copy
  const stageDir = path.join(os.tmpdir(), `editorial_stage_${demoStem}`);
  const stageAssets = path.join(stageDir, 'assets');

  // Unlink existing assets symlink FIRST so we never touch the real assets target
  safeRemoveLinkOrDir(stageAssets);
  fs.rmSync(stageDir, { recursive: true, force: true });
  fs.mkdirSync(stageDir, { recursive: true });

  const engineJsSrc = path.join(engineDirAbs, 'editorial_engine.js');
  const previewCssSrc = path.join(engineDirAbs, 'preview.css');
  if (!fs.existsSync(engineJsSrc)) {
    throw new Error(`editorial_engine.js not found in --engine-dir: ${engineJsSrc}`);
  }
  fs.copyFileSync(engineJsSrc, path.join(stageDir, 'editorial_engine.js'));
  if (fs.existsSync(previewCssSrc)) {
    fs.copyFileSync(previewCssSrc, path.join(stageDir, 'preview.css'));
  } else {
    console.warn(`[WARN] preview.css not found at ${previewCssSrc}`);
  }

  let html = fs.readFileSync(demoAbs, 'utf8');
  // Normalize relative engine paths so staged demo always resolves co-located engine files
  html = html
    .replace(/(\.\.\/)+engine\/editorial_engine\.js/g, 'editorial_engine.js')
    .replace(/(\.\.\/)+engine\/preview\.css/g, 'preview.css');
  const stageHtml = path.join(stageDir, 'demo.html');
  fs.writeFileSync(stageHtml, html, 'utf8');

  if (assetsAbs && fs.existsSync(assetsAbs)) {
    try {
      fs.symlinkSync(
        assetsAbs,
        stageAssets,
        process.platform === 'win32' ? 'junction' : 'dir'
      );
    } catch (err) {
      console.log(`[INFO] Symlink failed (${err.code || err.message}); copying assets into staging dir...`);
      fs.cpSync(assetsAbs, stageAssets, { recursive: true });
    }
  } else {
    console.warn(`[WARN] Assets directory not found; staging without assets/: ${assetsAbs}`);
    fs.mkdirSync(stageAssets, { recursive: true });
  }

  return { stageDir, stageHtml, stageAssets };
}

function probeNvenc() {
  const res = spawnSync(
    'ffmpeg',
    [
      '-hide_banner',
      '-loglevel', 'error',
      '-f', 'lavfi',
      '-i', 'color=black:s=256x256:d=0.1',
      '-c:v', 'h264_nvenc',
      '-f', 'null',
      '-'
    ],
    { encoding: 'utf8', timeout: 10000 }
  );
  return res.status === 0;
}

function getVideoEncoderArgs() {
  if (probeNvenc()) {
    console.log('[INFO] Video encoder: h264_nvenc (-preset p5 -cq 19)');
    return ['-c:v', 'h264_nvenc', '-preset', 'p5', '-cq', '19', '-pix_fmt', 'yuv420p'];
  }
  console.log('[INFO] h264_nvenc unavailable; falling back to libx264 (-preset veryfast -crf 18)');
  return ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p'];
}

function isValidSegment(segPath) {
  if (!fs.existsSync(segPath)) return false;
  try {
    const stat = fs.statSync(segPath);
    if (stat.size < 4096) return false;
  } catch {
    return false;
  }
  const probe = spawnSync(
    'ffprobe',
    [
      '-v', 'error',
      '-select_streams', 'v:0',
      '-show_entries', 'stream=codec_name',
      '-of', 'csv=p=0',
      segPath
    ],
    { encoding: 'utf8', timeout: 10000 }
  );
  return probe.status === 0 && probe.stdout.trim().length > 0;
}

async function waitForEngineReady(page) {
  await page.waitForFunction(() => typeof window.renderAt === 'function', { timeout: 20000 });

  const assetReport = await page.evaluate(async () => {
    // v11 contract: window.__EDITORIAL_ASSETS__.ready
    if (window.__EDITORIAL_ASSETS__ && window.__EDITORIAL_ASSETS__.ready) {
      const res = await Promise.race([
        window.__EDITORIAL_ASSETS__.ready,
        new Promise((resolve) =>
          setTimeout(
            () =>
              resolve({
                timedOut: true,
                total: window.__EDITORIAL_ASSETS__.total || 0,
                loaded: window.__EDITORIAL_ASSETS__.loaded || [],
                failed: window.__EDITORIAL_ASSETS__.failed || []
              }),
            30000
          )
        )
      ]);
      if (document.fonts && document.fonts.ready) {
        await document.fonts.ready.catch(() => {});
      }
      return {
        mode: 'v11',
        timedOut: Boolean(res && res.timedOut),
        total: (res && res.total) || window.__EDITORIAL_ASSETS__.total || 0,
        loaded: (res && res.loaded) || window.__EDITORIAL_ASSETS__.loaded || [],
        failed: (res && res.failed) || window.__EDITORIAL_ASSETS__.failed || []
      };
    }

    // Legacy fallback polling
    const start = Date.now();
    while (Date.now() - start < 15000) {
      const imgs = Array.from(document.images || []);
      if (imgs.every((im) => im.complete)) break;
      await new Promise((r) => setTimeout(r, 100));
    }
    if (document.fonts && document.fonts.ready) {
      await document.fonts.ready.catch(() => {});
    }
    await new Promise((r) => setTimeout(r, 350));
    const imgs = Array.from(document.images || []);
    const failed = imgs
      .filter((im) => !im.naturalWidth)
      .map((im) => ({ key: im.alt || 'img', src: im.getAttribute('src') || im.src }));
    const loaded = imgs
      .filter((im) => im.naturalWidth > 0)
      .map((im) => ({ key: im.alt || 'img', src: im.getAttribute('src') || im.src }));
    return { mode: 'legacy', timedOut: false, total: imgs.length, loaded, failed };
  });

  if (assetReport.timedOut) {
    console.warn('[WARN] Timed out waiting for some assets to finish loading.');
  }
  const failedList = Array.isArray(assetReport.failed) ? assetReport.failed : [];
  for (const item of failedList) {
    if (typeof item === 'string') {
      console.warn(`[WARN] Missing asset: ${item}`);
    } else {
      console.warn(`[WARN] Missing asset: ${item.key || 'unknown'} (${item.src || 'no src'})`);
    }
  }
  console.log(
    `[INFO] Assets ready (${assetReport.mode}): ${(assetReport.loaded || []).length}/${assetReport.total} loaded, ${failedList.length} missing`
  );

  const info = await page.evaluate(() => {
    const canvas = document.getElementById('c');
    const scrub = document.getElementById('scrub');
    const bgmEl = document.getElementById('bgmAudio');

    const rawMeta = window.__EDITORIAL_META__ || {};
    const rawScenes = Array.isArray(window.__EDITORIAL_SCENES__) ? window.__EDITORIAL_SCENES__ : null;

    const width = rawMeta.width || (canvas ? canvas.width : 1080);
    const height = rawMeta.height || (canvas ? canvas.height : 1920);
    const totalDur =
      rawMeta.totalDur ||
      (rawScenes ? rawScenes.reduce((s, sc) => s + Number(sc.dur || 0), 0) : 0) ||
      (scrub ? Number(scrub.max) : 0) ||
      20;

    const meta = {
      version: rawMeta.version || 'legacy',
      title: rawMeta.title || document.title || 'Editorial Motion',
      totalDur,
      width,
      height,
      defaultBgm:
        rawMeta.defaultBgm ||
        (bgmEl ? bgmEl.getAttribute('src') : null) ||
        'assets/bgm_1_dramatic.mp3',
      sfxMap: rawMeta.sfxMap || {
        whoosh: 'assets/sfx_whoosh.mp3',
        paper: 'assets/sfx_paper.mp3',
        pop: 'assets/sfx_pop.mp3',
        boom: 'assets/sfx_boom.mp3'
      },
      exportMode: Boolean(rawMeta.exportMode)
    };

    const scenes = rawScenes && rawScenes.length > 0
      ? rawScenes.map((sc, idx) => ({
          id: sc.id != null ? sc.id : idx,
          start: Number(sc.start || 0),
          dur: Number(sc.dur || 0),
          name: sc.name || `Scene ${idx}`,
          sfx: sc.sfx || null,
          narration: sc.narration || ''
        }))
      : [{ id: 0, start: 0, dur: totalDur, name: 'Full', sfx: null, narration: '' }];

    return { meta, scenes };
  });

  return info;
}

async function captureFramePng(page, t, totalDur, captureState, frameFormat = 'png') {
  const isJpeg = frameFormat === 'jpeg' || frameFormat === 'jpg';
  if (captureState.mode === 'toDataURL') {
    try {
      const dataUrl = await page.evaluate(
        ({ time, dur, jpeg }) => {
          window.renderAt(time, dur);
          const c = document.getElementById('c');
          return jpeg ? c.toDataURL('image/jpeg', 0.94) : c.toDataURL('image/png');
        },
        { time: t, dur: totalDur, jpeg: isJpeg }
      );
      const comma = dataUrl.indexOf(',');
      return Buffer.from(dataUrl.slice(comma + 1), 'base64');
    } catch (err) {
      console.warn(
        `[WARN] canvas.toDataURL failed (${err.message}); switching to locator('#c').screenshot() fallback.`
      );
      captureState.mode = 'screenshot';
    }
  }

  await page.evaluate(({ time, dur }) => window.renderAt(time, dur), { time: t, dur: totalDur });
  return page.locator('#c').screenshot(isJpeg ? { type: 'jpeg', quality: 94 } : { type: 'png' });
}

async function renderFramesToMp4({
  page,
  captureState,
  frameFormat = 'png',
  startFrame,
  endFrame,
  segEnd,
  totalDur,
  fps,
  encoderArgs,
  outFile,
  label
}) {
  const tmpFile = `${outFile}.tmp.mp4`;
  if (fs.existsSync(tmpFile)) fs.unlinkSync(tmpFile);

  const isJpeg = frameFormat === 'jpeg' || frameFormat === 'jpg';
  const ffArgs = [
    '-y',
    '-hide_banner',
    '-loglevel', 'error',
    '-f', 'image2pipe',
    '-vcodec', isJpeg ? 'mjpeg' : 'png',
    '-r', String(fps),
    '-i', 'pipe:0',
    ...encoderArgs,
    '-movflags', '+faststart',
    tmpFile
  ];

  const ff = spawn('ffmpeg', ffArgs, { stdio: ['pipe', 'ignore', 'pipe'] });
  let stderr = '';
  ff.stderr.on('data', (chunk) => {
    stderr += chunk.toString();
  });

  const exitPromise = new Promise((resolve, reject) => {
    ff.on('error', reject);
    ff.on('close', (code) => {
      if (code === 0) resolve();
      else reject(new Error(`FFmpeg failed (exit ${code}) on ${label}: ${stderr.trim()}`));
    });
  });

  const totalFrames = endFrame - startFrame;
  const tStartWall = Date.now();
  const maxValidT = Math.min(totalDur - 0.001, segEnd - 0.001);

  try {
    for (let i = 0; i < totalFrames; i++) {
      const frameIdx = startFrame + i;
      const t = Math.max(0, Math.min(maxValidT, frameIdx / fps));
      const frameBuf = await captureFramePng(page, t, totalDur, captureState, frameFormat);
      if (!ff.stdin.write(frameBuf)) {
        await once(ff.stdin, 'drain');
      }
      if ((i + 1) % Math.max(1, fps * 2) === 0 || i + 1 === totalFrames) {
        const elapsed = ((Date.now() - tStartWall) / 1000).toFixed(1);
        const rate = ((i + 1) / Math.max(0.05, (Date.now() - tStartWall) / 1000)).toFixed(1);
        console.log(`[RENDER] ${label}: frame ${i + 1}/${totalFrames} (${elapsed}s, ${rate} fps)`);
      }
    }
    ff.stdin.end();
    await exitPromise;
    fs.renameSync(tmpFile, outFile);
  } catch (err) {
    try { ff.stdin.destroy(); } catch {}
    try { ff.kill('SIGKILL'); } catch {}
    if (fs.existsSync(tmpFile)) fs.unlinkSync(tmpFile);
    throw err;
  }
}

function concatSegments(segPaths, outVideoPath, workDir) {
  const listPath = path.join(workDir, 'concat_segments.txt');
  const lines = segPaths.map((p) => {
    const normalized = path.resolve(p).replace(/\\/g, '/').replace(/'/g, "'\\''");
    return `file '${normalized}'`;
  });
  fs.writeFileSync(listPath, `${lines.join('\n')}\n`, 'utf8');

  const res = spawnSync(
    'ffmpeg',
    [
      '-y',
      '-hide_banner',
      '-loglevel', 'error',
      '-f', 'concat',
      '-safe', '0',
      '-i', listPath,
      '-c', 'copy',
      '-movflags', '+faststart',
      outVideoPath
    ],
    { encoding: 'utf8' }
  );
  if (res.status !== 0) {
    throw new Error(`FFmpeg segment concat failed: ${res.stderr}`);
  }
}

// === VIDEO_CODE_FINGERPRINT_END ===

function extractVideoCodeForFingerprint(filePath) {
  const src = fs.readFileSync(filePath, 'utf8');
  const startMarker = '// === VIDEO_CODE_FINGERPRINT_START ===';
  const endMarker = '// === VIDEO_CODE_FINGERPRINT_END ===';
  const sIdx = src.indexOf(startMarker);
  const eIdx = src.indexOf(endMarker);
  if (sIdx !== -1 && eIdx !== -1 && eIdx > sIdx) {
    return src.slice(sIdx, eIdx);
  }
  return src;
}

function probeMediaDuration(filePath) {
  const res = spawnSync(
    'ffprobe',
    ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', filePath],
    { encoding: 'utf8', timeout: 15000 }
  );
  if (res.status !== 0) return 0;
  const val = Number((res.stdout || '').trim());
  return Number.isFinite(val) ? val : 0;
}

function parseMetaAndScenesFromDemoHtml(demoAbs, timingData) {
  const html = fs.readFileSync(demoAbs, 'utf8');
  const bgmMatch = html.match(/defaultBgm\s*:\s*['"]([^'"]+)['"]/);
  const titleMatch = html.match(/title\s*:\s*['"]([^'"]+)['"]/);
  const defaultBgm = bgmMatch ? bgmMatch[1] : 'assets/bgm_1_dramatic.mp3';
  const title = titleMatch ? titleMatch[1] : path.basename(demoAbs, path.extname(demoAbs));

  // Extract SCENES array body with bracket/quote awareness
  const scenes = [];
  const scStart = html.search(/const\s+SCENES\s*=\s*\[/);
  if (scStart !== -1) {
    const arrOpen = html.indexOf('[', scStart);
    let depth = 0;
    let braceDepth = 0;
    let inStr = null;
    let esc = false;
    let objStart = -1;
    let arrEnd = html.length;
    for (let i = arrOpen; i < html.length; i++) {
      const ch = html[i];
      if (inStr) {
        if (esc) { esc = false; }
        else if (ch === '\\') { esc = true; }
        else if (ch === inStr) { inStr = null; }
        continue;
      }
      if (ch === "'" || ch === '"' || ch === '`') {
        inStr = ch;
      } else if (ch === '[') {
        depth++;
      } else if (ch === ']') {
        depth--;
        if (depth === 0) { arrEnd = i; break; }
      } else if (depth === 1 && ch === '{') {
        if (braceDepth === 0) objStart = i;
        braceDepth++;
      } else if (depth === 1 && ch === '}' && braceDepth > 0) {
        braceDepth--;
        if (braceDepth === 0 && objStart !== -1) {
          const obj = html.slice(objStart, i + 1);
          const idM = obj.match(/\bid\s*:\s*(\d+)/);
          const stM = obj.match(/\bstart\s*:\s*([0-9.]+)/);
          const duM = obj.match(/\bdur\s*:\s*([0-9.]+)/);
          const nmM = obj.match(/\bname\s*:\s*(['"`])((?:\\.|(?!\1).)*)\1/);
          const sfM = obj.match(/\bsfx\s*:\s*(['"])([^'"]+)\1/);
          scenes.push({
            id: idM ? Number(idM[1]) : scenes.length,
            start: stM ? Number(stM[1]) : 0,
            dur: duM ? Number(duM[1]) : 0,
            name: nmM ? nmM[2] : `Scene ${scenes.length}`,
            sfx: sfM ? sfM[2] : null
          });
          objStart = -1;
        }
      }
    }
    void arrEnd;
  }

  // Apply timing.json overrides identically to engine hydration
  if (timingData && Array.isArray(timingData.scenes) && timingData.scenes.length > 0) {
    const byId = new Map(timingData.scenes.map((ts) => [Number(ts.id), ts]));
    let cursor = 0;
    for (const sc of scenes) {
      const ts = byId.get(Number(sc.id));
      if (ts && Number(ts.dur) > 0) {
        sc.start = Number.isFinite(Number(ts.start)) ? Number(ts.start) : cursor;
        sc.dur = Number(ts.dur);
      } else {
        sc.start = cursor;
      }
      cursor = sc.start + sc.dur;
    }
  } else {
    let cursor = 0;
    for (const sc of scenes) {
      if (!Number.isFinite(sc.start)) sc.start = cursor;
      cursor = sc.start + sc.dur;
    }
  }

  const totalDur = scenes.reduce((s, sc) => s + Number(sc.dur || 0), 0);
  return {
    meta: {
      version: 'remux-only',
      title,
      totalDur,
      defaultBgm,
      sfxMap: {
        whoosh: 'assets/sfx_whoosh.mp3',
        paper: 'assets/sfx_paper.mp3',
        pop: 'assets/sfx_pop.mp3',
        boom: 'assets/sfx_boom.mp3'
      },
      exportMode: true
    },
    scenes
  };
}

function resolveAudioFile(relOrAbs, assetsAbs, stageDir) {
  if (!relOrAbs) return null;
  if (path.isAbsolute(relOrAbs) && fs.existsSync(relOrAbs)) return relOrAbs;

  const stripped = relOrAbs.replace(/^assets[\\/]/, '');
  const candidates = [
    path.join(stageDir, relOrAbs),
    path.join(assetsAbs, stripped),
    path.join(assetsAbs, path.basename(relOrAbs))
  ];
  for (const c of candidates) {
    if (fs.existsSync(c) && fs.statSync(c).isFile()) return c;
  }
  return null;
}

function measureEbur128(filePath, { extraInputArgs = [], extraFilter = '' } = {}) {
  const filterGraph = extraFilter ? `${extraFilter},ebur128=peak=true` : 'ebur128=peak=true';
  const args = [
    '-nostdin',
    '-hide_banner',
    ...extraInputArgs,
    '-i', filePath,
    '-filter_complex', filterGraph,
    '-f', 'null',
    '-'
  ];
  const res = spawnSync('ffmpeg', args, { encoding: 'utf8', maxBuffer: 20 * 1024 * 1024 });
  if (res.status !== 0) {
    throw new Error(`FFmpeg ebur128 failed for ${filePath}: ${(res.stderr || '').slice(-600)}`);
  }
  const err = res.stderr || '';
  // Parse Summary block at end of ebur128 stderr
  const sumIdx = err.lastIndexOf('Summary:');
  const block = sumIdx !== -1 ? err.slice(sumIdx) : err;

  const iMatch = block.match(/Integrated loudness:[\s\S]*?I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS/);
  const lraMatch = block.match(/Loudness range:[\s\S]*?LRA:\s*([-+]?\d+(?:\.\d+)?)\s*LU/);
  const tpMatch = block.match(/True peak:[\s\S]*?Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dBFS/);

  const integrated_lufs = iMatch ? Number(iMatch[1]) : null;
  const lra_lu = lraMatch ? Number(lraMatch[1]) : null;
  const true_peak_dbtp = tpMatch ? Number(tpMatch[1]) : null;

  return {
    integrated_lufs,
    lra_lu,
    true_peak_dbtp
  };
}

function loudnormTwoPass(inPath, outWavPath, { targetI, targetTp, targetLra = 11, extraFilter = '' }) {
  const prefix = extraFilter ? `${extraFilter},` : '';
  const pass1Filter = `${prefix}loudnorm=I=${targetI}:TP=${targetTp}:LRA=${targetLra}:print_format=json`;
  const p1 = spawnSync(
    'ffmpeg',
    ['-nostdin', '-hide_banner', '-i', inPath, '-af', pass1Filter, '-f', 'null', '-'],
    { encoding: 'utf8', maxBuffer: 20 * 1024 * 1024 }
  );
  if (p1.status !== 0) {
    throw new Error(`FFmpeg loudnorm pass 1 failed for ${inPath}: ${(p1.stderr || '').slice(-600)}`);
  }
  const stderr = p1.stderr || '';
  const jsonStart = stderr.lastIndexOf('{');
  const jsonEnd = stderr.lastIndexOf('}');
  if (jsonStart === -1 || jsonEnd <= jsonStart) {
    throw new Error(`Could not parse loudnorm pass 1 JSON for ${inPath}`);
  }
  const m = JSON.parse(stderr.slice(jsonStart, jsonEnd + 1));
  const inI = Number(m.input_i);
  if (!Number.isFinite(inI) || inI <= -69.5) {
    // Near-silent input: copy cleanly at 48kHz stereo PCM
    const cp = spawnSync(
      'ffmpeg',
      ['-nostdin', '-y', '-hide_banner', '-loglevel', 'error', '-i', inPath, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', outWavPath],
      { encoding: 'utf8' }
    );
    if (cp.status !== 0) throw new Error(`FFmpeg silent fallback failed: ${cp.stderr}`);
    return { pass1: m, linear: false };
  }

  const pass2Filter =
    `${prefix}loudnorm=I=${targetI}:TP=${targetTp}:LRA=${targetLra}` +
    `:measured_I=${m.input_i}:measured_LRA=${m.input_lra}:measured_TP=${m.input_tp}` +
    `:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true:print_format=summary`;
  const p2 = spawnSync(
    'ffmpeg',
    [
      '-nostdin', '-y', '-hide_banner', '-loglevel', 'info',
      '-i', inPath,
      '-af', pass2Filter,
      '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
      outWavPath
    ],
    { encoding: 'utf8', maxBuffer: 20 * 1024 * 1024 }
  );
  if (p2.status !== 0) {
    throw new Error(`FFmpeg loudnorm pass 2 failed for ${inPath}: ${(p2.stderr || '').slice(-600)}`);
  }
  const usedLinear = /Normalization Type:\s*Linear/i.test(p2.stderr || '');
  return { pass1: m, linear: usedLinear };
}

function runFfmpegChecked(args, label) {
  const res = spawnSync('ffmpeg', ['-nostdin', ...args], { encoding: 'utf8', maxBuffer: 20 * 1024 * 1024 });
  if (res.status !== 0) {
    throw new Error(`FFmpeg ${label} failed: ${(res.stderr || '').slice(-800)}`);
  }
  return res;
}

function round2(v) {
  return Number.isFinite(v) ? Number(v.toFixed(2)) : null;
}

function mixAudioAndFinalize({
  videoOnlyPath,
  outPath,
  meta,
  scenes,
  effectiveDur,
  assetsAbs,
  stageDir,
  workDir,
  voPath,
  voLufs = -16,
  bgmBelowVoLu = 20,
  sfxBelowVoDb = 15,
  targetLufs = -14,
  truePeak = -1.5
}) {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  const audioTmp = path.join(stageDir, '_audio_mix');
  fs.rmSync(audioTmp, { recursive: true, force: true });
  fs.mkdirSync(audioTmp, { recursive: true });

  const durStr = effectiveDur.toFixed(3);
  const fadeDur = Math.min(0.40, Math.max(0.08, effectiveDur * 0.12));
  const fadeStart = Math.max(0, effectiveDur - fadeDur).toFixed(3);

  const voMaxTp = -4.0;
  const boomBelowVoDb = Math.max(4.0, sfxBelowVoDb - 3.0);
  const report = {
    version: '12.2',
    effective_dur_s: round2(effectiveDur),
    targets: {
      vo_lufs: voLufs,
      vo_max_tp_dbtp: voMaxTp,
      bgm_below_vo_lu: bgmBelowVoLu,
      sfx_below_vo_db: sfxBelowVoDb,
      boom_below_vo_db: boomBelowVoDb,
      boom_min_below_vo_lu: 10.0,
      sfx_min_below_vo_lu: 12.0,
      final_target_lufs: targetLufs,
      final_max_tp_dbtp: truePeak
    },
    raw_stems: {
      vo: null,
      bgm: null,
      sfx: {}
    },
    processed_stems: {
      vo: null,
      bgm: null,
      sfx: {}
    },
    relative_to_vo: {
      bgm_vs_vo_lu: null,
      sfx_peak_vs_vo_peak_db: {},
      sfx_lufs_vs_vo_lufs_lu: {}
    },
    final_mix: null,
    target_check: null
  };

  // 1. Measure & Normalize VO Stem (-16 LUFS, TP <= -4.0 dBTP via 2-pass loudnorm so final master stays linear)
  let hasVo = false;
  let voNormPath = null;
  let voNormMeas = null;
  if (voPath) {
    const absVo = path.resolve(voPath);
    if (fs.existsSync(absVo)) {
      hasVo = true;
      const voRawTrim = path.join(audioTmp, 'vo_raw_trim.wav');
      runFfmpegChecked([
        '-y', '-hide_banner', '-loglevel', 'error',
        '-i', absVo,
        '-af', `aformat=sample_rates=48000:channel_layouts=stereo,apad=whole_dur=${durStr},atrim=0:${durStr},asetpts=PTS-STARTPTS`,
        '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
        voRawTrim
      ], 'VO trim');
      const voRawMeas = measureEbur128(voRawTrim);
      report.raw_stems.vo = { file: path.basename(absVo), ...voRawMeas };
      console.log(`[AUDIO MEASURE] Raw VO (${path.basename(absVo)}): ${voRawMeas.integrated_lufs} LUFS, TP ${voRawMeas.true_peak_dbtp} dBTP, LRA ${voRawMeas.lra_lu} LU`);

      voNormPath = path.join(audioTmp, 'vo_norm.wav');
      const voLn = loudnormTwoPass(voRawTrim, voNormPath, {
        targetI: voLufs,
        targetTp: voMaxTp,
        targetLra: 11
      });
      voNormMeas = measureEbur128(voNormPath);
      report.processed_stems.vo = {
        ...voNormMeas,
        linear: voLn.linear
      };
      console.log(`[AUDIO NORM]    VO -> ${voNormMeas.integrated_lufs} LUFS, TP ${voNormMeas.true_peak_dbtp} dBTP (target ${voLufs} LUFS, max ${voMaxTp} dBTP)`);
    } else {
      console.warn(`[WARN] Voiceover file not found, skipping --vo: ${absVo}`);
    }
  }

  // 2. Measure & Target-Gain BGM Stem (--bgm-below-vo-lu below VO + sidechain ducking when VO speaks)
  const bgmResolved = resolveAudioFile(meta.defaultBgm, assetsAbs, stageDir);
  let hasBgm = false;
  let bgmFinalPath = null;
  let bgmFinalMeas = null;
  if (bgmResolved) {
    hasBgm = true;
    const bgmRawTrim = path.join(audioTmp, 'bgm_raw_trim.wav');
    runFfmpegChecked([
      '-y', '-hide_banner', '-loglevel', 'error',
      '-stream_loop', '-1', '-i', bgmResolved,
      '-af', `aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:${durStr},asetpts=PTS-STARTPTS`,
      '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
      bgmRawTrim
    ], 'BGM trim');
    const bgmRawMeas = measureEbur128(bgmRawTrim);
    report.raw_stems.bgm = { file: path.basename(bgmResolved), ...bgmRawMeas };
    console.log(`[AUDIO MEASURE] Raw BGM (${path.basename(bgmResolved)}): ${bgmRawMeas.integrated_lufs} LUFS, TP ${bgmRawMeas.true_peak_dbtp} dBTP, LRA ${bgmRawMeas.lra_lu} LU`);

    bgmFinalPath = path.join(audioTmp, 'bgm_final.wav');
    if (hasVo && Number.isFinite(voNormMeas.integrated_lufs) && Number.isFinite(bgmRawMeas.integrated_lufs)) {
      const targetBgmLufs = voNormMeas.integrated_lufs - bgmBelowVoLu;
      // Initial pre-duck gain with +1.8 dB compensation for gentle sidechain ducking during speech
      const preGainDb = Math.max(-50, Math.min(12, (targetBgmLufs + 1.8) - bgmRawMeas.integrated_lufs));
      const bgmDuckedPath = path.join(audioTmp, 'bgm_ducked.wav');
      runFfmpegChecked([
        '-y', '-hide_banner', '-loglevel', 'error',
        '-i', bgmRawTrim,
        '-i', voNormPath,
        '-filter_complex',
        `[0:a]volume=${preGainDb.toFixed(2)}dB[bgm_pre];` +
        `[bgm_pre][1:a]sidechaincompress=threshold=0.022:ratio=3.0:attack=25:release=400:makeup=1,` +
        `atrim=0:${durStr},afade=t=out:st=${fadeStart}:d=${fadeDur.toFixed(3)}[bgm_out]`,
        '-map', '[bgm_out]',
        '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
        bgmDuckedPath
      ], 'BGM sidechain duck');

      const duckedMeas = measureEbur128(bgmDuckedPath);
      const trimDb = Number.isFinite(duckedMeas.integrated_lufs)
        ? Math.max(-24, Math.min(12, targetBgmLufs - duckedMeas.integrated_lufs))
        : 0;
      if (Math.abs(trimDb) > 0.25) {
        runFfmpegChecked([
          '-y', '-hide_banner', '-loglevel', 'error',
          '-i', bgmDuckedPath,
          '-af', `volume=${trimDb.toFixed(2)}dB`,
          '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
          bgmFinalPath
        ], 'BGM target trim');
      } else {
        fs.copyFileSync(bgmDuckedPath, bgmFinalPath);
      }
      bgmFinalMeas = measureEbur128(bgmFinalPath);
      const relLu = round2(bgmFinalMeas.integrated_lufs - voNormMeas.integrated_lufs);
      report.processed_stems.bgm = {
        ...bgmFinalMeas,
        target_lufs: round2(targetBgmLufs),
        pre_gain_db: round2(preGainDb),
        post_duck_trim_db: round2(trimDb),
        sidechain_ducking: true
      };
      report.relative_to_vo.bgm_vs_vo_lu = relLu;
      console.log(`[AUDIO NORM]    BGM -> ${bgmFinalMeas.integrated_lufs} LUFS (${relLu} LU vs VO, target -${bgmBelowVoLu} LU), TP ${bgmFinalMeas.true_peak_dbtp} dBTP`);
    } else {
      // No VO: normalize BGM cleanly to targetLufs - 2 LU headroom for SFX
      loudnormTwoPass(bgmRawTrim, bgmFinalPath, {
        targetI: targetLufs - 2,
        targetTp: -3.0,
        targetLra: 11,
        extraFilter: `afade=t=out:st=${fadeStart}:d=${fadeDur.toFixed(3)}`
      });
      bgmFinalMeas = measureEbur128(bgmFinalPath);
      report.processed_stems.bgm = { ...bgmFinalMeas, sidechain_ducking: false };
    }
  } else if (meta.defaultBgm) {
    console.warn(`[WARN] Missing BGM audio file: ${meta.defaultBgm}`);
  }

  // 3. Measure ALL SFX stems (whoosh, paper, pop, boom) & normalize relative to BOTH VO True Peak & VO LUFS
  const sfxMap = meta.sfxMap || {
    whoosh: 'assets/sfx_whoosh.mp3',
    paper: 'assets/sfx_paper.mp3',
    pop: 'assets/sfx_pop.mp3',
    boom: 'assets/sfx_boom.mp3'
  };
  const voRefPeak = hasVo && Number.isFinite(voNormMeas.true_peak_dbtp) ? voNormMeas.true_peak_dbtp : voMaxTp;
  const voRefLufs = hasVo && Number.isFinite(voNormMeas.integrated_lufs) ? voNormMeas.integrated_lufs : voLufs;
  const normalizedSfxByKind = new Map();

  // Measure every known SFX in sfxMap (plus any custom scene SFX) so mix_report.json has full visibility
  const allSfxKinds = new Set(Object.keys(sfxMap));
  for (const sc of scenes) {
    if (sc.sfx) allSfxKinds.add(sc.sfx);
  }

  for (const kind of allSfxKinds) {
    const rawRef = sfxMap[kind] || kind;
    const resolved = resolveAudioFile(rawRef, assetsAbs, stageDir);
    if (!resolved) continue;

    const rawMeas = measureEbur128(resolved);
    report.raw_stems.sfx[kind] = { file: path.basename(resolved), ...rawMeas };
    console.log(`[AUDIO MEASURE] Raw SFX '${kind}' (${path.basename(resolved)}): ${rawMeas.integrated_lufs} LUFS, TP ${rawMeas.true_peak_dbtp} dBTP`);

    // Cap each SFX by BOTH True Peak (below VO peak) AND Integrated Loudness (so dense SFX like boom never rival VO)
    const isBoom = kind.toLowerCase() === 'boom';
    const belowVoPeak = isBoom ? boomBelowVoDb : sfxBelowVoDb;
    const targetTp = voRefPeak - belowVoPeak;
    const peakGainDb = Number.isFinite(rawMeas.true_peak_dbtp)
      ? targetTp - rawMeas.true_peak_dbtp
      : -18;

    const minBelowVoLu = isBoom ? 10.0 : 12.0;
    const maxSfxLufs = voRefLufs - minBelowVoLu;
    const lufsCapGainDb =
      Number.isFinite(rawMeas.integrated_lufs) && rawMeas.integrated_lufs > -65
        ? maxSfxLufs - rawMeas.integrated_lufs
        : peakGainDb;

    const gainDb = Math.max(-45, Math.min(18, Math.min(peakGainDb, lufsCapGainDb)));

    const normSfxPath = path.join(audioTmp, `sfx_${kind.replace(/[^a-z0-9_-]/gi, '_')}_norm.wav`);
    runFfmpegChecked([
      '-y', '-hide_banner', '-loglevel', 'error',
      '-i', resolved,
      '-af', `aformat=sample_rates=48000:channel_layouts=stereo,volume=${gainDb.toFixed(2)}dB`,
      '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
      normSfxPath
    ], `SFX ${kind} norm`);
    const normMeas = measureEbur128(normSfxPath);
    const peakVsVo = round2(normMeas.true_peak_dbtp - voRefPeak);
    const lufsVsVo = Number.isFinite(normMeas.integrated_lufs)
      ? round2(normMeas.integrated_lufs - voRefLufs)
      : null;
    report.processed_stems.sfx[kind] = {
      ...normMeas,
      target_tp_dbtp: round2(targetTp),
      max_lufs_cap: round2(maxSfxLufs),
      applied_gain_db: round2(gainDb)
    };
    report.relative_to_vo.sfx_peak_vs_vo_peak_db[kind] = peakVsVo;
    report.relative_to_vo.sfx_lufs_vs_vo_lufs_lu[kind] = lufsVsVo;
    normalizedSfxByKind.set(kind, normSfxPath);
    console.log(
      `[AUDIO NORM]    SFX '${kind}' -> ${normMeas.integrated_lufs} LUFS (${lufsVsVo} LU vs VO), ` +
      `TP ${normMeas.true_peak_dbtp} dBTP (${peakVsVo} dB vs VO peak ${voRefPeak} dBTP, gain ${gainDb >= 0 ? '+' : ''}${gainDb.toFixed(2)} dB)`
    );
  }

  // Build scene SFX trigger list
  const sfxEvents = [];
  for (const sc of scenes) {
    if (!sc.sfx || sc.start >= effectiveDur) continue;
    const normPath = normalizedSfxByKind.get(sc.sfx);
    if (!normPath) {
      console.warn(`[WARN] Missing SFX audio file for scene ${sc.id} (${sc.sfx}): ${sfxMap[sc.sfx] || sc.sfx}`);
      continue;
    }
    sfxEvents.push({
      kind: sc.sfx,
      path: normPath,
      delayMs: Math.max(0, Math.round(sc.start * 1000))
    });
  }

  // If no audio inputs resolved, copy silent video cleanly
  if (!hasVo && !hasBgm && sfxEvents.length === 0) {
    console.warn('[WARN] No valid audio files found; exporting silent MP4.');
    runFfmpegChecked([
      '-y', '-hide_banner', '-loglevel', 'error',
      '-i', videoOnlyPath, '-c', 'copy', '-movflags', '+faststart', outPath
    ], 'silent finalize');
    return report;
  }

  // 4. Sum normalized stems into pre_master.wav (NO alimiter — 2-pass loudnorm masters next!)
  const sumInputs = [];
  const sumFilters = [];
  const mixLabels = [];
  let idx = 0;

  if (hasVo) {
    sumInputs.push('-i', voNormPath);
    sumFilters.push(`[${idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:${durStr},asetpts=PTS-STARTPTS[vo_m]`);
    mixLabels.push('[vo_m]');
    idx++;
  }
  if (hasBgm) {
    sumInputs.push('-i', bgmFinalPath);
    sumFilters.push(`[${idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:${durStr},asetpts=PTS-STARTPTS[bgm_m]`);
    mixLabels.push('[bgm_m]');
    idx++;
  }
  sfxEvents.forEach((ev, n) => {
    sumInputs.push('-i', ev.path);
    const delayF = ev.delayMs > 0 ? `,adelay=${ev.delayMs}|${ev.delayMs}` : '';
    const lbl = `[sfx_${n}]`;
    sumFilters.push(`[${idx}:a]aformat=sample_rates=48000:channel_layouts=stereo${delayF},atrim=0:${durStr},asetpts=PTS-STARTPTS${lbl}`);
    mixLabels.push(lbl);
    idx++;
  });

  if (mixLabels.length === 1) {
    sumFilters.push(`${mixLabels[0]}atrim=0:${durStr},asetpts=PTS-STARTPTS[pre_out]`);
  } else {
    sumFilters.push(`${mixLabels.join('')}amix=inputs=${mixLabels.length}:duration=longest:dropout_transition=0:normalize=0,atrim=0:${durStr},asetpts=PTS-STARTPTS[pre_out]`);
  }

  const preMasterPath = path.join(audioTmp, 'pre_master.wav');
  runFfmpegChecked([
    '-y', '-hide_banner', '-loglevel', 'error',
    ...sumInputs,
    '-filter_complex', sumFilters.join(';'),
    '-map', '[pre_out]',
    '-t', durStr,
    '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le',
    preMasterPath
  ], 'pre-master sum');

  // 5. Final 2-pass loudnorm master (-14 LUFS integrated, TP <= -1.5 dBTP) replacing alimiter
  // Apply -0.35 dB WAV TP cushion so lossy AAC 192k inter-sample peaks stay strictly <= truePeak
  const wavTpTarget = Number((truePeak - 0.35).toFixed(2));
  const masterWavPath = path.join(audioTmp, 'master_norm.wav');
  const masterLn = loudnormTwoPass(preMasterPath, masterWavPath, {
    targetI: targetLufs,
    targetTp: wavTpTarget,
    targetLra: 11
  });

  // 6. Mux video stream (stream copy) + mastered AAC audio into final MP4
  runFfmpegChecked([
    '-y', '-hide_banner', '-loglevel', 'error',
    '-i', videoOnlyPath,
    '-i', masterWavPath,
    '-map', '0:v:0',
    '-map', '1:a:0',
    '-c:v', 'copy',
    '-c:a', 'aac',
    '-b:a', '192k',
    '-ar', '48000',
    '-ac', '2',
    '-shortest',
    '-movflags', '+faststart',
    outPath
  ], 'final AAC mux');

  // 7. Post-encode ebur128 verification on the actual final MP4 + write mix_report.json
  const finalMeas = measureEbur128(outPath);
  const lufsOk = Number.isFinite(finalMeas.integrated_lufs) && Math.abs(finalMeas.integrated_lufs - targetLufs) <= 1.0;
  const tpOk = Number.isFinite(finalMeas.true_peak_dbtp) && finalMeas.true_peak_dbtp <= truePeak + 0.01;
  report.final_mix = {
    ...finalMeas,
    loudnorm_linear: masterLn.linear,
    wav_tp_cushion_dbtp: wavTpTarget
  };
  report.target_check = {
    lufs_within_1lu: lufsOk,
    true_peak_within_limit: tpOk,
    all_targets_met: Boolean(lufsOk && tpOk)
  };

  console.log(
    `[AUDIO MASTER]  Final MP4: ${finalMeas.integrated_lufs} LUFS (target ${targetLufs} ±1), ` +
    `TP ${finalMeas.true_peak_dbtp} dBTP (max ${truePeak}), LRA ${finalMeas.lra_lu} LU`
  );
  if (!lufsOk) {
    console.warn(`[WARN] Final integrated loudness ${finalMeas.integrated_lufs} LUFS outside ${targetLufs} ±1.0 LUFS`);
  }
  if (!tpOk) {
    console.warn(`[WARN] Final true peak ${finalMeas.true_peak_dbtp} dBTP exceeds limit ${truePeak} dBTP`);
  }

  if (workDir) {
    const reportPath = path.join(workDir, 'mix_report.json');
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n', 'utf8');
    console.log(`[INFO] Wrote audio mix report: ${reportPath}`);
  }

  return report;
}

const DEFAULT_VISUAL_CATALOG_PATH = path.resolve(
  __dirname,
  '../skills/editorial-motion/data/visual_catalog.json'
);

// Cross-OS font alias mapping so Linux Chromium maps Windows/macOS editorial fonts
// to installed open-source Google/Liberation fonts cleanly.
const FONT_ALIASES = {
  'Impact': 'Anton',
  'Arial Black': 'Anton',
  'Georgia': 'Gelasio',
  'Times New Roman': 'Gelasio',
  'Segoe UI': 'Liberation Sans',
  'Helvetica Neue': 'Inter',
  'Arial': 'Liberation Sans',
  'Rockwell': 'Roboto Slab',
  'Cambria': 'Roboto Slab',
  'Consolas': 'JetBrains Mono',
  'Courier New': 'Courier Prime',
  'Arial Narrow': 'Oswald',
  'Segoe Script': 'Caveat',
  'Brush Script MT': 'Caveat'
};

// Direct open-source families installed in Colab setup (canonical + visual_catalog.json drafts)
const DIRECT_CATALOG_FONTS = [
  'Inter',
  'Playfair Display',
  'Roboto Slab',
  'JetBrains Mono',
  'Oswald',
  'Caveat',
  'Anton',
  'Gelasio',
  'Merriweather',
  'Libre Baskerville',
  'Barlow Condensed',
  'IBM Plex Mono',
  'Source Sans 3',
  'Courier Prime'
];

const GENERIC_FONT_FAMILIES = new Set([
  'sans-serif',
  'serif',
  'monospace',
  'cursive',
  'fantasy',
  'system-ui',
  'ui-sans-serif',
  'ui-serif',
  'ui-monospace'
]);

function parseFontStack(stackStr) {
  if (typeof stackStr !== 'string' || !stackStr.trim()) return [];
  return stackStr
    .split(',')
    .map((part) => part.trim().replace(/^['"]+|['"]+$/g, '').trim())
    .filter((name) => name.length > 0 && !GENERIC_FONT_FAMILIES.has(name.toLowerCase()));
}

function loadCatalogFontChecks(catalogPath = DEFAULT_VISUAL_CATALOG_PATH) {
  if (!fs.existsSync(catalogPath)) {
    throw new Error(`visual_catalog.json not found for font self-test: ${catalogPath}`);
  }
  const catalog = JSON.parse(fs.readFileSync(catalogPath, 'utf8'));
  const fontSets = Array.isArray(catalog.font_sets) ? catalog.font_sets : [];
  const checks = [];
  for (const fsObj of fontSets) {
    const fontSetId = String(fsObj.id || 'unknown');
    for (const stackRole of ['headline_stack', 'accent_stack']) {
      const families = parseFontStack(fsObj[stackRole] || '');
      for (const family of families) {
        const target = FONT_ALIASES[family] || family;
        checks.push({
          fontSetId,
          stackRole,
          family,
          target,
          isAliased: target !== family,
          spec: family === 'Impact' || family === 'Arial Black' ? '900 100px' : '700 100px'
        });
      }
    }
  }
  return checks;
}

function buildFontAliasCss() {
  const italicTargets = [
    ['Georgia', 'Gelasio'],
    ['Times New Roman', 'Gelasio'],
    ['Courier New', 'Courier Prime']
  ];
  return [
    ...Object.entries(FONT_ALIASES).flatMap(([alias, t]) => [
      `@font-face{font-family:"${alias}";src:local("${t} Regular"),local("${t}-Regular"),local("${t}");font-weight:100 500;font-style:normal;}`,
      `@font-face{font-family:"${alias}";src:local("${t} Bold"),local("${t}-Bold"),local("${t} Regular"),local("${t}-Regular"),local("${t}");font-weight:600 900;font-style:normal;}`
    ]),
    ...italicTargets.flatMap(([alias, t]) => [
      `@font-face{font-family:"${alias}";src:local("${t} Italic"),local("${t}-Italic"),local("${t} Regular"),local("${t}");font-weight:100 500;font-style:italic;}`,
      `@font-face{font-family:"${alias}";src:local("${t} Bold Italic"),local("${t}-BoldItalic"),local("${t} Italic"),local("${t}-Italic"),local("${t}");font-weight:600 900;font-style:italic;}`
    ])
  ].join('\n');
}

const REQUIRED_CORE_LAYERS = [
  'background',
  'subject',
  'foreground_dof',
  'z_sandwich_text',
  'texture',
  'grain'
];

const ALLOWED_NON_PPT_TRANSITIONS = [
  'z_axis_photo_dive',
  'fg_lens_occlusion_wipe',
  'continuous_world_pan',
  'color_wall_split_wipe'
];

function normalizedFileSha256(filePath) {
  const text = fs.readFileSync(filePath, 'utf8').replace(/\r\n/g, '\n');
  return crypto.createHash('sha256').update(text, 'utf8').digest('hex');
}

function resolveManifestPath(explicitManifest, demoAbs) {
  if (explicitManifest) return path.resolve(explicitManifest);
  return path.join(path.dirname(demoAbs), 'scene_manifest.json');
}

function validateManifestContractOnDisk(manifestPath) {
  if (!fs.existsSync(manifestPath)) {
    throw new Error(
      `[MANIFEST CONTRACT BLOCKED] scene_manifest.json not found at ${manifestPath}. ` +
      'render.mjs refuses to run without a valid scene_manifest.json (v13).'
    );
  }
  let manifest;
  try {
    manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  } catch (err) {
    throw new Error(`[MANIFEST CONTRACT BLOCKED] Invalid JSON in ${manifestPath}: ${err.message}`);
  }
  const errors = [];
  const fmt = String(manifest.format || '').toLowerCase();
  if (fmt !== 'short' && fmt !== 'long') {
    errors.push(`manifest.format must be 'short' or 'long' (got '${manifest.format}')`);
  }
  const minDur = fmt === 'long' ? 4.0 : 1.5;
  const maxDur = fmt === 'long' ? 7.0 : 3.0;

  // Load sibling assets_registry.json (required in v13)
  const manifestDir = path.dirname(manifestPath);
  const regPath = manifest.assets_registry
    ? path.resolve(manifestDir, manifest.assets_registry)
    : path.join(manifestDir, 'assets_registry.json');
  const assetsById = new Map();
  let registrySha256 = null;
  if (!fs.existsSync(regPath)) {
    errors.push(`assets_registry.json not found at ${regPath} (required for provenance verification)`);
  } else {
    try {
      const regData = JSON.parse(fs.readFileSync(regPath, 'utf8'));
      registrySha256 = normalizedFileSha256(regPath);
      if (!Array.isArray(regData.assets) || regData.assets.length === 0) {
        errors.push(`assets_registry.json at ${regPath} must contain a non-empty 'assets' array`);
      } else {
        for (const a of regData.assets) {
          if (!a || !a.id) continue;
          assetsById.set(String(a.id), a);
          const st = String(a.status || '').trim();
          const stLow = st.toLowerCase();
          if (stLow === 'fallback') {
            errors.push(`assets_registry.json asset '${a.id}' has status='fallback' (blocking)`);
          } else if (st === 'USER_APPROVED_FALLBACK') {
            if (!String(a.approval_note || '').trim()) {
              errors.push(`assets_registry.json asset '${a.id}' has USER_APPROVED_FALLBACK without approval_note`);
            }
          } else if (st !== 'real') {
            errors.push(`assets_registry.json asset '${a.id}' has invalid status='${st}'`);
          }
        }
      }
    } catch (err) {
      errors.push(`Invalid assets_registry.json at ${regPath}: ${err.message}`);
    }
  }
  if (Array.isArray(manifest.assets)) {
    for (const a of manifest.assets) {
      if (a && a.id && !assetsById.has(String(a.id))) assetsById.set(String(a.id), a);
    }
  }

  const manifestMode = String(manifest.mode || 'manifest').trim().toLowerCase();
  if (manifestMode === 'custom_scenes') {
    const scenes = Array.isArray(manifest.scenes) ? manifest.scenes : manifest.beats;
    const csMinDur = fmt === 'long' ? 3.5 : 2.0;
    const csMaxDur = fmt === 'long' ? 10.0 : 7.5;
    if (!Array.isArray(scenes) || scenes.length === 0) {
      errors.push('custom_scenes manifest requires non-empty scenes array');
    } else {
      const seenWorlds = new Set();
      const seenAssets = new Map();
      let prevEnd = null;
      scenes.forEach((sc, idx) => {
        const sid = sc && sc.id != null ? sc.id : idx;
        const start = Number(sc && sc.start);
        const end = Number(sc && sc.end);
        if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) {
          errors.push(`Scene ${sid}: invalid start/end timestamps`);
        } else {
          const dur = end - start;
          if (dur < csMinDur - 1e-6 || dur > csMaxDur + 1e-6) {
            errors.push(`Scene ${sid}: duration ${dur.toFixed(2)}s outside custom_scenes ${fmt} bounds [${csMinDur}, ${csMaxDur}]s`);
          }
          if (prevEnd !== null && Math.abs(start - prevEnd) > 0.05) {
            errors.push(`Scene ${sid}: timeline gap/overlap (${(start - prevEnd).toFixed(2)}s)`);
          }
          prevEnd = end;
        }
        const world = String((sc && (sc.visual_world || sc.template)) || '').trim();
        if (!world) {
          errors.push(`Scene ${sid}: missing unique visual_world`);
        } else if (seenWorlds.has(world)) {
          errors.push(`Scene ${sid}: duplicate visual_world '${world}'`);
        } else {
          seenWorlds.add(world);
        }
        const alist = Array.isArray(sc && sc.assets) ? sc.assets : [];
        if (alist.length === 0) errors.push(`Scene ${sid}: missing dedicated assets[]`);
        for (const aid of alist) {
          if (assetsById.size > 0 && !assetsById.has(String(aid))) {
            errors.push(`Scene ${sid}: asset '${aid}' not found in assets_registry.json`);
          }
          if (seenAssets.has(String(aid)) && seenAssets.get(String(aid)) !== sid) {
            errors.push(`Scene ${sid}: asset '${aid}' repeats from Scene ${seenAssets.get(String(aid))}`);
          } else {
            seenAssets.set(String(aid), sid);
          }
        }
      });
    }
  } else {
  const beats = manifest.beats;
  if (!Array.isArray(beats) || beats.length === 0) {
    errors.push('manifest.beats must be a non-empty array');
  } else {
    let prevTrans = null;
    let prevEnd = null;
    beats.forEach((beat, idx) => {
      const bid = beat && beat.id != null ? beat.id : idx;
      const start = Number(beat && beat.start);
      const end = Number(beat && beat.end);
      if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) {
        errors.push(`Beat ${bid}: invalid start/end timestamps`);
      } else {
        const dur = end - start;
        if (dur < minDur - 1e-6 || dur > maxDur + 1e-6) {
          errors.push(`Beat ${bid}: duration ${dur.toFixed(2)}s outside ${fmt} bounds [${minDur}, ${maxDur}]s`);
        }
        if (start < -1e-6) {
          errors.push(`Beat ${bid}: start ${start.toFixed(2)}s cannot be negative`);
        }
        if (idx === 0 && start > 0.05) {
          errors.push(`Beat ${bid}: first beat start=${start.toFixed(2)}s must begin at 0.0s`);
        }
        if (prevEnd !== null) {
          if (start < prevEnd - 0.05) {
            errors.push(`Beat ${bid}: start ${start.toFixed(2)}s overlaps previous beat end ${prevEnd.toFixed(2)}s`);
          } else if (start > prevEnd + 0.05) {
            errors.push(`Beat ${bid}: timeline gap of ${(start - prevEnd).toFixed(2)}s after previous beat end ${prevEnd.toFixed(2)}s`);
          }
        }
        prevEnd = end;
      }
      const layers = Array.isArray(beat && beat.layers) ? beat.layers : [];
      const byType = new Map(layers.filter((l) => l && l.type).map((l) => [String(l.type), l]));
      for (const req of REQUIRED_CORE_LAYERS) {
        if (!byType.has(req)) errors.push(`Beat ${bid}: missing required core layer '${req}'`);
      }
      for (const l of layers) {
        if (!l || typeof l !== 'object') continue;
        if (String(l.status || '').toLowerCase() === 'fallback') {
          errors.push(`Beat ${bid} layer '${l.type}': status='fallback' is blocked`);
        }
        const aid = l.asset_id || l.asset;
        if (aid && assetsById.has(String(aid))) {
          const entry = assetsById.get(String(aid));
          if (String(entry.status || '').toLowerCase() === 'fallback') {
            errors.push(`Beat ${bid} layer '${l.type}': asset '${aid}' has status='fallback' in registry`);
          }
        }
      }
      const requireLayerAsset = (layerObj, layerName) => {
        if (!layerObj) return;
        const aid = String(layerObj.asset_id || layerObj.asset || '').trim();
        if (!aid) {
          errors.push(`Beat ${bid}: ${layerName} layer missing asset_id`);
        } else if (assetsById.size > 0 && !assetsById.has(aid)) {
          errors.push(`Beat ${bid}: ${layerName} asset '${aid}' not found in assets_registry.json`);
        }
      };
      const bg = byType.get('background');
      if (bg) {
        requireLayerAsset(bg, 'background');
        if (!(Number(bg.speed) >= 0.2 && Number(bg.speed) <= 0.4)) {
          errors.push(`Beat ${bid}: background.speed=${bg.speed} outside [0.2, 0.4]`);
        }
      }
      const subj = byType.get('subject');
      if (subj) {
        requireLayerAsset(subj, 'subject');
        if (Math.abs(Number(subj.speed) - 1.0) > 1e-6) {
          errors.push(`Beat ${bid}: subject.speed=${subj.speed} must equal 1.0`);
        }
      }
      const fg = byType.get('foreground_dof');
      if (fg) {
        requireLayerAsset(fg, 'foreground_dof');
        if (!(Number(fg.speed) >= 1.3 && Number(fg.speed) <= 1.8)) {
          errors.push(`Beat ${bid}: foreground_dof.speed=${fg.speed} outside [1.3, 1.8]`);
        }
        if (!(Number(fg.blur_px) >= 8 && Number(fg.blur_px) <= 18)) {
          errors.push(`Beat ${bid}: foreground_dof.blur_px=${fg.blur_px} outside [8, 18]px`);
        }
      }
      const ztxt = byType.get('z_sandwich_text');
      if (ztxt && !String(ztxt.text || '').trim()) {
        errors.push(`Beat ${bid}: z_sandwich_text requires non-empty 'text'`);
      }
      const tex = byType.get('texture');
      if (tex) {
        requireLayerAsset(tex, 'texture');
      }
      const grain = byType.get('grain');
      if (grain) {
        requireLayerAsset(grain, 'grain');
        if (!(Number(grain.fps) >= 8 && Number(grain.fps) <= 12)) {
          errors.push(`Beat ${bid}: grain.fps=${grain.fps} outside [8, 12]`);
        }
      }
      if (beat && beat.prop && typeof beat.prop === 'object') {
        if (String(beat.prop.status || '').toLowerCase() === 'fallback') {
          errors.push(`Beat ${bid}: prop status='fallback' is blocked`);
        }
        requireLayerAsset(beat.prop, 'prop');
        if (!(Number(beat.prop.fps) >= 6 && Number(beat.prop.fps) <= 12)) {
          errors.push(`Beat ${bid}: prop.fps=${beat.prop.fps} outside [6, 12]`);
        }
      }
      if (idx > 0) {
        const tr = beat && beat.transition;
        if (!ALLOWED_NON_PPT_TRANSITIONS.includes(tr)) {
          errors.push(`Beat ${bid}: transition '${tr}' not in allowed Non-PPT transitions`);
        } else if (prevTrans !== null && tr === prevTrans) {
          errors.push(`Beat ${bid}: transition '${tr}' repeats consecutively`);
        }
        prevTrans = tr;
      }
    });
  }
  }

  if (errors.length > 0) {
    throw new Error(`[MANIFEST CONTRACT BLOCKED] ${manifestPath} failed validation:\n  - ${errors.join('\n  - ')}`);
  }

  return {
    manifest,
    manifestRaw: fs.readFileSync(manifestPath, 'utf8'),
    manifestSha256: normalizedFileSha256(manifestPath),
    registryPath: fs.existsSync(regPath) ? regPath : null,
    registrySha256
  };
}

function verifyHumanApprovalGate({ approvalPath, manifestPath, manifestSha256, registrySha256 }) {
  const targetPath = approvalPath
    ? path.resolve(approvalPath)
    : path.join(path.dirname(manifestPath), 'APPROVAL.json');
  if (!fs.existsSync(targetPath)) {
    throw new Error(
      `[APPROVAL GATE BLOCKED] Full render refused: APPROVAL.json not found at ${targetPath}. ` +
      'Generate approval package (--stills + --preview-clips + Dark/Light cutout QA sheet) and obtain explicit human approval first.'
    );
  }
  let approval;
  try {
    approval = JSON.parse(fs.readFileSync(targetPath, 'utf8'));
  } catch (err) {
    throw new Error(`[APPROVAL GATE BLOCKED] Invalid JSON in APPROVAL.json (${targetPath}): ${err.message}`);
  }
  if (String(approval.status || '').toUpperCase() !== 'APPROVED') {
    throw new Error(`[APPROVAL GATE BLOCKED] APPROVAL.json status is '${approval.status}' (expected 'APPROVED').`);
  }
  if (approval.manifest_sha256 !== manifestSha256) {
    throw new Error(
      `[APPROVAL GATE BLOCKED] Manifest hash mismatch! APPROVAL.json has ${String(approval.manifest_sha256 || 'none').slice(0, 12)} ` +
      `but current scene_manifest.json is ${manifestSha256.slice(0, 12)}. Manifest changed after approval -> human re-approval required.`
    );
  }
  if (registrySha256 && approval.registry_sha256 !== registrySha256) {
    throw new Error(
      `[APPROVAL GATE BLOCKED] Asset registry hash mismatch! APPROVAL.json has ${String(approval.registry_sha256 || 'none').slice(0, 12)} ` +
      `but current assets_registry.json is ${registrySha256.slice(0, 12)}. Assets changed after approval -> human re-approval required.`
    );
  }
  console.log(
    `[APPROVAL GATE OK] Verified APPROVAL.json (approver=${approval.approver || 'human'}, manifest_sha256=${manifestSha256.slice(0, 12)})`
  );
  return approval;
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    printHelp();
    process.exit(0);
  }
  if (opts.printFontChecks) {
    const checks = loadCatalogFontChecks(DEFAULT_VISUAL_CATALOG_PATH);
    console.log(JSON.stringify({
      catalog_path: DEFAULT_VISUAL_CATALOG_PATH,
      aliases: FONT_ALIASES,
      direct_catalog_fonts: DIRECT_CATALOG_FONTS,
      checks
    }, null, 2));
    process.exit(0);
  }
  if (!opts.demo) {
    printHelp();
    throw new Error('Missing required flag: --demo <path/to/demo.html>');
  }
  if (!Number.isFinite(opts.fps) || opts.fps <= 0) {
    throw new Error(`Invalid --fps value: ${opts.fps}`);
  }

  const demoAbs = path.resolve(opts.demo);
  if (!fs.existsSync(demoAbs)) {
    throw new Error(`Demo file not found: ${demoAbs}`);
  }

  // v13 Hard Contract Gate: scene_manifest.json MUST exist and pass 6-layer + Non-PPT validation
  const manifestPath = resolveManifestPath(opts.manifest, demoAbs);
  const { manifest, manifestRaw, manifestSha256, registrySha256 } = validateManifestContractOnDisk(manifestPath);
  const manifestItems = Array.isArray(manifest.scenes) ? manifest.scenes : (manifest.beats || []);
  console.log(
    `[MANIFEST OK] ${manifestPath} (mode=${manifest.mode || 'manifest'}, format=${manifest.format}, scenes=${manifestItems.length}, sha256=${manifestSha256.slice(0, 12)})`
  );

  // v13 Human Visual Approval Gate: Full render (including --remux-only) requires matching APPROVAL.json
  // --stills and --preview-clips are allowed prior to approval ONLY when --remux-only is NOT set.
  if (opts.remuxOnly && (opts.stills || opts.previewClips)) {
    throw new Error('[APPROVAL GATE BLOCKED] Cannot combine --remux-only with --stills or --preview-clips.');
  }
  const isApprovalPackageMode = Boolean((opts.stills || opts.previewClips) && !opts.remuxOnly);
  if (!isApprovalPackageMode) {
    verifyHumanApprovalGate({
      approvalPath: opts.approval,
      manifestPath,
      manifestSha256,
      registrySha256
    });
  } else {
    console.log('[INFO] Approval package mode (--stills / --preview-clips): full-render APPROVAL.json check deferred.');
  }

  const demoStem = path.basename(demoAbs, path.extname(demoAbs));
  const engineDirAbs = path.resolve(opts.engineDir);
  const assetsAbs = resolveAssetsDir(opts.assets, demoAbs);
  const workDir = path.resolve(opts.workDir || path.join(process.cwd(), '.render_work', demoStem));
  const outPath = path.resolve(opts.out || path.join(workDir, `${demoStem}.mp4`));

  fs.mkdirSync(workDir, { recursive: true });
  const { stageDir, stageHtml } = stageWorkspace({
    demoAbs,
    engineDirAbs,
    assetsAbs,
    demoStem
  });

  let timingData = null;
  let timingRaw = '';
  if (opts.timing) {
    const timingAbs = path.resolve(opts.timing);
    if (!fs.existsSync(timingAbs)) {
      throw new Error(`Timing file not found: ${timingAbs}`);
    }
    timingRaw = fs.readFileSync(timingAbs, 'utf8');
    timingData = JSON.parse(timingRaw);
    console.log(`[INFO] Loaded audio-first timing.json: ${timingAbs} (total_dur=${timingData.total_dur}s)`);
  }

  // Fast --remux-only path: reuse existing seg_*.mp4 without touching fingerprint or launching Playwright!
  if (opts.remuxOnly) {
    console.log(`[REMUX-ONLY] Reusing existing seg_*.mp4 in ${workDir} (fingerprint & segments untouched)`);
    const segFiles = fs.readdirSync(workDir)
      .filter((f) => /^seg_\d+\.mp4$/.test(f))
      .sort((a, b) => Number(a.match(/\d+/)[0]) - Number(b.match(/\d+/)[0]));
    if (segFiles.length === 0) {
      throw new Error(`--remux-only requires existing seg_*.mp4 files in ${workDir}, but none were found.`);
    }
    const segPaths = segFiles.map((f) => path.join(workDir, f));
    for (const sp of segPaths) {
      if (!isValidSegment(sp)) {
        throw new Error(`Cached segment is invalid/corrupt: ${sp}`);
      }
    }

    const metaCacheFile = path.join(workDir, '.render_scenes_meta.json');
    let meta;
    let scenes;
    if (fs.existsSync(metaCacheFile)) {
      const cached = JSON.parse(fs.readFileSync(metaCacheFile, 'utf8'));
      meta = cached.meta;
      scenes = cached.scenes;
      if (timingData && Array.isArray(timingData.scenes)) {
        const parsed = parseMetaAndScenesFromDemoHtml(demoAbs, timingData);
        scenes = parsed.scenes;
        meta.totalDur = parsed.meta.totalDur;
      }
    } else {
      const parsed = parseMetaAndScenesFromDemoHtml(demoAbs, timingData);
      meta = parsed.meta;
      scenes = parsed.scenes;
    }

    const videoOnlyPath = path.join(stageDir, `${demoStem}_video_only.mp4`);
    console.log(`[INFO] Concatenating ${segPaths.length} existing segments (${segFiles.join(', ')})...`);
    concatSegments(segPaths, videoOnlyPath, stageDir);

    const probedDur = probeMediaDuration(videoOnlyPath);
    const effectiveDur =
      opts.maxSeconds > 0
        ? Math.min(probedDur || meta.totalDur, opts.maxSeconds)
        : (probedDur > 0 ? probedDur : meta.totalDur);

    console.log(`[INFO] Remuxing target-based audio mix (${effectiveDur.toFixed(2)}s)...`);
    const localFinalPath = path.join(stageDir, `${demoStem}_final.mp4`);
    mixAudioAndFinalize({
      videoOnlyPath,
      outPath: localFinalPath,
      meta,
      scenes,
      effectiveDur,
      assetsAbs,
      stageDir,
      workDir,
      voPath: opts.vo,
      voLufs: opts.voLufs,
      bgmBelowVoLu: opts.bgmBelowVoLu,
      sfxBelowVoDb: opts.sfxBelowVoDb,
      targetLufs: opts.targetLufs,
      truePeak: opts.truePeak
    });
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.copyFileSync(localFinalPath, outPath);
    fs.rmSync(localFinalPath, { force: true });
    fs.rmSync(videoOnlyPath, { force: true });

    const outSizeMb = (fs.statSync(outPath).size / (1024 * 1024)).toFixed(2);
    console.log(`[DONE] Remuxed ${outPath} (${outSizeMb} MB, ${effectiveDur.toFixed(2)}s)`);
    return;
  }

  // Video-only fingerprint: depends ONLY on demo HTML, engine, timing.json, fps, maxSeconds,
  // and video capture/encode code (excludes audio mixing section so audio tweaks never wipe seg_*.mp4!).
  const fpHash = crypto
    .createHash('sha256')
    .update(fs.readFileSync(demoAbs))
    .update(fs.readFileSync(path.join(engineDirAbs, 'editorial_engine.js')))
    .update(extractVideoCodeForFingerprint(__filename))
    .update(timingRaw)
    .update(manifestRaw)
    .update(`fps=${opts.fps}|max=${opts.maxSeconds}`)
    .digest('hex');
  const fpFile = path.join(workDir, '.render_fingerprint.json');
  if (opts.resume && fs.existsSync(fpFile)) {
    try {
      const prev = JSON.parse(fs.readFileSync(fpFile, 'utf8'));
      if (prev.hash !== fpHash) {
        const stale = fs.readdirSync(workDir).filter((f) => /^seg_\d+\.mp4$/.test(f));
        for (const f of stale) fs.rmSync(path.join(workDir, f), { force: true });
        if (stale.length > 0) {
          console.log(`[RESUME] Video source/config changed; cleared ${stale.length} stale cached segment(s).`);
        }
      }
    } catch {
      // Ignore corrupt fingerprint file
    }
  }
  if (!opts.stills) {
    fs.writeFileSync(fpFile, JSON.stringify({ hash: fpHash, demo: path.basename(demoAbs), fps: opts.fps, maxSeconds: opts.maxSeconds }, null, 2));
  }

  console.log(`[INFO] Demo: ${demoAbs}`);
  console.log(`[INFO] Assets: ${assetsAbs}`);
  console.log(`[INFO] Stage dir (local): ${stageDir}`);
  console.log(`[INFO] Work dir: ${workDir}`);

  // Use CommonJS createRequire so NODE_PATH (e.g. Colab /content/pw_env/node_modules) resolves cleanly!
  const require = createRequire(import.meta.url);
  const { chromium } = require('playwright');
  const browser = await chromium.launch({
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-dev-shm-usage',
      '--allow-file-access-from-files',
      '--autoplay-policy=no-user-gesture-required'
    ]
  });

  try {
    const context = await browser.newContext({
      viewport: { width: 1080, height: 1920 },
      deviceScaleFactor: 1
    });
    const page = await context.newPage();

    // Belt-and-suspenders export mode flag + timing.json + validated scene_manifest.json before page script executes
    await page.addInitScript(({ timingPayload, manifestPayload }) => {
      window.__EDITORIAL_EXPORT__ = true;
      if (timingPayload) {
        window.__EDITORIAL_TIMING__ = timingPayload;
      }
      if (manifestPayload) {
        window.__EDITORIAL_MANIFEST__ = manifestPayload;
      }
    }, { timingPayload: timingData, manifestPayload: manifest });

    page.on('console', (msg) => {
      const type = msg.type();
      if (type === 'warning' || type === 'error') {
        console.warn(`[BROWSER ${type.toUpperCase()}] ${msg.text()}`);
      }
    });
    page.on('pageerror', (err) => {
      console.error(`[BROWSER PAGEERROR] ${err.message}`);
    });

    const targetUrl = `${pathToFileURL(stageHtml).href}?export=1`;
    await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });

    // Inject @font-face local aliases so Linux Chromium maps Impact->Anton, Georgia->Gelasio,
    // Courier New->Courier Prime, Helvetica Neue->Inter, etc., then preload all catalog fonts.
    const catalogFontChecks = loadCatalogFontChecks(DEFAULT_VISUAL_CATALOG_PATH);
    const fontCss = buildFontAliasCss();
    await page.addStyleTag({ content: fontCss });

    const uniqueFontsToLoad = Array.from(
      new Set([
        ...DIRECT_CATALOG_FONTS,
        ...Object.keys(FONT_ALIASES),
        ...Object.values(FONT_ALIASES),
        ...catalogFontChecks.map((c) => c.family),
        ...catalogFontChecks.map((c) => c.target)
      ])
    );
    await page.evaluate((families) =>
      Promise.allSettled(
        families.flatMap((fam) => [
          document.fonts.load(`700 60px "${fam}"`),
          document.fonts.load(`400 60px "${fam}"`),
          document.fonts.load(`italic 700 60px "${fam}"`)
        ])
      ),
      uniqueFontsToLoad
    );

    // Self-test canvas font metrics for EVERY font in EVERY headline_stack & accent_stack of visual_catalog.json
    const fontCheck = await page.evaluate((checks) => {
      const c = document.createElement('canvas').getContext('2d');
      const w = (f) => {
        c.font = f;
        return c.measureText('ALARM 1202 Rg Wmi').width;
      };
      const baseSans = w('900 100px "Liberation Sans", sans-serif');
      return checks.map((item) => {
        const { fontSetId, stackRole, family, target, isAliased, spec } = item;
        const wMono = w(`${spec} "${family}", monospace`);
        const wSans = w(`${spec} "${family}", sans-serif`);
        const wSerif = w(`${spec} "${family}", serif`);
        const wtMono = w(`${spec} "${target}", monospace`);
        const wtSans = w(`${spec} "${target}", sans-serif`);
        // If family is genuinely present in Chromium, changing the fallback generic family does not alter measured width
        const familyResolved =
          Math.abs(wMono - wSans) <= 1.5 &&
          Math.abs(wMono - wSerif) <= 1.5;
        const targetResolved = Math.abs(wtMono - wtSans) <= 1.5;
        const aliasMatchesTarget = !isAliased || (targetResolved && Math.abs(wMono - wtMono) <= 2.0);
        const impactDistinct = family !== 'Impact' || Math.abs(wMono - baseSans) > 40;
        const ok = familyResolved && aliasMatchesTarget && impactDistinct;
        return {
          fontSetId,
          stackRole,
          family,
          target,
          isAliased,
          wa: Number(wMono.toFixed(1)),
          wt: Number(wtMono.toFixed(1)),
          familyResolved,
          aliasMatchesTarget,
          ok
        };
      });
    }, catalogFontChecks);
    for (const r of fontCheck) {
      const label = `[${r.fontSetId}/${r.stackRole}] ${r.family} -> ${r.target}`;
      if (!r.ok) {
        console.warn(
          `[WARN] Font missing/mismatch in Chromium: ${label} (${r.wa}px vs ${r.wt}px; resolved=${r.familyResolved}, aliasMatch=${r.aliasMatchesTarget})`
        );
      } else {
        console.log(`[FONT OK] ${label} (${r.wa}px)`);
      }
    }

    const { meta, scenes } = await waitForEngineReady(page);
    if (meta.width !== 1080 || meta.height !== 1920) {
      await page.setViewportSize({ width: meta.width, height: meta.height });
    }
    console.log(
      `[INFO] Loaded "${meta.title}" (${meta.width}x${meta.height}, ${meta.totalDur.toFixed(2)}s, ${scenes.length} scenes, exportMode=${meta.exportMode})`
    );

    const captureState = { mode: 'toDataURL' };

    // Fast QA stills mode: 1 PNG per scene midpoint
    if (opts.stills) {
      for (let i = 0; i < scenes.length; i++) {
        const sc = scenes[i];
        const midT = Math.max(0, Math.min(meta.totalDur - 0.001, sc.start + sc.dur * 0.5));
        const pngBuf = await captureFramePng(page, midT, meta.totalDur, captureState);
        const stillPath = path.join(workDir, `still_${String(i).padStart(2, '0')}.png`);
        fs.writeFileSync(stillPath, pngBuf);
        console.log(`[STILL] Scene ${i} (${sc.name}) @ ${midT.toFixed(2)}s -> ${stillPath}`);
      }
      console.log(`[DONE] Captured ${scenes.length} scene midpoint stills in ${workDir}`);
      if (!opts.previewClips) return;
    }

    // Approval Package short preview clips mode (3-5s per distinct scene/template type)
    if (opts.previewClips) {
      const previewDir = path.join(workDir, 'preview_clips');
      fs.mkdirSync(previewDir, { recursive: true });
      const encoderArgsPreview = getVideoEncoderArgs();
      const seenTypes = new Set();
      const clipSpecs = [];
      manifest.beats.forEach((beat, idx) => {
        const sceneType = String(beat.template || beat.scene_type || `type_${idx}`).replace(/[^a-zA-Z0-9_-]/g, '_');
        if (seenTypes.has(sceneType)) return;
        seenTypes.add(sceneType);
        let clipStart = Math.max(0, Number(beat.start) || 0);
        const clipDur = Math.max(3.0, Math.min(5.0, (Number(beat.end) - clipStart) + 1.5));
        const clipEnd = Math.min(meta.totalDur, clipStart + clipDur);
        if (clipEnd - clipStart < 3.0 && meta.totalDur >= 3.0) {
          clipStart = Math.max(0, clipEnd - Math.min(clipDur, meta.totalDur));
        }
        const startFrame = Math.round(clipStart * opts.fps);
        const endFrame = Math.max(startFrame + 2, Math.round(clipEnd * opts.fps));
        clipSpecs.push({ sceneType, beatId: beat.id != null ? beat.id : idx, clipStart, clipEnd, startFrame, endFrame });
      });
      for (const spec of clipSpecs) {
        const outClip = path.join(previewDir, `preview_${spec.sceneType}.mp4`);
        await renderFramesToMp4({
          page,
          captureState,
          frameFormat: opts.frameFormat,
          startFrame: spec.startFrame,
          endFrame: spec.endFrame,
          segEnd: spec.clipEnd,
          totalDur: meta.totalDur,
          fps: opts.fps,
          encoderArgs: encoderArgsPreview,
          outFile: outClip,
          label: `preview_${spec.sceneType} (beat ${spec.beatId})`
        });
        console.log(`[PREVIEW CLIP] ${spec.sceneType} [${spec.clipStart.toFixed(2)}s..${spec.clipEnd.toFixed(2)}s] -> ${outClip}`);
      }
      console.log(`[DONE] Rendered ${clipSpecs.length} approval preview clip(s) in ${previewDir}`);
      return;
    }

    const effectiveDur =
      opts.maxSeconds > 0 ? Math.min(meta.totalDur, opts.maxSeconds) : meta.totalDur;
    const totalFrames = Math.max(1, Math.round(effectiveDur * opts.fps));
    const encoderArgs = getVideoEncoderArgs();
    // Write FFmpeg outputs (-movflags +faststart) on local SSD (stageDir) first,
    // then copy to workDir/outPath to avoid Google Drive FUSE slowness/errors.
    const videoOnlyPath = path.join(stageDir, `${demoStem}_video_only.mp4`);

    if (opts.resume) {
      // Build active per-scene segments clipped to [0, effectiveDur]
      const activeSegments = [];
      for (let i = 0; i < scenes.length; i++) {
        const sc = scenes[i];
        const segStart = sc.start;
        if (segStart >= effectiveDur) break;
        const segEnd = Math.min(effectiveDur, sc.start + sc.dur);
        const startFrame = Math.round(segStart * opts.fps);
        const endFrame = Math.min(totalFrames, Math.round(segEnd * opts.fps));
        if (endFrame <= startFrame) continue;
        activeSegments.push({ idx: i, sc, segStart, segEnd, startFrame, endFrame });
      }
      if (activeSegments.length > 0) {
        activeSegments[activeSegments.length - 1].endFrame = totalFrames;
      }

      const segPaths = [];
      const pendingSegs = [];
      for (const seg of activeSegments) {
        const segName = `seg_${String(seg.idx).padStart(2, '0')}.mp4`;
        const segPath = path.join(workDir, segName);
        const localSegPath = path.join(stageDir, segName);
        segPaths.push(segPath);
        if (isValidSegment(segPath)) {
          console.log(`[RESUME] Skipping valid cached segment: ${segName}`);
          continue;
        }
        pendingSegs.push({ seg, segName, segPath, localSegPath });
      }

      const workerCount = Math.min(Math.max(1, opts.workers), Math.max(1, pendingSegs.length));
      if (workerCount > 1) {
        console.log(`[WORKERS] Rendering ${pendingSegs.length} segment(s) with ${workerCount} parallel browser workers (format=${opts.frameFormat})...`);
      }

      const workerPages = [{ page, captureState }];
      for (let w = 1; w < workerCount; w++) {
        const wp = await browser.newPage({
          viewport: { width: meta.width, height: meta.height },
          deviceScaleFactor: 1
        });
        await wp.addInitScript(({ timingPayload, manifestPayload }) => {
          window.__EDITORIAL_EXPORT__ = true;
          if (timingPayload) window.__EDITORIAL_TIMING__ = timingPayload;
          if (manifestPayload) window.__EDITORIAL_MANIFEST__ = manifestPayload;
        }, { timingPayload: timingData, manifestPayload: manifest });
        await wp.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
        await wp.addStyleTag({ content: fontCss });
        await wp.evaluate((families) =>
          Promise.allSettled(
            families.flatMap((fam) => [
              document.fonts.load(`700 60px "${fam}"`),
              document.fonts.load(`400 60px "${fam}"`),
              document.fonts.load(`italic 700 60px "${fam}"`)
            ])
          ),
          uniqueFontsToLoad
        );
        await waitForEngineReady(wp);
        workerPages.push({ page: wp, captureState: { mode: 'toDataURL' } });
      }

      let nextQueueIdx = 0;
      const runWorker = async (workerObj, wid) => {
        while (true) {
          const qi = nextQueueIdx++;
          if (qi >= pendingSegs.length) break;
          const { seg, segName, segPath, localSegPath } = pendingSegs[qi];
          await renderFramesToMp4({
            page: workerObj.page,
            captureState: workerObj.captureState,
            frameFormat: opts.frameFormat,
            startFrame: seg.startFrame,
            endFrame: seg.endFrame,
            segEnd: seg.segEnd,
            totalDur: meta.totalDur,
            fps: opts.fps,
            encoderArgs,
            outFile: localSegPath,
            label: `${workerCount > 1 ? `[W${wid}] ` : ''}${segName} (${seg.sc.name})`
          });
          fs.copyFileSync(localSegPath, segPath);
          fs.rmSync(localSegPath, { force: true });
        }
      };

      try {
        await Promise.all(workerPages.map((wObj, wid) => runWorker(wObj, wid)));
      } finally {
        for (let w = 1; w < workerPages.length; w++) {
          await workerPages[w].page.close().catch(() => {});
        }
      }

      console.log(`[INFO] Concatenating ${segPaths.length} segments...`);
      concatSegments(segPaths, videoOnlyPath, stageDir);
    } else {
      await renderFramesToMp4({
        page,
        captureState,
        frameFormat: opts.frameFormat,
        startFrame: 0,
        endFrame: totalFrames,
        segEnd: effectiveDur,
        totalDur: meta.totalDur,
        fps: opts.fps,
        encoderArgs,
        outFile: videoOnlyPath,
        label: demoStem
      });
    }

    // Save resolved scene/meta snapshot for fast --remux-only runs
    fs.writeFileSync(
      path.join(workDir, '.render_scenes_meta.json'),
      JSON.stringify({ meta, scenes }, null, 2) + '\n',
      'utf8'
    );

    console.log('[INFO] Mixing target-based audio tracks (BGM + SFX' + (opts.vo ? ' + VO loudnorm/ducking' : '') + ')...');
    const localFinalPath = path.join(stageDir, `${demoStem}_final.mp4`);
    mixAudioAndFinalize({
      videoOnlyPath,
      outPath: localFinalPath,
      meta,
      scenes,
      effectiveDur,
      assetsAbs,
      stageDir,
      workDir,
      voPath: opts.vo,
      voLufs: opts.voLufs,
      bgmBelowVoLu: opts.bgmBelowVoLu,
      sfxBelowVoDb: opts.sfxBelowVoDb,
      targetLufs: opts.targetLufs,
      truePeak: opts.truePeak
    });
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.copyFileSync(localFinalPath, outPath);
    fs.rmSync(localFinalPath, { force: true });
    fs.rmSync(videoOnlyPath, { force: true });

    const outSizeMb = (fs.statSync(outPath).size / (1024 * 1024)).toFixed(2);
    console.log(`[DONE] Rendered ${outPath} (${outSizeMb} MB, ${effectiveDur.toFixed(2)}s @ ${opts.fps}fps)`);
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(`[ERROR] ${err.message}`);
  process.exit(1);
});
