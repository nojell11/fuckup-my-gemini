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
  --stills               Capture 1 PNG per scene midpoint into work-dir and exit 0
  --max-seconds <num>    Limit render duration for fast smoke tests (default: 0 = full)
  --resume               Render per-scene segments (seg_00.mp4..) and skip valid existing ones
  --timing <file.json>   Optional audio-first timing.json from align_tts.py (overrides scene start/dur)
  --vo <audio>           Optional voiceover file (.wav / .mp3)
  --bgm-duck-db <num>    BGM gain in dB when --vo is provided (default: -16)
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
    stills: false,
    maxSeconds: 0,
    resume: false,
    timing: null,
    vo: null,
    bgmDuckDb: -16,
    help: false
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') {
      opts.help = true;
      continue;
    }
    if (arg === '--stills') {
      opts.stills = true;
      continue;
    }
    if (arg === '--resume') {
      opts.resume = true;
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
      case '--max-seconds': opts.maxSeconds = Number(val); break;
      case '--timing': opts.timing = val; break;
      case '--vo': opts.vo = val; break;
      case '--bgm-duck-db': opts.bgmDuckDb = Number(val); break;
      default:
        throw new Error(`Unknown argument: ${arg}`);
    }
  }

  return opts;
}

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
      '-i', 'color=black:s=64x64:d=0.1',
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

async function captureFramePng(page, t, totalDur, captureState) {
  if (captureState.mode === 'toDataURL') {
    try {
      const dataUrl = await page.evaluate(
        ({ time, dur }) => {
          window.renderAt(time, dur);
          const c = document.getElementById('c');
          return c.toDataURL('image/png');
        },
        { time: t, dur: totalDur }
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
  return page.locator('#c').screenshot({ type: 'png' });
}

async function renderFramesToMp4({
  page,
  captureState,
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

  const ffArgs = [
    '-y',
    '-hide_banner',
    '-loglevel', 'error',
    '-f', 'image2pipe',
    '-vcodec', 'png',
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
      const pngBuf = await captureFramePng(page, t, totalDur, captureState);
      if (!ff.stdin.write(pngBuf)) {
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

function mixAudioAndFinalize({
  videoOnlyPath,
  outPath,
  meta,
  scenes,
  effectiveDur,
  assetsAbs,
  stageDir,
  voPath,
  bgmDuckDb
}) {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });

  const inputs = ['-i', videoOnlyPath];
  const filterParts = [];
  const mixLabels = [];
  let nextIdx = 1;

  // 1. Optional Voiceover
  let hasVo = false;
  let voIdx = -1;
  if (voPath) {
    const absVo = path.resolve(voPath);
    if (fs.existsSync(absVo)) {
      hasVo = true;
      voIdx = nextIdx++;
      inputs.push('-i', absVo);
    } else {
      console.warn(`[WARN] Voiceover file not found, skipping --vo: ${absVo}`);
    }
  }

  // 2. Background Music
  const bgmResolved = resolveAudioFile(meta.defaultBgm, assetsAbs, stageDir);
  let hasBgm = false;
  let bgmIdx = -1;
  if (bgmResolved) {
    hasBgm = true;
    bgmIdx = nextIdx++;
    inputs.push('-stream_loop', '-1', '-i', bgmResolved);
  } else if (meta.defaultBgm) {
    console.warn(`[WARN] Missing BGM audio file: ${meta.defaultBgm}`);
  }

  // 3. Per-scene SFX
  const sfxMap = meta.sfxMap || {
    whoosh: 'assets/sfx_whoosh.mp3',
    paper: 'assets/sfx_paper.mp3',
    pop: 'assets/sfx_pop.mp3',
    boom: 'assets/sfx_boom.mp3'
  };
  const sfxEvents = [];
  for (const sc of scenes) {
    if (!sc.sfx || sc.start >= effectiveDur) continue;
    const rawSfx = sfxMap[sc.sfx] || sc.sfx;
    const resolved = resolveAudioFile(rawSfx, assetsAbs, stageDir);
    if (!resolved) {
      console.warn(`[WARN] Missing SFX audio file for scene ${sc.id} (${sc.sfx}): ${rawSfx}`);
      continue;
    }
    const idx = nextIdx++;
    inputs.push('-i', resolved);
    sfxEvents.push({
      idx,
      delayMs: Math.max(0, Math.round(sc.start * 1000)),
      gainDb: sc.sfx === 'boom' ? -4 : -6
    });
  }

  // If no audio inputs resolved, copy silent video cleanly
  if (!hasVo && !hasBgm && sfxEvents.length === 0) {
    console.warn('[WARN] No valid audio files found; exporting silent MP4.');
    const copyRes = spawnSync(
      'ffmpeg',
      ['-y', '-hide_banner', '-loglevel', 'error', '-i', videoOnlyPath, '-c', 'copy', '-movflags', '+faststart', outPath],
      { encoding: 'utf8' }
    );
    if (copyRes.status !== 0) {
      throw new Error(`FFmpeg finalize failed: ${copyRes.stderr}`);
    }
    return;
  }

  const durStr = effectiveDur.toFixed(3);
  const fadeDur = Math.min(0.35, Math.max(0.05, effectiveDur * 0.15));
  const fadeStart = Math.max(0, effectiveDur - fadeDur).toFixed(3);

  if (hasVo && hasBgm) {
    filterParts.push(
      `[${voIdx}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:${durStr},asetpts=PTS-STARTPTS,asplit=2[vo_main][vo_sc]`
    );
    filterParts.push(
      `[${bgmIdx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=${bgmDuckDb}dB,atrim=0:${durStr},asetpts=PTS-STARTPTS[bgm_pre]`
    );
    filterParts.push(
      `[bgm_pre][vo_sc]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=350[bgm_duck]`
    );
    mixLabels.push('[vo_main]', '[bgm_duck]');
  } else if (hasVo) {
    filterParts.push(
      `[${voIdx}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:${durStr},asetpts=PTS-STARTPTS[vo_main]`
    );
    mixLabels.push('[vo_main]');
  } else if (hasBgm) {
    filterParts.push(
      `[${bgmIdx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=-8dB,atrim=0:${durStr},asetpts=PTS-STARTPTS[bgm_lvl]`
    );
    mixLabels.push('[bgm_lvl]');
  }

  sfxEvents.forEach((ev, n) => {
    const lbl = `[sfx_${n}]`;
    const delayFilter = ev.delayMs > 0 ? `,adelay=${ev.delayMs}|${ev.delayMs}` : '';
    filterParts.push(
      `[${ev.idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=${ev.gainDb}dB${delayFilter},atrim=0:${durStr},asetpts=PTS-STARTPTS${lbl}`
    );
    mixLabels.push(lbl);
  });

  if (mixLabels.length === 1) {
    filterParts.push(
      `${mixLabels[0]}atrim=0:${durStr},afade=t=out:st=${fadeStart}:d=${fadeDur.toFixed(3)},alimiter=limit=0.95[aout]`
    );
  } else {
    filterParts.push(
      `${mixLabels.join('')}amix=inputs=${mixLabels.length}:duration=longest:dropout_transition=0:normalize=0,atrim=0:${durStr},afade=t=out:st=${fadeStart}:d=${fadeDur.toFixed(3)},alimiter=limit=0.95[aout]`
    );
  }

  const ffArgs = [
    '-y',
    '-hide_banner',
    '-loglevel', 'error',
    ...inputs,
    '-filter_complex', filterParts.join(';'),
    '-map', '0:v:0',
    '-map', '[aout]',
    '-c:v', 'copy',
    '-c:a', 'aac',
    '-b:a', '192k',
    '-ar', '48000',
    '-ac', '2',
    '-shortest',
    '-movflags', '+faststart',
    outPath
  ];

  const mixRes = spawnSync('ffmpeg', ffArgs, { encoding: 'utf8' });
  if (mixRes.status !== 0) {
    throw new Error(`FFmpeg audio mix failed: ${mixRes.stderr}`);
  }
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    printHelp();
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

  // Invalidate stale --resume segments automatically when demo HTML, engine, renderer, timing, fps, or maxSeconds change
  const fpHash = crypto
    .createHash('sha256')
    .update(fs.readFileSync(demoAbs))
    .update(fs.readFileSync(path.join(engineDirAbs, 'editorial_engine.js')))
    .update(fs.readFileSync(__filename))
    .update(timingRaw)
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
          console.log(`[RESUME] Source/config changed; cleared ${stale.length} stale cached segment(s).`);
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

    // Belt-and-suspenders export mode flag + optional audio-first timing.json before any page script executes
    await page.addInitScript((timingPayload) => {
      window.__EDITORIAL_EXPORT__ = true;
      if (timingPayload) {
        window.__EDITORIAL_TIMING__ = timingPayload;
      }
    }, timingData);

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

    // Inject @font-face local aliases so Linux Chromium maps Impact->Anton, Georgia->Gelasio, etc.
    // even when fontconfig skips non-metric-compatible substitutions, then preload canvas fonts.
    const FONT_ALIASES = {
      'Impact': 'Anton',
      'Arial Black': 'Anton',
      'Georgia': 'Gelasio',
      'Times New Roman': 'Gelasio',
      'Segoe UI': 'Liberation Sans',
      'Rockwell': 'Roboto Slab',
      'Cambria': 'Roboto Slab',
      'Consolas': 'JetBrains Mono',
      'Arial Narrow': 'Oswald',
      'Segoe Script': 'Caveat'
    };
    // Register full + PostScript local() font names split by weight so Bold selects true Bold TTF
    const fontCss = [
      ...Object.entries(FONT_ALIASES).flatMap(([alias, t]) => [
        `@font-face{font-family:"${alias}";src:local("${t} Regular"),local("${t}-Regular"),local("${t}");font-weight:100 500;font-style:normal;}`,
        `@font-face{font-family:"${alias}";src:local("${t} Bold"),local("${t}-Bold"),local("${t} Regular"),local("${t}-Regular"),local("${t}");font-weight:600 900;font-style:normal;}`
      ]),
      `@font-face{font-family:"Georgia";src:local("Gelasio Italic"),local("Gelasio-Italic"),local("Gelasio Regular"),local("Gelasio");font-weight:100 500;font-style:italic;}`,
      `@font-face{font-family:"Georgia";src:local("Gelasio Bold Italic"),local("Gelasio-BoldItalic"),local("Gelasio Italic"),local("Gelasio-Italic"),local("Gelasio");font-weight:600 900;font-style:italic;}`,
      `@font-face{font-family:"Times New Roman";src:local("Gelasio Italic"),local("Gelasio-Italic"),local("Gelasio Regular"),local("Gelasio");font-weight:100 500;font-style:italic;}`,
      `@font-face{font-family:"Times New Roman";src:local("Gelasio Bold Italic"),local("Gelasio-BoldItalic"),local("Gelasio Italic"),local("Gelasio-Italic"),local("Gelasio");font-weight:600 900;font-style:italic;}`
    ].join('\n');
    await page.addStyleTag({ content: fontCss });
    await page.evaluate(() =>
      Promise.allSettled(
        [
          '900 100px Impact',
          '700 60px Georgia',
          'italic 700 60px Georgia',
          '900 60px "Roboto Slab"',
          '700 28px "JetBrains Mono"',
          '700 60px Oswald',
          '700 48px Caveat'
        ].map((f) => document.fonts.load(f))
      )
    );

    // Self-test canvas font metrics: confirm alias differs from monospace AND matches target font metrics
    const fontCheck = await page.evaluate(() => {
      const c = document.createElement('canvas').getContext('2d');
      const w = (f) => {
        c.font = f;
        return c.measureText('ALARM 1202 Rg').width;
      };
      const baseMono = w('900 100px monospace');
      const baseSans = w('900 100px "Liberation Sans", sans-serif');
      const pairs = [
        ['Impact', '900 100px', 'Anton'],
        ['Georgia', '700 100px', 'Gelasio'],
        ['Roboto Slab', '700 100px', 'Roboto Slab'],
        ['Oswald', '700 100px', 'Oswald']
      ];
      return pairs.map(([alias, spec, target]) => {
        const wa = w(`${spec} "${alias}", monospace`);
        const wt = w(`${spec} "${target}", monospace`);
        const ok =
          Math.abs(wa - baseMono) > 1 &&
          Math.abs(wa - wt) <= 2 &&
          (alias !== 'Impact' || Math.abs(wa - baseSans) > 40);
        return { alias, target, wa: Number(wa.toFixed(1)), wt: Number(wt.toFixed(1)), ok };
      });
    });
    for (const r of fontCheck) {
      if (!r.ok) {
        console.warn(`[WARN] Font alias mismatch in Chromium: ${r.alias} (${r.wa}px) vs ${r.target} (${r.wt}px)`);
      } else {
        console.log(`[FONT OK] ${r.alias} -> ${r.target} (${r.wa}px)`);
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
      for (const seg of activeSegments) {
        const segName = `seg_${String(seg.idx).padStart(2, '0')}.mp4`;
        const segPath = path.join(workDir, segName);
        const localSegPath = path.join(stageDir, segName);
        segPaths.push(segPath);
        if (isValidSegment(segPath)) {
          console.log(`[RESUME] Skipping valid cached segment: ${segName}`);
          continue;
        }
        await renderFramesToMp4({
          page,
          captureState,
          startFrame: seg.startFrame,
          endFrame: seg.endFrame,
          segEnd: seg.segEnd,
          totalDur: meta.totalDur,
          fps: opts.fps,
          encoderArgs,
          outFile: localSegPath,
          label: `${segName} (${seg.sc.name})`
        });
        fs.copyFileSync(localSegPath, segPath);
        fs.rmSync(localSegPath, { force: true });
      }

      console.log(`[INFO] Concatenating ${segPaths.length} segments...`);
      concatSegments(segPaths, videoOnlyPath, stageDir);
    } else {
      await renderFramesToMp4({
        page,
        captureState,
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

    console.log('[INFO] Mixing audio tracks (BGM + SFX' + (opts.vo ? ' + VO ducking' : '') + ')...');
    const localFinalPath = path.join(stageDir, `${demoStem}_final.mp4`);
    mixAudioAndFinalize({
      videoOnlyPath,
      outPath: localFinalPath,
      meta,
      scenes,
      effectiveDur,
      assetsAbs,
      stageDir,
      voPath: opts.vo,
      bgmDuckDb: opts.bgmDuckDb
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
