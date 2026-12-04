/**
 * Editorial Motion v13 — Enforced 6-Layer Parallax, Non-PPT Transitions & Manifest Engine
 * Technically enforces references/visual_grammar.md, style_presets.md, and quality_gate.md:
 * - Blocks flat PPT primitives (fillRect, strokeRect, roundRect, drawRectCover, UI cards) in scene API.
 * - Enforces complete 6-layer depth stack per beat:
 *     1. Background (0.2x-0.4x parallax)
 *     2. Z-Sandwich Typography (depth-masked behind Subject PNG alpha cutout)
 *     3. Subject Cutout (1.0x parallax, verified real alpha channel)
 *     4. Foreground DOF Blur (1.3x-1.8x parallax, pre-baked Gaussian blur 8-18px, Enter->Act->Exit)
 *     5. TextureLabs Surface Overlay (verified real provenance, zero fallback noise)
 *     6. 35mm Film Grain Boil (8-12fps)
 * - Supports stepped stop-motion prop puppetry (6-12fps) around anatomical pivots.
 * - Restricts manifest transitions to the 4 Non-PPT overlap transitions:
 *     z_axis_photo_dive, fg_lens_occlusion_wipe, continuous_world_pan, color_wall_split_wipe.
 * - Validates scene_manifest.json contract and refuses incomplete/flat scenes or fallback textures.
 */
(function(global) {
const W = 1080, H = 1920, TRANS_DUR = 0.42;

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

const LAYER_LIMITS = {
  bgSpeedMin: 0.2,
  bgSpeedMax: 0.4,
  subjectSpeed: 1.0,
  fgSpeedMin: 1.3,
  fgSpeedMax: 1.8,
  dofPxMin: 8,
  dofPxMax: 18,
  grainFpsMin: 8,
  grainFpsMax: 12,
  puppetFpsMin: 6,
  puppetFpsMax: 12,
  shortBeatMin: 1.5,
  shortBeatMax: 3.0,
  longBeatMin: 4.0,
  longBeatMax: 7.0
};

const RAW_CTX_SYM = Symbol('editorial_raw_ctx');

function unwrapCtx(ctx) {
  return (ctx && ctx[RAW_CTX_SYM]) ? ctx[RAW_CTX_SYM] : ctx;
}

/**
 * Guarded 2D context passed to custom scene render hooks in strict manifest mode.
 * Technically blocks flat PPT/UI primitives (fillRect, strokeRect, roundRect)
 * so manifest beats MUST use the 6-layer editorial primitives instead of flat boxes.
 */
function createGuardedSceneContext(rawCtx) {
  if (!rawCtx || rawCtx[RAW_CTX_SYM]) return rawCtx;
  const BLOCKED_METHODS = new Set(['fillRect', 'strokeRect', 'roundRect']);
  return new Proxy(rawCtx, {
    get(target, prop) {
      if (prop === RAW_CTX_SYM) return target;
      if (BLOCKED_METHODS.has(prop)) {
        return function blockedFlatPrimitive() {
          throw new Error(
            `[editorial-motion] Flat primitive ctx.${String(prop)}() is blocked in scene API. ` +
            'Use 6-layer EM primitives (renderLayeredBeat, drawParallaxLayer, drawZSandwichText, drawForegroundDofLayer, drawCutoutPuppet, traceTornRect).'
          );
        };
      }
      const val = target[prop];
      return typeof val === 'function' ? val.bind(target) : val;
    },
    set(target, prop, value) {
      if (prop === 'filter') {
        const v = String(value == null ? '' : value).trim().toLowerCase();
        if (v !== '' && v !== 'none') {
          throw new Error(
            `[editorial-motion] Live per-frame ctx.filter='${value}' is blocked in scene API. ` +
            'Use pre-baked foreground DOF blur via drawForegroundDofLayer().'
          );
        }
      }
      target[prop] = value;
      return true;
    }
  });
}

/**
 * Filter-guarded 2D context for v14 bespoke custom scenes (mountEditorialPreview / Apollo 11 standard).
 * Always blocks slow live per-frame ctx.filter while permitting editorial world-building scrims,
 * maps, data bars, drafting grids, and archival borders alongside genuine cutouts & TextureLabs.
 */
function createCustomSceneContext(rawCtx) {
  if (!rawCtx || rawCtx[RAW_CTX_SYM]) return rawCtx;
  return new Proxy(rawCtx, {
    get(target, prop) {
      if (prop === RAW_CTX_SYM) return target;
      const val = target[prop];
      return typeof val === 'function' ? val.bind(target) : val;
    },
    set(target, prop, value) {
      if (prop === 'filter') {
        const v = String(value == null ? '' : value).trim().toLowerCase();
        if (v !== '' && v !== 'none') {
          throw new Error(
            `[editorial-motion] Live per-frame ctx.filter='${value}' is blocked in custom scene API. ` +
            'Pre-bake blur once in CACHE or via drawForegroundDofLayer().'
          );
        }
      }
      target[prop] = value;
      return true;
    }
  });
}

function drawRectCover(ctx, img, x, y, w, h, alpha = 1.0) {
  if (!img) return;
  const iw = img.naturalWidth || img.width || 0;
  const ih = img.naturalHeight || img.height || 0;
  if (!iw || !ih) return;
  const sc = Math.max(w / iw, h / ih);
  const dw = iw * sc;
  const dh = ih * sc;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
  ctx.restore();
}

const DEFAULT_FONTS = {
  label: 'Impact, "Arial Black", sans-serif',
  ui: '"Segoe UI", Impact, sans-serif',
  serif: 'Georgia, "Times New Roman", serif',
  mono: 'Consolas, "Courier New", monospace'
};

const DEFAULT_BGM_LIST = [
  { src: 'bgm_1_dramatic.mp3',  label: '1. Dramatic Pulse',    mood: 'Crisis/Finance',  fileLabel: '493.mp3' },
  { src: 'bgm_2_cinematic.mp3', label: '2. Cinematic Tension', mood: 'Tech/Space',      fileLabel: '614.mp3' },
  { src: 'bgm_3_suspense.mp3',  label: '3. Dark Archival',     mood: 'Crime/Mystery',   fileLabel: 'dark.mp3' },
  { src: 'bgm_4_calm.mp3',      label: '4. Calm Reflective',   mood: 'Cosmic/Poetic',   fileLabel: 'calm.mp3' },
  { src: 'bgm_5_funky.mp3',     label: '5. Funky Groove',      mood: 'Business/Versus', fileLabel: 'funky.mp3' }
];

const DEFAULT_SFX_MAP = {
  whoosh: 'sfx_whoosh.mp3',
  paper:  'sfx_paper.mp3',
  pop:    'sfx_pop.mp3',
  boom:   'sfx_boom.mp3'
};

let activeW = W;
let activeH = H;
let activeFonts = { ...DEFAULT_FONTS };
let activeChannelConfig = {
  assetsBase: 'assets/',
  fonts: { ...DEFAULT_FONTS },
  bgmList: DEFAULT_BGM_LIST,
  sfxMap: { ...DEFAULT_SFX_MAP }
};

function getSize() {
  return { width: activeW, height: activeH };
}

function getFonts() {
  return { ...activeFonts };
}

function getChannelConfig() {
  return {
    ...activeChannelConfig,
    fonts: { ...activeFonts }
  };
}

function normalizeBase(base) {
  if (typeof base !== 'string') return 'assets/';
  if (base === '') return '';
  return base.endsWith('/') ? base : base + '/';
}

function resolveAssetPath(base, path) {
  if (!path || typeof path !== 'string') return '';
  if (/^(?:https?:|file:|data:|blob:|\/|\.\.?\/)/i.test(path)) return path;
  if (base && path.startsWith(base)) return path;
  if (path.includes('/')) return path;
  return base + path;
}

function detectExportMode(config) {
  if (config && config.exportMode === true) return true;
  if (global.__EDITORIAL_EXPORT__ === true) return true;
  try {
    if (global.location && typeof global.location.search === 'string') {
      const params = new URLSearchParams(global.location.search);
      const val = params.get('export');
      if (val === '1' || val === 'true') return true;
    }
  } catch (_) {}
  return false;
}

function formatTime(sec) {
  const s = Math.max(0, Number.isFinite(sec) ? sec : 0);
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const rem = (s % 60).toFixed(2).padStart(5, '0');
  return `${mm}:${rem}`;
}

function escapeAttr(str) {
  return String(str == null ? '' : str)
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function finiteNum(val) {
  if (val === null || val === undefined || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) ? n : null;
}

function normalizeAnchorToken(val) {
  return String(val == null ? '' : val)
    .toLowerCase()
    .replace(/^[^a-z0-9]+|[^a-z0-9]+$/g, '')
    .trim();
}

function hasTimingData(sc) {
  if (!sc || typeof sc !== 'object') return false;
  if (sc._timingHydrated === true) return true;
  if (sc.anchors && typeof sc.anchors === 'object' && !Array.isArray(sc.anchors) && Object.keys(sc.anchors).length > 0) {
    return true;
  }
  if (Array.isArray(sc.words) && sc.words.some(w => w && w.matched !== false && finiteNum(w.t0) !== null)) {
    return true;
  }
  return finiteNum(sc.t_anchor) !== null || finiteNum(sc.t_in) !== null;
}

function getAnchorLocalT(sc, key, fallbackRatio = 0.25, offset = -0.05) {
  const scDur = (sc && finiteNum(sc.dur) !== null && Number(sc.dur) > 0) ? Number(sc.dur) : 4.0;
  const fallback = scDur * fallbackRatio;
  if (!sc || typeof sc !== 'object') return fallback;

  const scStart = finiteNum(sc.start) !== null ? Number(sc.start) : 0;
  const keyStr = key == null ? '' : String(key).trim();
  const keyLower = keyStr.toLowerCase();
  const keyClean = normalizeAnchorToken(keyStr);
  const useDefaultOffset = offset === -0.05;

  // If no key is provided, resolve from scene-level primary anchor
  if (!keyStr) {
    const tIn = finiteNum(sc.t_in);
    const tAnchor = finiteNum(sc.t_anchor);
    const tAbs = (!useDefaultOffset && tAnchor !== null)
      ? (tAnchor + offset)
      : (tIn !== null ? tIn : (tAnchor !== null ? tAnchor + offset : null));
    if (tAbs !== null) return Math.max(0, tAbs - scStart);
    return fallback;
  }

  // 1. Lookup in sc.anchors (case-insensitive / punctuation-stripped)
  if (sc.anchors && typeof sc.anchors === 'object' && !Array.isArray(sc.anchors)) {
    let entry = null;
    if (Object.prototype.hasOwnProperty.call(sc.anchors, keyStr)) {
      entry = sc.anchors[keyStr];
    } else {
      const aKeys = Object.keys(sc.anchors);
      for (let i = 0; i < aKeys.length; i++) {
        const ak = aKeys[i];
        const cand = sc.anchors[ak];
        if (ak.toLowerCase() === keyLower ||
            (keyClean && normalizeAnchorToken(ak) === keyClean) ||
            (cand && keyClean && normalizeAnchorToken(cand.word) === keyClean)) {
          entry = cand;
          break;
        }
      }
    }
    if (entry && typeof entry === 'object' && entry.matched !== false) {
      const t0 = finiteNum(entry.t0);
      const tIn = finiteNum(entry.t_in);
      const tAbs = (!useDefaultOffset && t0 !== null)
        ? (t0 + offset)
        : (tIn !== null ? tIn : (t0 !== null ? t0 + offset : null));
      if (tAbs !== null) return Math.max(0, tAbs - scStart);
    }
  }

  // 2. Check scene-level anchorWord when it matches key
  if (sc.anchorWord && keyClean && normalizeAnchorToken(sc.anchorWord) === keyClean) {
    const tIn = finiteNum(sc.t_in);
    const tAnchor = finiteNum(sc.t_anchor);
    const tAbs = (!useDefaultOffset && tAnchor !== null)
      ? (tAnchor + offset)
      : (tIn !== null ? tIn : (tAnchor !== null ? tAnchor + offset : null));
    if (tAbs !== null) return Math.max(0, tAbs - scStart);
  }

  // 3. Fallback: scan sc.words for a matched Whisper-aligned word
  if (Array.isArray(sc.words) && keyClean) {
    for (let i = 0; i < sc.words.length; i++) {
      const w = sc.words[i];
      if (!w || w.matched === false) continue;
      const t0 = finiteNum(w.t0);
      if (t0 === null) continue;
      const wClean = normalizeAnchorToken(w.w != null ? w.w : w.word);
      const spokenClean = normalizeAnchorToken(w.spoken_w);
      if (wClean === keyClean || (spokenClean && spokenClean === keyClean)) {
        return Math.max(0, (t0 + offset) - scStart);
      }
    }
  }

  // 4. Standalone preview fallback (no timing.json anchor/word match)
  return fallback;
}

const clamp01 = x => Math.max(0, Math.min(1, x));
const easeOut = x => { x = clamp01(x); return 1 - Math.pow(1 - x, 3); };
const easeOutQuart = x => { x = clamp01(x); return 1 - Math.pow(1 - x, 4); };
const easeOutExpo = x => { x = clamp01(x); return x === 1 ? 1 : 1 - Math.pow(2, -10 * x); };
const easeIn = x => { x = clamp01(x); return x * x * x; };
const easeInOut = x => { x = clamp01(x); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const easeOutBack = x => { x = clamp01(x); const c1 = 1.4, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); };
const lerp = (a, b, t) => a + (b - a) * t;
const seeded = n => { const x = Math.sin(n * 127.1) * 43758.5453; return x - Math.floor(x); };
const stepped = (t, fps = 9) => Math.floor(t * fps) / fps;

// K25 Impact Shake helper: decaying damped sinusoid
function impactShake(tSinceHit, amp = 34, decay = 8.5, freq = 18) {
  if (tSinceHit < 0 || tSinceHit > 0.65) return { x: 0, y: 0, roll: 0 };
  const env = amp * Math.exp(-decay * tSinceHit);
  return {
    x: env * Math.sin(freq * tSinceHit * Math.PI * 2),
    y: env * 0.65 * Math.cos(freq * 1.15 * tSinceHit * Math.PI * 2),
    roll: (env / amp) * 0.032 * Math.sin(freq * 0.8 * tSinceHit * Math.PI * 2)
  };
}

// Unified 2.5D Camera Transform (supports Position, Scale, Roll/Dutch Angle, & per-depth parallax)
function withCam(ctx, cam, depth, fn) {
  ctx.save();
  const z = 1 + ((cam.zoom || 1) - 1) * depth;
  const rx = (cam.x || 0) * depth + (cam.shakeX || 0) * Math.max(0.4, depth);
  const ry = (cam.y || 0) * depth + (cam.shakeY || 0) * Math.max(0.4, depth);
  const roll = (cam.roll || 0) * (depth > 0 ? 1 : 0);
  ctx.translate(activeW / 2 - rx, activeH / 2 - ry);
  if (roll) ctx.rotate(roll);
  ctx.scale(z, z);
  ctx.translate(-activeW / 2, -activeH / 2);
  fn();
  ctx.restore();
}

function drawCover(ctx, img, ox, oy, zoom = 1.0, alpha = 1.0) {
  if (!img || (!img.naturalWidth && !img.width)) return;
  const raw = unwrapCtx(ctx);
  const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height;
  raw.save(); raw.globalAlpha = alpha;
  const s = Math.max(activeW / iw, activeH / ih) * zoom;
  raw.drawImage(img, (activeW - iw * s) / 2 + ox, (activeH - ih * s) / 2 + oy, iw * s, ih * s);
  raw.restore();
}

// Runtime alpha-channel verification cache (prevents opaque rectangular photos from masquerading as cutouts)
const _ALPHA_VERIFIED_CACHE = new WeakMap();
const _DOF_BLUR_CACHE = new WeakMap();

function verifyCutoutAlphaRuntime(img, label = 'cutout') {
  if (!img) throw new Error(`[editorial-motion] Missing cutout image for '${label}'`);
  const iw = img.naturalWidth || img.width || 0;
  const ih = img.naturalHeight || img.height || 0;
  if (!iw || !ih) throw new Error(`[editorial-motion] Unloaded/empty cutout image for '${label}'`);
  if (_ALPHA_VERIFIED_CACHE.has(img)) {
    const cached = _ALPHA_VERIFIED_CACHE.get(img);
    if (!cached.passed) throw new Error(cached.reason);
    return cached;
  }
  if (typeof document === 'undefined') {
    return { passed: true, transparentRatio: null, skippedInHeadlessNode: true };
  }
  const sw = Math.min(128, iw);
  const sh = Math.min(128, ih);
  const probe = document.createElement('canvas');
  probe.width = sw;
  probe.height = sh;
  const pctx = probe.getContext('2d', { willReadFrequently: true });
  pctx.clearRect(0, 0, sw, sh);
  pctx.drawImage(img, 0, 0, sw, sh);
  const data = pctx.getImageData(0, 0, sw, sh).data;
  const total = sw * sh;
  let transCount = 0;
  let opaqueCount = 0;
  let minX = sw, maxX = -1, minY = sh, maxY = -1;
  for (let y = 0; y < sh; y++) {
    for (let x = 0; x < sw; x++) {
      const a = data[(y * sw + x) * 4 + 3];
      if (a < 20) {
        transCount++;
      } else {
        if (a > 235) opaqueCount++;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  const transparentRatio = transCount / total;
  const opaqueRatio = opaqueCount / total;
  let bboxFillRatio = 1.0;
  if (maxX >= minX && maxY >= minY) {
    const bboxArea = (maxX - minX + 1) * (maxY - minY + 1);
    bboxFillRatio = (total - transCount) / bboxArea;
  }
  let reason = '';
  if (transparentRatio < 0.05) {
    reason = `[editorial-motion] Cutout '${label}' failed real alpha check (transparentRatio=${(transparentRatio * 100).toFixed(1)}% < 5%; opaque rectangular photo rejected)`;
  } else if (transparentRatio > 0.92) {
    reason = `[editorial-motion] Cutout '${label}' failed real alpha check (transparentRatio=${(transparentRatio * 100).toFixed(1)}% > 92%; nearly empty mask)`;
  } else if (opaqueRatio < 0.04) {
    reason = `[editorial-motion] Cutout '${label}' failed real alpha check (opaqueRatio=${(opaqueRatio * 100).toFixed(1)}% < 4%)`;
  } else if (bboxFillRatio > 0.985) {
    reason = `[editorial-motion] Cutout '${label}' appears to be a flat rectangular bounding-box cutout (bboxFillRatio=${bboxFillRatio.toFixed(3)} > 0.985)`;
  }
  const res = {
    passed: !reason,
    reason,
    transparentRatio: Number(transparentRatio.toFixed(4)),
    opaqueRatio: Number(opaqueRatio.toFixed(4)),
    bboxFillRatio: Number(bboxFillRatio.toFixed(4))
  };
  _ALPHA_VERIFIED_CACHE.set(img, res);
  if (!res.passed) throw new Error(res.reason);
  return res;
}

function getPrebakedDofCanvas(img, blurPx, maxW = 720) {
  if (!img || (!img.naturalWidth && !img.width)) return null;
  if (typeof document === 'undefined') return img;
  let perBlur = _DOF_BLUR_CACHE.get(img);
  if (!perBlur) {
    perBlur = new Map();
    _DOF_BLUR_CACHE.set(img, perBlur);
  }
  const bKey = Math.round(blurPx * 2) / 2;
  if (perBlur.has(bKey)) return perBlur.get(bKey);
  const iw = img.naturalWidth || img.width;
  const ih = img.naturalHeight || img.height;
  const sc = Math.min(1, maxW / iw);
  const w = Math.max(1, Math.round(iw * sc));
  const h = Math.max(1, Math.round(ih * sc));
  const pad = Math.ceil(bKey * 2.5);
  const cv = document.createElement('canvas');
  cv.width = w + pad * 2;
  cv.height = h + pad * 2;
  const cx = cv.getContext('2d');
  cx.filter = `blur(${bKey}px)`;
  cx.drawImage(img, pad, pad, w, h);
  perBlur.set(bKey, cv);
  return cv;
}

/**
 * Enforced Parallax Layer primitive (Background 0.2-0.4x, Subject 1.0x alpha cutout, FG 1.3-1.8x).
 */
function drawParallaxLayer(ctx, img, cam, speed, opts = {}) {
  const {
    role = 'background',
    label = role,
    x = activeW / 2,
    y = activeH / 2,
    scale = 1.0,
    alpha = 1.0,
    zoom = 1.0,
    rotation = 0,
    shadow = false,
    cover = (role === 'background'),
    assetStatus = 'real'
  } = opts;

  if (assetStatus === 'fallback') {
    throw new Error(`[editorial-motion] Asset '${label}' has status='fallback' which is blocked (zero silent fallback).`);
  }
  if (role === 'background' && (speed < LAYER_LIMITS.bgSpeedMin || speed > LAYER_LIMITS.bgSpeedMax)) {
    throw new Error(`[editorial-motion] Background parallax speed ${speed} outside [${LAYER_LIMITS.bgSpeedMin}, ${LAYER_LIMITS.bgSpeedMax}]`);
  }
  if (role === 'subject' && Math.abs(speed - LAYER_LIMITS.subjectSpeed) > 1e-6) {
    throw new Error(`[editorial-motion] Subject parallax speed ${speed} must equal ${LAYER_LIMITS.subjectSpeed}`);
  }
  if (role === 'foreground_dof' && (speed < LAYER_LIMITS.fgSpeedMin || speed > LAYER_LIMITS.fgSpeedMax)) {
    throw new Error(`[editorial-motion] Foreground DOF parallax speed ${speed} outside [${LAYER_LIMITS.fgSpeedMin}, ${LAYER_LIMITS.fgSpeedMax}]`);
  }
  if (role === 'subject' || role === 'foreground_dof') {
    verifyCutoutAlphaRuntime(img, label);
  }
  if (!img || (!img.naturalWidth && !img.width)) return;

  const raw = unwrapCtx(ctx);
  withCam(raw, cam || { x: 0, y: 0, zoom: 1, roll: 0 }, speed, () => {
    if (cover) {
      drawCover(raw, img, 0, 0, zoom * scale, alpha);
      return;
    }
    const iw = img.naturalWidth || img.width;
    const ih = img.naturalHeight || img.height;
    const dw = iw * scale;
    const dh = ih * scale;
    raw.save();
    raw.globalAlpha = alpha;
    raw.translate(x, y);
    if (rotation) raw.rotate(rotation);
    if (shadow) {
      raw.shadowColor = 'rgba(0,0,0,0.45)';
      raw.shadowBlur = 28;
      raw.shadowOffsetY = 14;
    }
    raw.drawImage(img, -dw / 2, -dh / 2, dw, dh);
    raw.restore();
  });
}

/**
 * Enforced Foreground Shallow DOF Blur Layer (8-18px pre-baked blur, 1.3-1.8x speed, Enter->Act->Exit).
 */
function drawForegroundDofLayer(ctx, img, cam, speed, blurPx, localT = 0.5, dur = 2.5, opts = {}) {
  if (speed < LAYER_LIMITS.fgSpeedMin || speed > LAYER_LIMITS.fgSpeedMax) {
    throw new Error(`[editorial-motion] Foreground DOF speed ${speed} outside [${LAYER_LIMITS.fgSpeedMin}, ${LAYER_LIMITS.fgSpeedMax}]`);
  }
  if (blurPx < LAYER_LIMITS.dofPxMin || blurPx > LAYER_LIMITS.dofPxMax) {
    throw new Error(`[editorial-motion] Foreground DOF blur_px ${blurPx} outside [${LAYER_LIMITS.dofPxMin}, ${LAYER_LIMITS.dofPxMax}]`);
  }
  const {
    label = 'foreground_dof',
    x = activeW * 0.5,
    y = activeH * 0.88,
    scale = 1.0,
    alpha = 0.92,
    fps = 8,
    edge = 'bottom',
    motion = 'rise_pop',
    assetStatus = 'real'
  } = opts;
  if (assetStatus === 'fallback') {
    throw new Error(`[editorial-motion] Foreground DOF asset '${label}' has status='fallback' (blocked).`);
  }
  verifyCutoutAlphaRuntime(img, label);
  const blurred = getPrebakedDofCanvas(img, blurPx, 720);
  if (!blurred) return;

  const enterDur = Math.min(0.52, dur * 0.28);
  const exitDur = Math.min(0.45, dur * 0.24);
  const rawEnter = clamp01(localT / Math.max(0.05, enterDur));
  const enterU = easeOut(rawEnter);
  const enterBack = easeOutBack(rawEnter);
  const exitU = easeIn(clamp01((localT - Math.max(0, dur - exitDur)) / Math.max(0.05, exitDur)));
  const midP = clamp01(localT / Math.max(0.1, dur));
  const stepT = stepped(localT, Math.max(6, Math.min(12, fps)));
  const bobY = Math.sin(stepT * Math.PI * 2.2) * 8;
  const tilt = Math.sin(stepT * Math.PI * 1.6) * 0.035;

  const sideSign = edge === 'left' ? -1 : (edge === 'right' ? 1 : (x < activeW * 0.5 ? -1 : 1));
  let ox = 0;
  let oy = 0;
  let rotExtra = 0;
  let scaleMul = 1.0;
  let enterFade = easeOut(clamp01(rawEnter * 1.4));

  if (motion === 'swing_pendulum') {
    // Swings into lens edge like a hanging lantern/prop on a curved arc
    ox = (1 - enterBack) * (sideSign * 260) + exitU * (sideSign * 310);
    oy = (1 - enterBack) * -190 + Math.sin(midP * Math.PI * 2.5) * 10 - exitU * 140;
    rotExtra = (1 - enterBack) * (sideSign * 0.34) + Math.sin(localT * 3.4) * 0.055 - exitU * (sideSign * 0.28);
    scaleMul = lerp(0.84, 1.0, enterU);
  } else if (motion === 'lens_zoom_in') {
    // Racks/pulls close past the camera lens (giant soft blur -> settled -> zooms past lens out)
    scaleMul = lerp(1.52, 1.0, easeOutQuart(rawEnter)) + exitU * 0.58;
    ox = (1 - enterU) * (sideSign * 140) + exitU * (sideSign * 190);
    oy = (1 - enterU) * 110 + exitU * 120;
    rotExtra = (1 - enterU) * (-sideSign * 0.14) + exitU * (sideSign * 0.16);
    enterFade = easeOut(clamp01(rawEnter * 1.15));
  } else if (motion === 'diagonal_sweep') {
    // Diagonal corner whip-in with overshoot & fast lens-sweep exit
    ox = (1 - enterBack) * (sideSign * 320) - exitU * (sideSign * 380);
    oy = (1 - enterBack) * 260 + exitU * 180;
    rotExtra = (1 - enterBack) * (-sideSign * 0.22) + exitU * (sideSign * 0.20);
    scaleMul = lerp(0.90, 1.0, enterU) + exitU * 0.15;
  } else if (motion === 'peek_tilt') {
    // Peeks/leans in around a corner pivot like peering past a shoulder
    ox = (1 - enterBack) * (sideSign * 290) + exitU * (sideSign * 320);
    oy = (1 - enterU) * 70 + exitU * 90;
    rotExtra = (1 - enterBack) * (sideSign * 0.28) + exitU * (sideSign * 0.24);
  } else if (motion === 'cross_glide') {
    // Glides smoothly laterally across the lower lens plane at high parallax
    ox = (1 - enterU) * (sideSign * 240) + lerp(sideSign * 45, -sideSign * 95, midP) - exitU * (sideSign * 260);
    oy = (1 - enterU) * 140 + exitU * 190;
    rotExtra = lerp(-sideSign * 0.06, sideSign * 0.06, midP);
  } else {
    // Default 'rise_pop': spring overshoot rise from edge + subtle scale pop
    if (edge === 'left') {
      ox = (1 - enterBack) * -260 - exitU * 290;
    } else if (edge === 'right') {
      ox = (1 - enterBack) * 260 + exitU * 290;
    } else {
      oy = (1 - enterBack) * 230 + exitU * 260;
    }
    scaleMul = lerp(0.85, 1.0, enterBack) + exitU * 0.08;
    rotExtra = (1 - enterBack) * (-sideSign * 0.10);
  }

  const raw = unwrapCtx(ctx);
  withCam(raw, cam || { x: 0, y: 0, zoom: 1, roll: 0 }, speed, () => {
    const bw = blurred.width * scale * scaleMul;
    const bh = blurred.height * scale * scaleMul;
    raw.save();
    raw.globalAlpha = alpha * enterFade * (1 - exitU * 0.45);
    raw.translate(x + ox, y + oy + bobY);
    raw.rotate(tilt + rotExtra);
    raw.drawImage(blurred, -bw / 2, -bh / 2, bw, bh);
    raw.restore();
  });
}

/**
 * Enforced Z-Sandwich Typography Primitive:
 *   Layer 1 (Back): Background surface at 0.2-0.4x parallax
 *   Layer 2 (Middle): Giant hero word/year depth-masked behind Subject
 *   Layer 3 (Front): Sharp PNG Subject cutout at 1.0x parallax occluding lower/middle text via real alpha
 */
function drawZSandwichText(ctx, spec = {}) {
  const {
    bgImg,
    subjectImg,
    text = '',
    cam = { x: 0, y: 0, zoom: 1, roll: 0 },
    bgSpeed = 0.3,
    subjectSpeed = 1.0,
    y = activeH * 0.44,
    color = '#F8FAFC',
    size = 240,
    progress = 1.0,
    animateDigits = true,
    bgOpts = {},
    subjectOpts = {}
  } = spec;

  if (bgImg) {
    drawParallaxLayer(ctx, bgImg, cam, bgSpeed, { role: 'background', label: 'z_sandwich_bg', cover: true, ...bgOpts });
  }
  const raw = unwrapCtx(ctx);
  withCam(raw, cam, 0.72, () => {
    drawAnchoredYear(raw, String(text), progress, y, color, animateDigits, size);
  });
  if (subjectImg) {
    drawParallaxLayer(ctx, subjectImg, cam, subjectSpeed, {
      role: 'subject',
      label: subjectOpts.label || 'z_sandwich_subject',
      cover: false,
      shadow: true,
      ...subjectOpts
    });
  }
}

/**
 * Enforced 35mm Film Grain Boil Primitive (8-12fps stepped jitter, blocks fallback textures).
 */
function drawGrainBoil(ctx, grainImg, time, fps = 10, opts = {}) {
  if (fps < LAYER_LIMITS.grainFpsMin || fps > LAYER_LIMITS.grainFpsMax) {
    throw new Error(`[editorial-motion] Grain boil fps ${fps} outside [${LAYER_LIMITS.grainFpsMin}, ${LAYER_LIMITS.grainFpsMax}]`);
  }
  const { isLight = false, opacity = isLight ? 0.08 : 0.07, assetStatus = 'real', label = 'grain' } = opts;
  if (assetStatus === 'fallback') {
    throw new Error(`[editorial-motion] Grain asset '${label}' has status='fallback' (blocked).`);
  }
  if (!grainImg || (!grainImg.naturalWidth && !grainImg.width)) return;
  const raw = unwrapCtx(ctx);
  raw.save();
  raw.globalCompositeOperation = isLight ? 'multiply' : 'screen';
  raw.globalAlpha = Math.max(0.03, Math.min(0.14, opacity));
  const boil = Math.floor(time * fps);
  drawCover(raw, grainImg, (seeded(boil * 3.1) - 0.5) * 90, (seeded(boil * 7.7) - 0.5) * 90, 1.15, raw.globalAlpha);
  raw.restore();
}

/**
 * Enforced Stepped Stop-Motion Cutout Puppetry Primitive (6-12fps around anatomical pivots).
 */
function drawCutoutPuppet(ctx, parts, time, fps = 8, opts = {}) {
  if (fps < LAYER_LIMITS.puppetFpsMin || fps > LAYER_LIMITS.puppetFpsMax) {
    throw new Error(`[editorial-motion] Stop-motion puppet fps ${fps} outside [${LAYER_LIMITS.puppetFpsMin}, ${LAYER_LIMITS.puppetFpsMax}]`);
  }
  const { cam = { x: 0, y: 0, zoom: 1, roll: 0 }, speed = 1.0 } = opts;
  const stepT = stepped(time, fps);
  const raw = unwrapCtx(ctx);
  const partList = Array.isArray(parts) ? parts : [parts];

  withCam(raw, cam, speed, () => {
    partList.forEach((part, idx) => {
      if (!part || !part.img) return;
      if (part.assetStatus === 'fallback') {
        throw new Error(`[editorial-motion] Puppet prop '${part.label || idx}' has status='fallback' (blocked).`);
      }
      verifyCutoutAlphaRuntime(part.img, part.label || `puppet_${idx}`);
      const iw = part.img.naturalWidth || part.img.width;
      const ih = part.img.naturalHeight || part.img.height;
      const sc = part.scale != null ? part.scale : 1.0;
      const dw = iw * sc;
      const dh = ih * sc;
      const phase = part.phase != null ? part.phase : idx * 1.3;
      const rotAmp = ((part.rotAmpDeg != null ? part.rotAmpDeg : 2.8) * Math.PI) / 180;
      const bobAmp = part.bobAmpPx != null ? part.bobAmpPx : 7;
      const rot = Math.sin(stepT * Math.PI * 2.4 + phase) * rotAmp;
      const bob = Math.cos(stepT * Math.PI * 3.0 + phase) * bobAmp;
      const px = part.pivotX != null ? part.pivotX : 0.5;
      const py = part.pivotY != null ? part.pivotY : 0.85;
      raw.save();
      raw.globalAlpha = part.alpha != null ? part.alpha : 1.0;
      raw.translate((part.x || activeW / 2), (part.y || activeH / 2) + bob);
      raw.rotate(rot);
      raw.shadowColor = 'rgba(0,0,0,0.38)';
      raw.shadowBlur = 18;
      raw.shadowOffsetY = 8;
      raw.drawImage(part.img, -dw * px, -dh * py, dw, dh);
      raw.restore();
    });
  });
}

function traceTornRect(ctx, x, y, w, h, seed = 1, jag = 9) {
  const raw = unwrapCtx(ctx);
  raw.beginPath();
  for (let i = 0; i <= 36; i++) {
    const px = x + (i / 36) * w, py = y + (seeded(seed + i * 1.7) - 0.5) * jag;
    if (i === 0) raw.moveTo(px, py); else raw.lineTo(px, py);
  }
  for (let i = 1; i <= 44; i++) raw.lineTo(x + w + (seeded(seed + 100 + i * 2.1) - 0.5) * jag, y + (i / 44) * h);
  for (let i = 1; i <= 36; i++) raw.lineTo(x + w - (i / 36) * w, y + h + (seeded(seed + 200 + i * 1.9) - 0.5) * jag);
  for (let i = 1; i < 44; i++) raw.lineTo(x + (seeded(seed + 300 + i * 2.3) - 0.5) * jag, y + h - (i / 44) * h);
  raw.closePath();
}

function drawAnchoredYear(ctx, yearStr, p, y = 720, color = '#F8FAFC', animate = true, size = 340) {
  const raw = unwrapCtx(ctx);
  raw.save();
  raw.fillStyle = color;
  raw.font = `900 ${size}px ${activeFonts.label}`;
  raw.textAlign = 'left'; raw.textBaseline = 'alphabetic';
  raw.shadowColor = 'rgba(0,0,0,0.52)'; raw.shadowBlur = 35;
  const fullW = raw.measureText(yearStr).width;
  const startX = activeW / 2 - fullW / 2;
  const n = animate ? Math.min(yearStr.length, Math.max(1, Math.floor(p / 0.085) + 1)) : yearStr.length;
  raw.fillText(yearStr.slice(0, n), startX, y);
  raw.restore();
}

function drawTapeReveal(ctx, text, x, y, prog = 1, bg = '#111111', fg = '#FFFFFF', rot = -0.015, size = 34, align = 'center') {
  const u = easeOut(clamp01(prog));
  if (u <= 0) return;
  const raw = unwrapCtx(ctx);
  raw.save();
  raw.translate(x, y); raw.rotate(rot);
  raw.font = `900 ${size}px ${activeFonts.ui}`;
  const tw = raw.measureText(text).width;
  const boxW = tw + 44, boxH = size + 26;
  const leftX = align === 'left' ? 0 : -boxW / 2;
  raw.beginPath(); raw.rect(leftX - 8, -boxH / 2 - 8, (boxW + 16) * u, boxH + 16); raw.clip();
  raw.fillStyle = bg;
  raw.shadowColor = 'rgba(0,0,0,0.34)'; raw.shadowBlur = 14; raw.shadowOffsetY = 5;
  // Tactile torn-edge tape strip (never raw flat fillRect)
  traceTornRect(raw, leftX, -boxH / 2, boxW, boxH, Math.max(1, text.length * 7), 4);
  raw.fill();
  raw.shadowBlur = 0; raw.shadowOffsetY = 0;
  raw.fillStyle = fg; raw.textAlign = 'left'; raw.textBaseline = 'middle';
  raw.fillText(text, leftX + 22, 2);
  raw.restore();
}

function drawSerifPunch(ctx, lines, x, y, prog = 1, opts = {}) {
  const u = easeOut(clamp01(prog));
  if (u <= 0) return;
  const { align = 'center', size = 76, lineHeight = 84, shadow = false } = opts;
  ctx.save();
  ctx.textAlign = align; ctx.textBaseline = 'alphabetic';
  ctx.font = `italic 700 ${size}px ${activeFonts.serif}`;
  lines.forEach(([txt, col], idx) => {
    const lu = easeOut(clamp01((prog - idx * 0.22) * 1.6));
    if (lu <= 0) return;
    ctx.globalAlpha = lu; ctx.fillStyle = col;
    if (shadow) { ctx.shadowColor = 'rgba(0,0,0,0.72)'; ctx.shadowBlur = 16; ctx.shadowOffsetY = 4; }
    ctx.fillText(txt, x, y + idx * lineHeight + (1 - lu) * 18);
  });
  ctx.restore();
}

function drawSource(ctx, srcText, darkBg = false) {
  ctx.save();
  ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = darkBg ? 'rgba(226,232,240,0.74)' : 'rgba(30,41,59,0.74)';
  ctx.font = `italic 24px ${activeFonts.serif}`;
  ctx.fillText(srcText, 54, 96);
  ctx.restore();
}

function drawBlueDottedCurve(ctx, p0, p1, p2, prog, color = '#2563EB', totalDots = 24) {
  if (prog <= 0) return;
  ctx.save(); ctx.fillStyle = color;
  const count = Math.floor(clamp01(prog) * totalDots);
  for (let i = 0; i <= count; i++) {
    const u = i / totalDots;
    const bx = (1 - u) * (1 - u) * p0[0] + 2 * (1 - u) * u * p1[0] + u * u * p2[0];
    const by = (1 - u) * (1 - u) * p0[1] + 2 * (1 - u) * u * p1[1] + u * u * p2[1];
    ctx.beginPath(); ctx.arc(bx, by, 10, 0, Math.PI * 2); ctx.fill();
  }
  ctx.restore();
}

// ============================================================================
// PDF 2D TRANSITION COMPOSITOR (T01–T37 — Authentic & 60fps!)
// ============================================================================
function compositeTransition(mainCtx, bufA, bufB, kind, rawU, time) {
  const u = easeInOut(clamp01(rawU));
  const cw = activeW, ch = activeH;

  // T01 Hard Cut / T03 Smash Cut (instant 0-frame cut; smash adds 2-frame contrast flash)
  if (kind === 'T01_hardCut') {
    mainCtx.drawImage(bufB, 0, 0);
    return;
  }
  if (kind === 'T03_smashCut') {
    mainCtx.drawImage(bufB, 0, 0);
    if (rawU < 0.14) {
      mainCtx.fillStyle = `rgba(255,255,255,${((1 - rawU / 0.14) * 0.55).toFixed(2)})`;
      mainCtx.fillRect(0, 0, cw, ch);
    }
    return;
  }

  // T05 Match Cut (brief aligned overlap on matching geometric silhouette)
  if (kind === 'T05_matchCut') {
    mainCtx.drawImage(bufA, 0, 0);
    mainCtx.save(); mainCtx.globalAlpha = easeOutQuart(clamp01(rawU * 1.4));
    mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    return;
  }

  // T11 Cross Dissolve
  if (kind === 'T11_crossDissolve') {
    mainCtx.drawImage(bufA, 0, 0);
    mainCtx.save(); mainCtx.globalAlpha = u; mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    return;
  }

  // T12 Dip to Black (A -> 0% over black -> B 0% -> 100%)
  if (kind === 'T12_dipToBlack') {
    mainCtx.fillStyle = '#05070A'; mainCtx.fillRect(0, 0, cw, ch);
    if (rawU < 0.5) {
      mainCtx.save(); mainCtx.globalAlpha = 1 - easeIn(rawU * 2);
      mainCtx.drawImage(bufA, 0, 0); mainCtx.restore();
    } else {
      mainCtx.save(); mainCtx.globalAlpha = easeOut((rawU - 0.5) * 2);
      mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    }
    return;
  }

  // T13 Dip to White (Flash Frame — crisp overexposed burst)
  if (kind === 'T13_dipToWhite') {
    mainCtx.drawImage(rawU < 0.48 ? bufA : bufB, 0, 0);
    const flash = rawU < 0.48 ? easeIn(rawU / 0.48) : 1 - easeOut((rawU - 0.48) / 0.52);
    mainCtx.save();
    mainCtx.globalCompositeOperation = 'screen';
    mainCtx.fillStyle = `rgba(255, 252, 240, ${(flash * 0.98).toFixed(2)})`;
    mainCtx.fillRect(0, 0, cw, ch);
    mainCtx.restore();
    return;
  }

  // T14 Additive / Film Dissolve (warm glowing light blend)
  if (kind === 'T14_additiveDissolve') {
    mainCtx.drawImage(bufA, 0, 0);
    mainCtx.save();
    mainCtx.globalCompositeOperation = 'lighter';
    const boost = Math.sin(rawU * Math.PI) * 0.55;
    mainCtx.globalAlpha = clamp01(u * 0.85 + boost);
    mainCtx.drawImage(bufB, 0, 0);
    mainCtx.restore();
    mainCtx.save(); mainCtx.globalAlpha = u; mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    return;
  }

  // T15 Slide / Push
  if (kind === 'T15_slidePush') {
    mainCtx.drawImage(bufA, -u * cw, 0);
    mainCtx.drawImage(bufB, (1 - u) * cw, 0);
    return;
  }

  // T16 Whip Pan Transition (high-velocity horizontal swish + simulated directional motion streaks)
  if (kind === 'T16_whipPan') {
    const fast = rawU < 0.5 ? 0.5 * Math.pow(rawU * 2, 3) : 1 - 0.5 * Math.pow((1 - rawU) * 2, 3);
    const vel = Math.sin(rawU * Math.PI);
    const samples = 5;
    for (let s = 0; s < samples; s++) {
      const off = (s - (samples - 1) / 2) * vel * 38;
      mainCtx.save();
      mainCtx.globalAlpha = (1 / samples) * 1.45;
      mainCtx.drawImage(bufA, -fast * cw + off, 0);
      mainCtx.drawImage(bufB, (1 - fast) * cw + off, 0);
      mainCtx.restore();
    }
    return;
  }

  // T20 Paper Tear (jagged ripping paper edge with drop shadow & torn white fibrous lip!)
  if (kind === 'T20_paperTear') {
    mainCtx.drawImage(bufB, 0, 0);
    const tearX = cw * (1 - u);
    const buildTearPath = (offsetX) => {
      mainCtx.beginPath();
      mainCtx.moveTo(0, 0);
      mainCtx.lineTo(tearX + offsetX, 0);
      for (let i = 1; i <= 48; i++) {
        const py = (i / 48) * ch;
        const jag = (seeded(71 + i * 3.7) - 0.5) * 44 + Math.sin(i * 0.7) * 12;
        mainCtx.lineTo(tearX + offsetX + jag, py);
      }
      mainCtx.lineTo(0, ch);
      mainCtx.closePath();
    };
    // Cast shadow onto incoming Scene B
    mainCtx.save();
    buildTearPath(26);
    mainCtx.fillStyle = 'rgba(0,0,0,0.42)'; mainCtx.fill();
    // Torn white paper fiber rim
    buildTearPath(14);
    mainCtx.fillStyle = '#F3EDE0'; mainCtx.fill();
    // Clip outgoing Scene A inside torn sheet
    buildTearPath(0);
    mainCtx.clip();
    mainCtx.drawImage(bufA, -u * 90, 0);
    mainCtx.restore();
    return;
  }

  // T23 Film Burn (warm analog orange-amber light burn peaking right at cut point)
  if (kind === 'T23_filmBurn') {
    mainCtx.drawImage(rawU < 0.5 ? bufA : bufB, 0, 0);
    const peak = Math.sin(rawU * Math.PI);
    mainCtx.save();
    mainCtx.globalCompositeOperation = 'screen';
    const g1 = mainCtx.createRadialGradient(cw * (0.2 + rawU * 0.6), ch * 0.35, 30, cw * 0.5, ch * 0.45, cw * 1.15);
    g1.addColorStop(0, `rgba(255, 245, 200, ${(peak * 0.95).toFixed(2)})`);
    g1.addColorStop(0.35, `rgba(251, 146, 60, ${(peak * 0.85).toFixed(2)})`);
    g1.addColorStop(0.75, `rgba(185, 28, 28, ${(peak * 0.45).toFixed(2)})`);
    g1.addColorStop(1, 'rgba(0,0,0,0)');
    mainCtx.fillStyle = g1; mainCtx.fillRect(0, 0, cw, ch);
    mainCtx.restore();
    return;
  }

  // T25 Linear Wipe (crisp 45° diagonal blueprint/radar sweep with glowing cyan scan bar)
  if (kind === 'T25_linearWipe') {
    mainCtx.drawImage(bufA, 0, 0);
    const span = cw + ch * 0.42;
    const pos = u * span;
    mainCtx.save();
    mainCtx.beginPath();
    mainCtx.moveTo(0, 0);
    mainCtx.lineTo(pos, 0);
    mainCtx.lineTo(pos - ch * 0.42, ch);
    mainCtx.lineTo(0, ch);
    mainCtx.closePath();
    mainCtx.clip();
    mainCtx.drawImage(bufB, 0, 0);
    mainCtx.restore();
    // Technical scanner hairline
    mainCtx.save();
    mainCtx.strokeStyle = 'rgba(56, 189, 248, 0.92)';
    mainCtx.lineWidth = 7;
    mainCtx.beginPath(); mainCtx.moveTo(pos, 0); mainCtx.lineTo(pos - ch * 0.42, ch); mainCtx.stroke();
    mainCtx.restore();
    return;
  }

  // T26 Iris Wipe (classic silent-film circle closing/opening on focal center)
  if (kind === 'T26_irisWipe') {
    mainCtx.fillStyle = '#08090C'; mainCtx.fillRect(0, 0, cw, ch);
    const maxR = Math.hypot(cw, ch) * 0.62;
    if (rawU < 0.5) {
      const r = maxR * (1 - easeIn(rawU * 2));
      mainCtx.save(); mainCtx.beginPath(); mainCtx.arc(cw / 2, ch * 0.46, Math.max(0, r), 0, Math.PI * 2); mainCtx.clip();
      mainCtx.drawImage(bufA, 0, 0); mainCtx.restore();
    } else {
      const r = maxR * easeOut((rawU - 0.5) * 2);
      mainCtx.save(); mainCtx.beginPath(); mainCtx.arc(cw / 2, ch * 0.46, Math.max(0, r), 0, Math.PI * 2); mainCtx.clip();
      mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    }
    return;
  }

  // T27 Radial Wipe / Clock Wipe (sweeping clockwise like a clock hand!)
  if (kind === 'T27_radialWipe') {
    mainCtx.drawImage(bufA, 0, 0);
    const sweep = clamp01(rawU) * Math.PI * 2;
    const rad = Math.hypot(cw, ch);
    mainCtx.save();
    mainCtx.beginPath();
    mainCtx.moveTo(cw / 2, ch / 2);
    mainCtx.arc(cw / 2, ch / 2, rad, -Math.PI / 2, -Math.PI / 2 + sweep, false);
    mainCtx.closePath();
    mainCtx.clip();
    mainCtx.drawImage(bufB, 0, 0);
    mainCtx.restore();
    // Subtle clock-hand dividing shadow
    const ang = -Math.PI / 2 + sweep;
    mainCtx.save();
    mainCtx.strokeStyle = 'rgba(250, 204, 21, 0.85)'; mainCtx.lineWidth = 6;
    mainCtx.beginPath(); mainCtx.moveTo(cw / 2, ch / 2); mainCtx.lineTo(cw / 2 + Math.cos(ang) * rad, ch / 2 + Math.sin(ang) * rad); mainCtx.stroke();
    mainCtx.restore();
    return;
  }

  // T29 Slice / Blinds (8 staggered vertical strips sliding in alternately)
  if (kind === 'T29_sliceBlinds') {
    mainCtx.drawImage(bufA, 0, 0);
    const cols = 8, stripW = cw / cols;
    for (let i = 0; i < cols; i++) {
      const local = easeInOut(clamp01((rawU - i * 0.045) / 0.64));
      if (local <= 0) continue;
      const dir = i % 2 === 0 ? 1 : -1;
      const sy = (1 - local) * ch * dir;
      mainCtx.save();
      mainCtx.beginPath(); mainCtx.rect(i * stripW, 0, stripW + 1, ch); mainCtx.clip();
      mainCtx.drawImage(bufB, 0, sy);
      mainCtx.restore();
    }
    return;
  }

  // T30 Blur / Defocus Transition (smooth downscale-upscale optical defocus, 60fps zero ctx.filter!)
  if (kind === 'T30_defocusBlur') {
    const peak = Math.sin(rawU * Math.PI);
    const src = rawU < 0.5 ? bufA : bufB;
    const down = Math.max(0.06, 1 - peak * 0.90);
    const tw = Math.max(24, Math.round(cw * down)), th = Math.max(24, Math.round(ch * down));
    if (!compositeTransition._tmp) {
      compositeTransition._tmp = document.createElement('canvas');
    }
    const tmp = compositeTransition._tmp;
    tmp.width = tw; tmp.height = th;
    const tctx = tmp.getContext('2d');
    tctx.imageSmoothingEnabled = true; tctx.imageSmoothingQuality = 'high';
    tctx.drawImage(src, 0, 0, tw, th);
    mainCtx.save();
    mainCtx.imageSmoothingEnabled = true; mainCtx.imageSmoothingQuality = 'high';
    mainCtx.drawImage(tmp, 0, 0, cw, ch);
    // Gentle cross-fade near peak for dreamy lens pull
    if (rawU > 0.35 && rawU < 0.65) {
      mainCtx.globalAlpha = (rawU - 0.35) / 0.30;
      tctx.drawImage(bufB, 0, 0, tw, th);
      mainCtx.drawImage(tmp, 0, 0, cw, ch);
    }
    mainCtx.restore();
    return;
  }

  // T31 Light Leak / Anamorphic Lens Flare (golden horizontal streak sweeping across frame)
  if (kind === 'T31_lightLeak') {
    mainCtx.drawImage(bufA, 0, 0);
    mainCtx.save(); mainCtx.globalAlpha = u; mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    const peak = Math.sin(rawU * Math.PI);
    const fx = lerp(-200, cw + 200, rawU);
    mainCtx.save();
    mainCtx.globalCompositeOperation = 'screen';
    const streak = mainCtx.createLinearGradient(0, ch * 0.36, 0, ch * 0.64);
    streak.addColorStop(0, 'rgba(251,191,36,0)');
    streak.addColorStop(0.5, `rgba(254,240,138,${(peak * 0.72).toFixed(2)})`);
    streak.addColorStop(1, 'rgba(251,191,36,0)');
    mainCtx.fillStyle = streak; mainCtx.fillRect(0, ch * 0.34, cw, ch * 0.32);
    const orb = mainCtx.createRadialGradient(fx, ch * 0.5, 10, fx, ch * 0.5, 520);
    orb.addColorStop(0, `rgba(255,255,240,${(peak * 0.95).toFixed(2)})`);
    orb.addColorStop(0.4, `rgba(250,204,21,${(peak * 0.55).toFixed(2)})`);
    orb.addColorStop(1, 'rgba(250,204,21,0)');
    mainCtx.fillStyle = orb; mainCtx.fillRect(0, 0, cw, ch);
    mainCtx.restore();
    return;
  }

  // T34 RGB Split / Chromatic Aberration burst (fast energetic modern punch)
  if (kind === 'T34_rgbSplit') {
    const src = rawU < 0.5 ? bufA : bufB;
    const shift = Math.sin(rawU * Math.PI) * 42;
    mainCtx.drawImage(src, 0, 0);
    mainCtx.save();
    mainCtx.globalCompositeOperation = 'screen';
    mainCtx.globalAlpha = 0.55;
    mainCtx.drawImage(src, -shift, 0);
    mainCtx.drawImage(src, shift, 0);
    // Color channel tint bars for punchy aberration look
    mainCtx.fillStyle = `rgba(239,68,68,${(Math.sin(rawU * Math.PI) * 0.24).toFixed(2)})`;
    mainCtx.fillRect(0, 0, cw, ch);
    mainCtx.fillStyle = `rgba(56,189,248,${(Math.sin(rawU * Math.PI) * 0.22).toFixed(2)})`;
    mainCtx.fillRect(shift, 0, cw, ch);
    mainCtx.restore();
    return;
  }

  // T36 TV Static / VHS Tracking Error (horizontal tape jitter + scanlines + snow bands)
  if (kind === 'T36_vhsStatic') {
    const src = rawU < 0.5 ? bufA : bufB;
    const intensity = Math.sin(rawU * Math.PI);
    const slices = 22, sh = ch / slices;
    for (let i = 0; i < slices; i++) {
      const jit = (seeded(Math.floor(time * 30) * 19 + i * 7.3) - 0.5) * 180 * intensity;
      mainCtx.drawImage(src, 0, i * sh, cw, sh, jit, i * sh, cw, sh);
    }
    // White VHS tracking static bands + CRT scanlines
    mainCtx.save();
    const bandY = (time * 1800) % ch;
    mainCtx.fillStyle = `rgba(255,255,255,${(intensity * 0.65).toFixed(2)})`;
    mainCtx.fillRect(0, bandY, cw, 65 * intensity);
    mainCtx.fillStyle = `rgba(0,0,0,${(intensity * 0.35).toFixed(2)})`;
    for (let y = 0; y < ch; y += 8) mainCtx.fillRect(0, y, cw, 3);
    mainCtx.restore();
    return;
  }

  // T37 Object Scale-Through (dive straight through a center frame/screen into Scene B!)
  if (kind === 'T37_objectScaleThrough') {
    const sA = 1 + easeIn(rawU) * 2.8;
    const sB = lerp(0.45, 1.0, easeOutQuart(rawU));
    mainCtx.save();
    mainCtx.globalAlpha = 1 - easeIn(rawU);
    mainCtx.translate(cw / 2, ch / 2); mainCtx.scale(sA, sA);
    mainCtx.drawImage(bufA, -cw / 2, -ch / 2);
    mainCtx.restore();
    mainCtx.save();
    mainCtx.globalAlpha = easeOut(clamp01((rawU - 0.12) / 0.88));
    mainCtx.translate(cw / 2, ch / 2); mainCtx.scale(sB, sB);
    mainCtx.drawImage(bufB, -cw / 2, -ch / 2);
    mainCtx.restore();
    return;
  }

  // Fallback clean cross dissolve
  mainCtx.drawImage(bufA, 0, 0);
  mainCtx.save(); mainCtx.globalAlpha = u; mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
}

// ============================================================================
// v13 ENFORCED 4 NON-PPT OVERLAP TRANSITIONS (Visual Grammar §1C)
//   1. z_axis_photo_dive
//   2. fg_lens_occlusion_wipe
//   3. continuous_world_pan
//   4. color_wall_split_wipe
// ============================================================================
function compositeNonPptTransition(mainCtx, bufA, bufB, kind, rawU, time, opts = {}) {
  if (!ALLOWED_NON_PPT_TRANSITIONS.includes(kind)) {
    throw new Error(
      `[editorial-motion] Transition '${kind}' is not allowed in v13 Non-PPT mode. ` +
      `Allowed transitions: ${ALLOWED_NON_PPT_TRANSITIONS.join(', ')}`
    );
  }
  const raw = unwrapCtx(mainCtx);
  const u = easeInOut(clamp01(rawU));
  const cw = activeW;
  const ch = activeH;

  // 1. Z-Axis Photo / Detail Dive (1.0x -> 2.8x aggressive dive into Shot A emerging into Shot B)
  if (kind === 'z_axis_photo_dive') {
    const fx = opts.focalX != null ? opts.focalX : cw * 0.5;
    const fy = opts.focalY != null ? opts.focalY : ch * 0.48;
    const scaleA = 1.0 + easeIn(rawU) * 1.8; // 1.0 -> 2.8x
    const scaleB = lerp(0.45, 1.0, easeOutQuart(rawU));
    raw.save();
    raw.globalAlpha = 1 - easeIn(rawU);
    raw.translate(fx, fy);
    raw.scale(scaleA, scaleA);
    raw.drawImage(bufA, -fx, -fy);
    raw.restore();

    raw.save();
    raw.globalAlpha = easeOut(clamp01((rawU - 0.10) / 0.90));
    raw.translate(cw / 2, ch / 2);
    raw.scale(scaleB, scaleB);
    raw.drawImage(bufB, -cw / 2, -ch / 2);
    raw.restore();
    return;
  }

  // 2. Foreground Lens-Occlusion Wipe (blurred FG prop accelerates across lens to conceal cut)
  if (kind === 'fg_lens_occlusion_wipe') {
    raw.drawImage(rawU < 0.5 ? bufA : bufB, 0, 0);
    const fgImg = opts.fgImg || null;
    const blurPx = Math.max(LAYER_LIMITS.dofPxMin, Math.min(LAYER_LIMITS.dofPxMax, opts.blurPx || 14));
    const sweepX = lerp(-cw * 0.65, cw * 1.65, u);
    const peak = Math.sin(clamp01(rawU) * Math.PI);
    if (fgImg && (fgImg.naturalWidth || fgImg.width)) {
      const blurred = getPrebakedDofCanvas(fgImg, blurPx, 900) || fgImg;
      const sc = Math.max((cw * 1.45) / (blurred.width || cw), (ch * 1.15) / (blurred.height || ch));
      const dw = (blurred.width || cw) * sc;
      const dh = (blurred.height || ch) * sc;
      raw.save();
      raw.globalAlpha = Math.min(1, 0.35 + peak * 0.65);
      raw.drawImage(blurred, sweepX - dw / 2, (ch - dh) / 2, dw, dh);
      raw.restore();
    } else {
      // Soft dark lens-occlusion shadow pass when no explicit prop image passed
      const grad = raw.createLinearGradient(sweepX - cw * 0.6, 0, sweepX + cw * 0.6, 0);
      grad.addColorStop(0, 'rgba(10,12,16,0)');
      grad.addColorStop(0.5, `rgba(10,12,16,${(0.95 * peak).toFixed(2)})`);
      grad.addColorStop(1, 'rgba(10,12,16,0)');
      raw.save();
      raw.fillStyle = grad;
      raw.fillRect(0, 0, cw, ch);
      raw.restore();
    }
    return;
  }

  // 3. Continuous World Pan / Dolly (Shot A and Shot B side-by-side in one virtual world + 1.8x FG sweep)
  if (kind === 'continuous_world_pan') {
    const dir = opts.direction === 'right' ? -1 : 1;
    raw.drawImage(bufA, -dir * u * cw, 0);
    raw.drawImage(bufB, dir * (1 - u) * cw, 0);
    const fgImg = opts.fgImg || null;
    if (fgImg && (fgImg.naturalWidth || fgImg.width)) {
      const blurred = getPrebakedDofCanvas(fgImg, 12, 720) || fgImg;
      const fgX = cw * 0.5 - dir * (u - 0.5) * cw * 1.8;
      raw.save();
      raw.globalAlpha = 0.85 * Math.sin(clamp01(rawU) * Math.PI);
      raw.drawImage(blurred, fgX - blurred.width / 2, ch - blurred.height * 0.85);
      raw.restore();
    }
    return;
  }

  // 4. Color-Wall / Split-Curtain Wipe (textured halftone accent wall sweeping across live outgoing shot)
  if (kind === 'color_wall_split_wipe') {
    const accent = opts.accentColor || '#0B3BE6';
    const htPattern = opts.htPattern || null;
    const splitX = u * cw;
    raw.drawImage(bufA, -u * 60, 0);
    raw.save();
    raw.beginPath();
    raw.rect(0, 0, splitX, ch);
    raw.clip();
    raw.drawImage(bufB, (1 - u) * 60, 0);
    raw.restore();

    // Sweeping halftone accent curtain band at the split edge
    const bandW = Math.max(48, Math.round(cw * 0.22 * Math.sin(clamp01(rawU) * Math.PI)));
    if (bandW > 2) {
      raw.save();
      traceTornRect(raw, splitX - bandW / 2, -20, bandW, ch + 40, Math.floor(time * 12) + 19, 10);
      raw.fillStyle = accent;
      raw.fill();
      if (htPattern) {
        raw.fillStyle = htPattern;
        raw.fill();
      }
      raw.restore();
    }
  }
}

// ============================================================================
// v13 SCENE MANIFEST CONTRACT VALIDATOR & LAYERED BEAT RENDERER
// ============================================================================
function validateSceneManifest(manifest, opts = {}) {
  const errors = [];
  if (!manifest || typeof manifest !== 'object') {
    return { valid: false, errors: ['scene_manifest.json is missing or not a JSON object'] };
  }

  const fmt = String(manifest.format || '').toLowerCase();
  if (fmt !== 'short' && fmt !== 'long') {
    errors.push(`manifest.format must be 'short' or 'long' (got '${manifest.format}')`);
  }
  const minDur = fmt === 'long' ? LAYER_LIMITS.longBeatMin : LAYER_LIMITS.shortBeatMin;
  const maxDur = fmt === 'long' ? LAYER_LIMITS.longBeatMax : LAYER_LIMITS.shortBeatMax;

  const assetsById = new Map();
  const hasExplicitRegistry = Boolean(opts.registry && typeof opts.registry === 'object');
  const regAssets = (hasExplicitRegistry && Array.isArray(opts.registry.assets))
    ? opts.registry.assets
    : (Array.isArray(manifest.assets) ? manifest.assets : []);
  if (hasExplicitRegistry && (!Array.isArray(opts.registry.assets) || opts.registry.assets.length === 0)) {
    errors.push('registry.assets must be a non-empty array');
  }
  regAssets.forEach((a) => {
    if (a && a.id) assetsById.set(String(a.id), a);
  });

  const beats = manifest.beats;
  if (!Array.isArray(beats) || beats.length === 0) {
    errors.push('manifest.beats must be a non-empty array');
    return { valid: false, errors };
  }

  let prevTrans = null;
  let prevEnd = null;
  beats.forEach((beat, idx) => {
    const bid = beat && beat.id != null ? beat.id : idx;
    if (!beat || typeof beat !== 'object') {
      errors.push(`Beat #${idx}: must be an object`);
      return;
    }
    const start = finiteNum(beat.start);
    const end = finiteNum(beat.end);
    if (start === null || end === null || end <= start) {
      errors.push(`Beat ${bid}: invalid start/end timestamps (start=${beat.start}, end=${beat.end})`);
    } else {
      const dur = end - start;
      if (dur < minDur - 1e-6 || dur > maxDur + 1e-6) {
        errors.push(`Beat ${bid}: duration ${dur.toFixed(2)}s outside ${fmt} range [${minDur}, ${maxDur}]s`);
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

    const layers = Array.isArray(beat.layers) ? beat.layers : [];
    const byType = new Map();
    layers.forEach((layer) => {
      if (layer && layer.type) byType.set(String(layer.type), layer);
    });

    REQUIRED_CORE_LAYERS.forEach((reqType) => {
      if (!byType.has(reqType)) {
        errors.push(`Beat ${bid}: missing required core layer '${reqType}'`);
      }
    });

    // Reject fallback-status assets referenced by any layer
    layers.forEach((layer) => {
      if (!layer || typeof layer !== 'object') return;
      if (String(layer.status || '').toLowerCase() === 'fallback') {
        errors.push(`Beat ${bid} layer '${layer.type}': status='fallback' is blocked`);
      }
      const assetId = layer.asset_id || layer.asset;
      if (assetId && assetsById.has(String(assetId))) {
        const regEntry = assetsById.get(String(assetId));
        if (String(regEntry.status || '').toLowerCase() === 'fallback') {
          errors.push(`Beat ${bid} layer '${layer.type}': asset '${assetId}' has status='fallback' in registry (blocked)`);
        }
      }
    });

    const requireLayerAsset = (layerObj, layerName) => {
      if (!layerObj) return;
      const aid = String(layerObj.asset_id || layerObj.asset || '').trim();
      if (!aid) {
        errors.push(`Beat ${bid}: ${layerName} layer must specify an asset_id`);
      } else if (opts.registry && assetsById.size > 0 && !assetsById.has(aid)) {
        errors.push(`Beat ${bid}: ${layerName} asset '${aid}' not found in registry`);
      }
    };

    const bg = byType.get('background');
    if (bg) {
      requireLayerAsset(bg, 'background');
      const sp = finiteNum(bg.speed);
      if (sp === null || sp < LAYER_LIMITS.bgSpeedMin || sp > LAYER_LIMITS.bgSpeedMax) {
        errors.push(`Beat ${bid}: background.speed=${bg.speed} outside [${LAYER_LIMITS.bgSpeedMin}, ${LAYER_LIMITS.bgSpeedMax}]`);
      }
    }
    const subj = byType.get('subject');
    if (subj) {
      requireLayerAsset(subj, 'subject');
      const sp = finiteNum(subj.speed);
      if (sp === null || Math.abs(sp - LAYER_LIMITS.subjectSpeed) > 1e-6) {
        errors.push(`Beat ${bid}: subject.speed=${subj.speed} must equal ${LAYER_LIMITS.subjectSpeed}`);
      }
    }
    const fg = byType.get('foreground_dof');
    if (fg) {
      requireLayerAsset(fg, 'foreground_dof');
      const sp = finiteNum(fg.speed);
      const blurPx = finiteNum(fg.blur_px);
      if (sp === null || sp < LAYER_LIMITS.fgSpeedMin || sp > LAYER_LIMITS.fgSpeedMax) {
        errors.push(`Beat ${bid}: foreground_dof.speed=${fg.speed} outside [${LAYER_LIMITS.fgSpeedMin}, ${LAYER_LIMITS.fgSpeedMax}]`);
      }
      if (blurPx === null || blurPx < LAYER_LIMITS.dofPxMin || blurPx > LAYER_LIMITS.dofPxMax) {
        errors.push(`Beat ${bid}: foreground_dof.blur_px=${fg.blur_px} outside [${LAYER_LIMITS.dofPxMin}, ${LAYER_LIMITS.dofPxMax}]`);
      }
    }
    const ztxt = byType.get('z_sandwich_text');
    if (ztxt) {
      if (!String(ztxt.text || '').trim()) {
        errors.push(`Beat ${bid}: z_sandwich_text requires non-empty 'text'`);
      }
    }
    const tex = byType.get('texture');
    if (tex) {
      requireLayerAsset(tex, 'texture');
    }
    const grain = byType.get('grain');
    if (grain) {
      requireLayerAsset(grain, 'grain');
      const gfps = finiteNum(grain.fps);
      if (gfps === null || gfps < LAYER_LIMITS.grainFpsMin || gfps > LAYER_LIMITS.grainFpsMax) {
        errors.push(`Beat ${bid}: grain.fps=${grain.fps} outside [${LAYER_LIMITS.grainFpsMin}, ${LAYER_LIMITS.grainFpsMax}]`);
      }
    }
    if (beat.prop && typeof beat.prop === 'object') {
      if (String(beat.prop.status || '').toLowerCase() === 'fallback') {
        errors.push(`Beat ${bid}: prop status='fallback' is blocked`);
      }
      requireLayerAsset(beat.prop, 'prop');
      const paid = String(beat.prop.asset_id || beat.prop.asset || '').trim();
      if (paid && assetsById.has(paid)) {
        const regEntry = assetsById.get(paid);
        if (String(regEntry.status || '').toLowerCase() === 'fallback') {
          errors.push(`Beat ${bid}: prop asset '${paid}' has status='fallback' in registry (blocked)`);
        }
      }
      const pfps = finiteNum(beat.prop.fps);
      if (pfps === null || pfps < LAYER_LIMITS.puppetFpsMin || pfps > LAYER_LIMITS.puppetFpsMax) {
        errors.push(`Beat ${bid}: prop.fps=${beat.prop.fps} outside [${LAYER_LIMITS.puppetFpsMin}, ${LAYER_LIMITS.puppetFpsMax}]`);
      }
    }

    if (idx > 0) {
      const tr = beat.transition;
      if (!ALLOWED_NON_PPT_TRANSITIONS.includes(tr)) {
        errors.push(`Beat ${bid}: transition '${tr}' not in allowed Non-PPT transitions (${ALLOWED_NON_PPT_TRANSITIONS.join(', ')})`);
      } else if (prevTrans !== null && tr === prevTrans) {
        errors.push(`Beat ${bid}: transition '${tr}' repeats consecutively from previous beat`);
      }
      prevTrans = tr;
    }
  });

  return { valid: errors.length === 0, errors };
}

function assertValidSceneManifest(manifest, opts = {}) {
  const res = validateSceneManifest(manifest, opts);
  if (!res.valid) {
    throw new Error(`[editorial-motion] Invalid scene_manifest.json:\n - ${res.errors.join('\n - ')}`);
  }
  return res;
}

function renderLayeredBeat(ctx, beat, localT, time, cam, IMG, opts = {}) {
  if (!beat || !Array.isArray(beat.layers)) {
    throw new Error('[editorial-motion] renderLayeredBeat requires a beat object with layers[]');
  }
  const layers = beat.layers;
  const byType = new Map(layers.filter(l => l && l.type).map(l => [String(l.type), l]));
  const missingCore = REQUIRED_CORE_LAYERS.filter(req => !byType.has(req));
  if (missingCore.length > 0) {
    throw new Error(`[editorial-motion] Beat ${beat.id != null ? beat.id : '?'}: missing required core layer(s): ${missingCore.join(', ')}`);
  }
  for (const l of layers) {
    if (l && String(l.status || '').toLowerCase() === 'fallback') {
      throw new Error(`[editorial-motion] Beat ${beat.id != null ? beat.id : '?'} layer '${l.type}': status='fallback' is blocked.`);
    }
  }
  if (beat.prop && typeof beat.prop === 'object' && String(beat.prop.status || '').toLowerCase() === 'fallback') {
    throw new Error(`[editorial-motion] Beat ${beat.id != null ? beat.id : '?'} prop: status='fallback' is blocked.`);
  }
  const dur = Math.max(0.1, (Number(beat.end) - Number(beat.start)) || 2.5);
  const p = clamp01(localT / dur);
  const resolveImg = (layer) => {
    if (!layer) return null;
    const key = layer.asset_id || layer.asset;
    return key ? IMG[key] : null;
  };

  const bg = byType.get('background');
  const ztxt = byType.get('z_sandwich_text');
  const subj = byType.get('subject');
  const fg = byType.get('foreground_dof');
  const tex = byType.get('texture');
  if (!String(ztxt.text || '').trim()) {
    throw new Error(`[editorial-motion] Beat ${beat.id != null ? beat.id : '?'}: z_sandwich_text requires non-empty text`);
  }

  // Hero Subject Physical Entrance (Visual Grammar §1B — never frozen in place at t=0)
  const entType = String((subj && subj.entrance) || 'rise_bottom');
  const entDur = Math.min(0.48, dur * 0.28);
  const entU = easeOutBack(clamp01(localT / Math.max(0.08, entDur)));
  const entFade = easeOut(clamp01(localT / Math.max(0.06, entDur * 0.65)));
  let subjDx = 0;
  let subjDy = 0;
  let subjScaleMul = 1.0;
  let subjRot = Number((subj && subj.rotation) || 0);
  if (entType === 'rise_bottom') {
    subjDy = (1 - entU) * 260;
  } else if (entType === 'drop_top') {
    subjDy = (1 - entU) * -240;
    subjRot += (1 - entU) * -0.10;
  } else if (entType === 'slide_left') {
    subjDx = (1 - entU) * -280;
    subjRot += (1 - entU) * -0.06;
  } else if (entType === 'slide_right') {
    subjDx = (1 - entU) * 280;
    subjRot += (1 - entU) * 0.06;
  } else if (entType === 'settle_scale') {
    subjScaleMul = lerp(1.22, 1.0, entU);
    subjDy = (1 - entU) * -65;
  } else if (entType === 'lift_pivot') {
    subjDy = (1 - entU) * 180;
    subjRot += (1 - entU) * 0.14;
  }
  const baseSubjX = subj && subj.x != null ? Number(subj.x) : activeW * 0.5;
  const baseSubjY = subj && subj.y != null ? Number(subj.y) : activeH * 0.56;
  const baseSubjScale = subj && subj.scale != null ? Number(subj.scale) : 0.9;

  // Whisper anchorWord timing support for Z-Sandwich kinetic reveal (offset -0.05s, hold >= 0.30s)
  const zAnchorT = (ztxt && finiteNum(ztxt.anchor_local_t) !== null) ? Math.max(0, Number(ztxt.anchor_local_t) - 0.05) : 0;
  const zProg = clamp01((localT - zAnchorT) / Math.max(0.32, dur - zAnchorT));

  // Layers 1-3: Background (0.2-0.4x) -> Z-Sandwich Text -> Subject PNG cutout (1.0x)
  drawZSandwichText(ctx, {
    bgImg: resolveImg(bg),
    subjectImg: resolveImg(subj),
    text: ztxt ? ztxt.text : '',
    cam,
    bgSpeed: bg ? Number(bg.speed) : 0.3,
    subjectSpeed: subj ? Number(subj.speed) : 1.0,
    y: ztxt && ztxt.y != null ? ztxt.y : activeH * 0.42,
    color: (ztxt && ztxt.color) || '#F8FAFC',
    size: (ztxt && ztxt.size) || Math.round(activeW * 0.24),
    progress: zProg,
    animateDigits: ztxt ? ztxt.animate !== false : true,
    bgOpts: {
      zoom: (bg && bg.zoom) || 1.14,
      assetStatus: (bg && bg.status) || 'real'
    },
    subjectOpts: {
      label: (subj && (subj.asset_id || subj.asset)) || 'subject',
      x: baseSubjX + subjDx,
      y: baseSubjY + subjDy,
      scale: baseSubjScale * subjScaleMul,
      rotation: subjRot,
      alpha: Math.min(1, 0.25 + entFade * 0.75),
      assetStatus: (subj && subj.status) || 'real'
    }
  });

  // Optional Stop-Motion Puppet Prop (6-12fps) with motivated edge reach-in & pull-back
  if (beat.prop && (beat.prop.asset_id || beat.prop.asset)) {
    const pImg = resolveImg(beat.prop);
    if (pImg) {
      const pEntU = easeOutBack(clamp01((localT - 0.08) / Math.min(0.44, dur * 0.26)));
      const pExitU = easeIn(clamp01((localT - Math.max(0, dur - 0.34)) / 0.34));
      const basePx = beat.prop.x != null ? Number(beat.prop.x) : activeW * 0.72;
      const basePy = beat.prop.y != null ? Number(beat.prop.y) : activeH * 0.68;
      const enterFrom = beat.prop.enter_from || (basePx >= activeW * 0.5 ? 'right' : 'left');
      const pDx = enterFrom === 'right' ? (1 - pEntU) * 290 + pExitU * 260
        : (enterFrom === 'left' ? (1 - pEntU) * -290 - pExitU * 260 : 0);
      const pDy = enterFrom === 'bottom' ? (1 - pEntU) * 240 + pExitU * 240 : (1 - pEntU) * 45;
      drawCutoutPuppet(ctx, [{
        img: pImg,
        label: beat.prop.asset_id || beat.prop.asset,
        x: basePx + pDx,
        y: basePy + pDy,
        scale: beat.prop.scale != null ? beat.prop.scale : 0.7,
        rotAmpDeg: beat.prop.rot_amp_deg != null ? beat.prop.rot_amp_deg : 3.0,
        bobAmpPx: beat.prop.bob_amp_px != null ? beat.prop.bob_amp_px : 7,
        assetStatus: beat.prop.status || 'real'
      }], time, Number(beat.prop.fps || 8), { cam, speed: 1.0 });
    }
  }

  // Layer 4: Foreground Shallow DOF Blur (1.3-1.8x, 8-18px blur, Varied Enter->Act->Exit motion)
  if (fg) {
    drawForegroundDofLayer(ctx, resolveImg(fg), cam, Number(fg.speed), Number(fg.blur_px), localT, dur, {
      label: fg.asset_id || fg.asset || 'foreground_dof',
      x: fg.x != null ? fg.x : activeW * 0.5,
      y: fg.y != null ? fg.y : activeH * 0.88,
      scale: fg.scale != null ? fg.scale : 1.0,
      edge: fg.edge || 'bottom',
      motion: fg.motion || 'rise_pop',
      assetStatus: fg.status || 'real'
    });
  }

  // Layer 5: Global TextureLabs Surface Overlay
  if (tex) {
    const texImg = resolveImg(tex);
    if (tex.status === 'fallback') {
      throw new Error(`[editorial-motion] Beat ${beat.id}: fallback texture is blocked.`);
    }
    if (texImg && (texImg.naturalWidth || texImg.width)) {
      const raw = unwrapCtx(ctx);
      raw.save();
      raw.globalCompositeOperation = tex.blend || 'multiply';
      raw.globalAlpha = tex.opacity != null ? Number(tex.opacity) : 0.18;
      drawCover(raw, texImg, 0, 0, 1.05, raw.globalAlpha);
      raw.restore();
    }
  }

  if (typeof opts.onCustomOverlay === 'function') {
    opts.onCustomOverlay(createGuardedSceneContext(unwrapCtx(ctx)), beat, localT, time, cam, IMG);
  }
}

function computeBeatCamera(code, p, localT, dur, time) {
  const k = String(code || 'K01').trim().toUpperCase();
  const u = easeInOut(clamp01(p));
  if (k === 'K01') {
    // Slow Push In
    return { x: lerp(-12, 12, u), y: lerp(10, -14, u), zoom: lerp(1.0, 1.12, u), roll: 0 };
  }
  if (k === 'K02') {
    // Slow Pull Out
    return { x: lerp(14, -10, u), y: lerp(-12, 12, u), zoom: lerp(1.13, 1.01, u), roll: 0 };
  }
  if (k === 'K05') {
    // Diagonal Drift
    return { x: lerp(-46, 46, u), y: lerp(34, -34, u), zoom: lerp(1.04, 1.10, u), roll: lerp(-0.008, 0.008, u) };
  }
  if (k === 'K06') {
    // Ken Burns Drift & Subtle Zoom
    return { x: lerp(-34, 28, u), y: lerp(18, -18, u), zoom: lerp(1.02, 1.10, easeOut(p)), roll: 0 };
  }
  if (k === 'K07') {
    // Dutch Roll / Tilt (safe zoom >= 1.14 for zero empty corners)
    return { x: Math.sin(u * Math.PI) * 20, y: 0, zoom: 1.15, roll: lerp(-0.045, 0.035, u) };
  }
  if (k === 'K10') {
    // Horizontal Pan Right
    return { x: lerp(-58, 58, u), y: Math.sin(u * Math.PI) * -10, zoom: 1.08, roll: 0 };
  }
  if (k === 'K11') {
    // Orbit 2.5D Arc
    const ang = (u - 0.5) * Math.PI * 0.85;
    return { x: Math.sin(ang) * 44, y: (1 - Math.cos(ang)) * -26, zoom: 1.07 + Math.sin(u * Math.PI) * 0.05, roll: Math.sin(ang) * 0.014 };
  }
  if (k === 'K14' || k === 'K17') {
    // Crane Up / Pedestal Lift
    return { x: 0, y: lerp(54, -46, easeOutQuart(p)), zoom: lerp(1.06, 1.11, u), roll: 0 };
  }
  if (k === 'K16' || k === 'K27') {
    // Top-Down Map Pan / Path Follow Map
    return { x: lerp(48, -52, u), y: lerp(-36, 40, easeInOut(p)), zoom: lerp(1.05, 1.16, easeOut(p)), roll: lerp(0.010, -0.012, u) };
  }
  if (k === 'K18') {
    // Dolly Zoom (Vertigo)
    return { x: 0, y: lerp(12, -16, u), zoom: lerp(1.0, 1.18, easeInOut(p)), roll: Math.sin(u * Math.PI) * 0.012 };
  }
  if (k === 'K19' || k === 'K24') {
    // Rack Focus / Subtle Breathing
    return { x: Math.sin(u * Math.PI * 1.5) * 18, y: Math.cos(u * Math.PI) * 16, zoom: 1.05 + Math.sin(u * Math.PI) * 0.06, roll: Math.sin(u * Math.PI) * -0.008 };
  }
  if (k === 'K21') {
    // Crash Zoom
    return { x: 0, y: 0, zoom: lerp(1.0, 1.20, easeOutExpo(p)), roll: 0 };
  }
  if (k === 'K25') {
    // Impact Shake at beat entry + hold (safe zoom >= 1.14)
    const sh = impactShake(localT, 0.06, 0.36, 16);
    return { x: sh.x + lerp(-12, 12, u), y: sh.y + lerp(8, -10, u), zoom: 1.15 + (1 - easeOut(clamp01(localT / 0.35))) * 0.05, roll: sh.r };
  }
  // Distinct fallback based on beat index/time
  return { x: lerp(-24, 24, u), y: lerp(14, -14, u), zoom: lerp(1.02, 1.10, u), roll: 0 };
}

function mountManifestVideo(config) {
  const manifest = config.manifest || global.__EDITORIAL_MANIFEST__;
  assertValidSceneManifest(manifest, { registry: config.registry });
  const scenes = manifest.beats.map((b, idx) => ({
    id: b.id != null ? b.id : idx,
    start: Number(b.start),
    dur: Number((Number(b.end) - Number(b.start)).toFixed(6)),
    name: b.name || `Beat ${idx + 1}`,
    trans: idx > 0 ? b.transition : null,
    transDur: b.trans_dur != null ? Number(b.trans_dur) : TRANS_DUR,
    sfx: b.sfx || null,
    narration: b.narration || '',
    camLabel: b.camera_label || (b.camera_code ? `${b.camera_code} • ${b.template || '6-Layer'}` : (b.template || '6-Layer Parallax')),
    _beat: b
  }));

  const extraAssets = Object.assign({}, config.extraAssets || {});
  const regAssets = (config.registry && Array.isArray(config.registry.assets))
    ? config.registry.assets
    : (Array.isArray(manifest.assets) ? manifest.assets : []);
  regAssets.forEach((a) => {
    if (a && a.id && a.path) extraAssets[a.id] = a.path;
  });

  return mountEditorialPreview({
    ...config,
    manifest,
    strictNonPpt: true,
    scenes,
    extraAssets,
    renderScene(ctx, id, p, time, IMG, CACHE, HT, localT, sc) {
      const beat = sc && sc._beat ? sc._beat : manifest.beats[id];
      const dur = Math.max(0.1, sc ? sc.dur : 2.5);
      const cam = computeBeatCamera(beat && beat.camera_code, p, localT, dur, time);
      renderLayeredBeat(ctx, beat, localT, time, cam, IMG, {
        onCustomOverlay: config.onBeatOverlay
      });
      return cam;
    }
  });
}

// ============================================================================
// MAIN INTERACTIVE PREVIEW & HEADLESS EXPORT MOUNTER
// ============================================================================
function mountEditorialPreview(config) {
  const {
    title,
    presetBadge,
    moodLabel = '',
    summary,
    scenes,
    extraAssets = {},
    defaultBgm,
    lightScenes = [],
    renderScene,
    width,
    height,
    channelConfig,
    manifest = null,
    registry = null,
    strictNonPpt = false
  } = config;

  const rawManifest = manifest || global.__EDITORIAL_MANIFEST__ || null;
  const isCustomScenesManifest = Boolean(rawManifest && String(rawManifest.mode || '').toLowerCase() === 'custom_scenes');
  const activeManifest = isCustomScenesManifest ? null : rawManifest;
  if (activeManifest) {
    assertValidSceneManifest(activeManifest, { registry });
  }

  activeW = (typeof width === 'number' && width > 0) ? Math.round(width) : W;
  activeH = (typeof height === 'number' && height > 0) ? Math.round(height) : H;

  const channelCfg = channelConfig && typeof channelConfig === 'object' ? channelConfig : {};
  const assetsBase = normalizeBase(channelCfg.assetsBase != null ? channelCfg.assetsBase : 'assets/');
  const cfgFonts = channelCfg.fonts && typeof channelCfg.fonts === 'object' ? channelCfg.fonts : {};
  activeFonts = {
    label: cfgFonts.label || DEFAULT_FONTS.label,
    ui:    cfgFonts.ui || cfgFonts.label || DEFAULT_FONTS.ui,
    serif: cfgFonts.serif || DEFAULT_FONTS.serif,
    mono:  cfgFonts.mono || DEFAULT_FONTS.mono
  };

  const rawBgmList = Array.isArray(channelCfg.bgmList) && channelCfg.bgmList.length
    ? channelCfg.bgmList
    : DEFAULT_BGM_LIST;
  const resolvedBgmList = rawBgmList.map(item => {
    const resolvedSrc = resolveAssetPath(assetsBase, item.src || '');
    return {
      src: resolvedSrc,
      label: item.label || item.title || resolvedSrc.split('/').pop(),
      mood: item.mood || '',
      fileLabel: item.fileLabel || resolvedSrc.split('/').pop()
    };
  });

  const rawSfxMap = Object.assign({}, DEFAULT_SFX_MAP, channelCfg.sfxMap || {});
  const resolvedSfxMap = {};
  Object.keys(rawSfxMap).forEach(k => {
    if (rawSfxMap[k]) resolvedSfxMap[k] = resolveAssetPath(assetsBase, rawSfxMap[k]);
  });

  const fallbackBgm = resolvedBgmList[0] ? resolvedBgmList[0].src : resolveAssetPath(assetsBase, 'bgm_1_dramatic.mp3');
  const resolvedDefaultBgm = defaultBgm ? resolveAssetPath(assetsBase, defaultBgm) : fallbackBgm;

  activeChannelConfig = {
    assetsBase,
    fonts: { ...activeFonts },
    bgmList: resolvedBgmList,
    sfxMap: { ...resolvedSfxMap }
  };

  const exportMode = detectExportMode(config);

  // Audio-first timing.json override (injected by render.mjs --timing or config.timing)
  const timingSpec = config.timing || global.__EDITORIAL_TIMING__ || null;
  let timingHydrated = false;
  if (timingSpec && Array.isArray(timingSpec.scenes) && timingSpec.scenes.length > 0) {
    const byId = new Map(timingSpec.scenes.map(ts => [Number(ts.id), ts]));
    let anyMissingStart = false;

    scenes.forEach(sc => {
      const ts = byId.get(Number(sc.id));
      if (ts) {
        timingHydrated = true;
        sc._timingHydrated = true;
        const tsDur = finiteNum(ts.dur);
        if (tsDur !== null && tsDur > 0) sc.dur = tsDur;
        const tsStart = finiteNum(ts.start);
        if (tsStart !== null && tsStart >= 0) {
          sc.start = tsStart;
        } else {
          anyMissingStart = true;
        }
        const clipDur = finiteNum(ts.clip_dur);
        if (clipDur !== null) sc.clip_dur = clipDur;
        const breathPause = finiteNum(ts.breath_pause);
        if (breathPause !== null) sc.breath_pause = breathPause;
        if (Array.isArray(ts.words)) sc.words = ts.words;
        if (Object.prototype.hasOwnProperty.call(ts, 'anchorWord')) sc.anchorWord = ts.anchorWord;
        if (Object.prototype.hasOwnProperty.call(ts, 't_anchor')) sc.t_anchor = finiteNum(ts.t_anchor);
        if (Object.prototype.hasOwnProperty.call(ts, 't_in')) sc.t_in = finiteNum(ts.t_in);
        if (ts.anchors && typeof ts.anchors === 'object') sc.anchors = ts.anchors;
        if (Array.isArray(ts.unmatched_words)) sc.unmatched_words = ts.unmatched_words;
      } else {
        anyMissingStart = true;
      }
    });

    if (anyMissingStart) {
      let cursor = 0;
      scenes.forEach(sc => {
        sc.start = Number(cursor.toFixed(6));
        cursor += (finiteNum(sc.dur) !== null && Number(sc.dur) > 0) ? Number(sc.dur) : 0;
      });
    }
  }

  const totalDur = scenes.length > 0
    ? Number(Math.max(
        scenes.reduce((s, sc) => s + (finiteNum(sc.dur) || 0), 0),
        (finiteNum(scenes[scenes.length - 1].start) || 0) + (finiteNum(scenes[scenes.length - 1].dur) || 0)
      ).toFixed(6))
    : 0;

  document.title = `${title} — Editorial Motion v12`;

  if (exportMode) {
    document.documentElement.style.cssText = 'margin:0;padding:0;background:#000;overflow:hidden;';
    document.body.style.cssText = `margin:0;padding:0;width:${activeW}px;height:${activeH}px;min-height:0;display:block;overflow:hidden;background:#000;`;
    document.body.innerHTML = `<canvas id="c" width="${activeW}" height="${activeH}" style="width:${activeW}px;height:${activeH}px;display:block;margin:0;padding:0;background:#000;"></canvas>`;
  } else {
    const bgmOptionsHtml = resolvedBgmList.map(item => {
      const moodTxt = item.mood ? ` (${item.mood})` : '';
      return `<div class="bgm-opt" data-src="${escapeAttr(item.src)}"><span><b>${item.label}</b>${moodTxt}</span><span>${item.fileLabel}</span></div>`;
    }).join('\n        ');

    let stageStyleAttr = '';
    let canvasStyleAttr = '';
    if (activeW !== W || activeH !== H) {
      const dispW = activeW > activeH ? 640 : Math.round((720 * activeW) / activeH);
      const dispH = activeW > activeH ? Math.round((640 * activeH) / activeW) : 720;
      stageStyleAttr = ` style="width:${dispW}px;height:${dispH}px;"`;
      canvasStyleAttr = ` style="width:${dispW}px;height:${dispH}px;"`;
    }

    document.body.innerHTML = `
  <div class="shell">
    <div class="stage-wrap"${stageStyleAttr}><canvas id="c" width="${activeW}" height="${activeH}"${canvasStyleAttr}></canvas></div>
    <div class="panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="badge">${presetBadge}</span>
        <a href="index.html" style="color:#94A3B8;font-size:12px;text-decoration:none;font-weight:700;white-space:nowrap;">← All 5 Demos</a>
      </div>
      <h1>${title}</h1>
      ${moodLabel ? `<div style="font-size:11px;font-weight:700;color:#7DD3FC;letter-spacing:0.04em;margin-top:-6px;">${moodLabel}</div>` : ''}
      <p class="sub">${summary}</p>
      <div class="cam-readout"><span id="camModeTxt">CAM</span><span id="camValTxt">Z:1.00×</span></div>
      <div id="narrationBox" style="display:none;background:rgba(15,23,42,0.85);border:1px solid rgba(148,163,184,0.22);border-left:3px solid #FACC15;border-radius:10px;padding:10px 12px;font-size:13px;line-height:1.5;color:#E2E8F0;">
        <div style="font-size:10px;font-weight:800;letter-spacing:0.08em;color:#FDE047;margin-bottom:4px;text-transform:uppercase;">Narration Script (Voiceover — Humanized)</div>
        <div id="narrationTxt"></div>
      </div>
      <div class="controls">
        <button id="playBtn">▶ Play Preview</button>
        <button id="resetBtn" class="sec">↺ 00:00</button>
        <button id="muteBtn" class="sec">🔊 BGM+SFX</button>
      </div>
      <div>
        <input id="scrub" type="range" min="0" max="${totalDur}" step="0.02" value="0" />
        <div class="time-row"><span id="timeTxt">00:00.00 / ${formatTime(totalDur)}</span><span id="shotTxt">SCENE 1 / ${scenes.length}</span></div>
      </div>
      <div class="section-label">Select Documentary Backsound (Owner Gate)</div>
      <div class="bgm-list">
        ${bgmOptionsHtml}
      </div>
      <div class="section-label">Jump to Scene (${scenes.length} Unique Scenes)</div>
      <div class="shots" id="shotsGrid"></div>
    </div>
  </div>
  <audio id="bgmAudio" loop></audio>`;
  }

  const mainCanvas = document.getElementById('c');
  const mainCtx = mainCanvas.getContext('2d');
  const bufA = document.createElement('canvas'); bufA.width = activeW; bufA.height = activeH;
  const ctxA = bufA.getContext('2d');
  const bufB = document.createElement('canvas'); bufB.width = activeW; bufB.height = activeH;
  const ctxB = bufB.getContext('2d');

  const htCanvas = document.createElement('canvas'); htCanvas.width = 12; htCanvas.height = 12;
  const htCtx = htCanvas.getContext('2d');
  htCtx.fillStyle = 'rgba(0,0,0,0.22)';
  htCtx.beginPath(); htCtx.arc(3, 3, 2.0, 0, Math.PI * 2); htCtx.fill();
  htCtx.beginPath(); htCtx.arc(9, 9, 2.0, 0, Math.PI * 2); htCtx.fill();
  const HT = mainCtx.createPattern(htCanvas, 'repeat');

  const BASE_ASSETS = {
    texPaper: resolveAssetPath(assetsBase, 'tex_paper.jpg'),
    texWood:  resolveAssetPath(assetsBase, 'tex_wood.jpg'),
    texFilm:  resolveAssetPath(assetsBase, 'tex_film.jpg')
  };
  if (!config.skipLegacyBaseAssets) {
    BASE_ASSETS.mug      = resolveAssetPath(assetsBase, 'coffee_mug_cutout.png');
    BASE_ASSETS.handL    = resolveAssetPath(assetsBase, 'hand_left_cutout.png');
    BASE_ASSETS.handR    = resolveAssetPath(assetsBase, 'hand_right_cutout.png');
    BASE_ASSETS.handPen  = resolveAssetPath(assetsBase, 'hand_pen_cutout.png');
    BASE_ASSETS.crowdL   = resolveAssetPath(assetsBase, 'crowd_left_cutout.png');
    BASE_ASSETS.crowdR   = resolveAssetPath(assetsBase, 'crowd_right_cutout.png');
    BASE_ASSETS.keyboard = resolveAssetPath(assetsBase, 'keyboard_1962_cutout.png');
  }
  Object.keys(extraAssets).forEach(ek => {
    if (extraAssets[ek]) BASE_ASSETS[ek] = resolveAssetPath(assetsBase, extraAssets[ek]);
  });

  const IMG = {}, CACHE = {};
  function prebake(im, f, maxW, pad = 22) {
    if (!im || !im.naturalWidth) return null;
    const sc = Math.min(1, maxW / im.naturalWidth);
    const w = Math.round(im.naturalWidth * sc), h = Math.round(im.naturalHeight * sc);
    const cv = document.createElement('canvas'); cv.width = w + pad * 2; cv.height = h + pad * 2;
    const cx = cv.getContext('2d'); cx.filter = f; cx.drawImage(im, pad, pad, w, h); return cv;
  }

  let playing = false, curT = 0, lastTs = 0, lastSceneId = -1;
  let lastCam = { x: 0, y: 0, zoom: 1.0, roll: 0 };

  function getSceneAt(t) {
    for (let i = scenes.length - 1; i >= 0; i--) if (t >= scenes[i].start) return scenes[i];
    return scenes[0];
  }

  const VIGNETTE_INNER_RATIO = 480 / 1080;
  const VIGNETTE_OUTER_RATIO = 1280 / Math.hypot(1080, 1920);

  const guardedCtxA = activeManifest ? createGuardedSceneContext(ctxA) : createCustomSceneContext(ctxA);
  const guardedCtxB = activeManifest ? createGuardedSceneContext(ctxB) : createCustomSceneContext(ctxB);

  global.renderAt = function(t, dur = totalDur) {
    const safeDur = (typeof dur === 'number' && dur > 0) ? dur : totalDur;
    const safeT = Number.isFinite(t) ? t : 0;
    const time = exportMode
      ? Math.max(0, Math.min(safeDur - 1e-4, safeT))
      : (((safeT % safeDur) + safeDur) % safeDur);
    const sc = getSceneAt(time);
    const scIdx = scenes.indexOf(sc);
    const localT = time - sc.start;
    const tDur = sc.transDur != null ? sc.transDur : TRANS_DUR;
    const life = sc.dur + tDur;
    const p = localT / life;

    ctxB.clearRect(0, 0, activeW, activeH);
    lastCam = renderScene(guardedCtxB, sc.id, p, time, IMG, CACHE, HT, localT, sc) || { x: 0, y: 0, zoom: 1, roll: 0 };
    mainCtx.clearRect(0, 0, activeW, activeH);

    if (scIdx > 0 && sc.trans && tDur > 0 && localT < tDur) {
      const prev = scenes[scIdx - 1];
      const prevLife = prev.dur + tDur;
      const prevP = Math.min(1.0, (prev.dur + localT) / prevLife);
      ctxA.clearRect(0, 0, activeW, activeH);
      renderScene(guardedCtxA, prev.id, prevP, time, IMG, CACHE, HT, prev.dur + localT, prev);
      const enforceNonPpt = Boolean(strictNonPpt || activeManifest);
      if (enforceNonPpt || ALLOWED_NON_PPT_TRANSITIONS.includes(sc.trans)) {
        const fgLayer = sc._beat && Array.isArray(sc._beat.layers)
          ? sc._beat.layers.find(l => l && l.type === 'foreground_dof')
          : null;
        const fgImg = fgLayer ? IMG[fgLayer.asset_id || fgLayer.asset] : null;
        compositeNonPptTransition(mainCtx, bufA, bufB, sc.trans, localT / tDur, time, {
          fgImg,
          blurPx: fgLayer ? Number(fgLayer.blur_px || 12) : 12,
          htPattern: HT
        });
      } else {
        compositeTransition(mainCtx, bufA, bufB, sc.trans, localT / tDur, time);
      }
    } else {
      mainCtx.drawImage(bufB, 0, 0);
    }

    // Global TextureLabs 35mm film grain boil (8-12fps)
    const grainLayer = sc._beat && Array.isArray(sc._beat.layers)
      ? sc._beat.layers.find(l => l && l.type === 'grain')
      : null;
    const grainImg = grainLayer && IMG[grainLayer.asset_id || grainLayer.asset]
      ? IMG[grainLayer.asset_id || grainLayer.asset]
      : IMG.texFilm;
    const grainFps = grainLayer && grainLayer.fps != null ? Number(grainLayer.fps) : 10;
    if (grainImg && grainImg.complete && grainImg.naturalWidth > 0) {
      drawGrainBoil(mainCtx, grainImg, time, grainFps, {
        isLight: lightScenes.includes(sc.id),
        opacity: grainLayer && grainLayer.opacity != null ? Number(grainLayer.opacity) : (lightScenes.includes(sc.id) ? 0.10 : 0.09),
        assetStatus: grainLayer && grainLayer.status ? grainLayer.status : 'real',
        label: grainLayer ? (grainLayer.asset_id || grainLayer.asset || 'grain') : 'texFilm'
      });
    }

    const rInner = Math.round(Math.min(activeW, activeH) * VIGNETTE_INNER_RATIO);
    const rOuter = Math.round(Math.hypot(activeW, activeH) * VIGNETTE_OUTER_RATIO);
    const vg = mainCtx.createRadialGradient(activeW / 2, activeH / 2, rInner, activeW / 2, activeH / 2, rOuter);
    vg.addColorStop(0, 'rgba(0,0,0,0)'); vg.addColorStop(1, 'rgba(0,0,0,0.36)');
    mainCtx.fillStyle = vg; mainCtx.fillRect(0, 0, activeW, activeH);

    if (!exportMode) {
      mainCtx.fillStyle = 'rgba(255,255,255,0.16)'; mainCtx.fillRect(0, 0, activeW, 9);
      mainCtx.fillStyle = '#FACC15'; mainCtx.fillRect(0, 0, activeW * (time / safeDur), 9);
    }
  };

  // Export Metadata & Scene Timeline Contracts
  global.__EDITORIAL_META__ = {
    version: '13.0',
    title,
    totalDur,
    width: activeW,
    height: activeH,
    defaultBgm: resolvedDefaultBgm,
    sfxMap: { ...resolvedSfxMap },
    exportMode,
    manifestValidated: Boolean(activeManifest)
  };
  global.__EDITORIAL_SCENES__ = scenes;

  // Deterministic Asset Loader (tracks loaded + failed, warns on missing assets)
  const keys = Object.keys(BASE_ASSETS);
  const loadedAssets = [];
  const failedAssets = [];
  let doneCount = 0;

  let resolveAssetsReady;
  const assetsReadyPromise = new Promise(resolve => { resolveAssetsReady = resolve; });

  global.__EDITORIAL_ASSETS__ = {
    ready: assetsReadyPromise,
    total: keys.length,
    loaded: loadedAssets,
    failed: failedAssets
  };

  function finishAssets() {
    CACHE.crowdL_blur = prebake(IMG.crowdL, 'blur(12px)', 640, 28);
    CACHE.crowdR_blur = prebake(IMG.crowdR, 'blur(12px)', 640, 28);
    CACHE.mug_blur    = prebake(IMG.mug, 'blur(10px)', 380, 24);
    Object.keys(extraAssets).forEach(ek => {
      if (IMG[ek] && IMG[ek].naturalWidth) {
        CACHE[ek + '_bw']   = prebake(IMG[ek], 'grayscale(100%) contrast(135%)', 960, 0);
        CACHE[ek + '_blur'] = prebake(IMG[ek], 'blur(12px)', 640, 28);
      }
    });
    resolveAssetsReady({
      loaded: loadedAssets,
      failed: failedAssets,
      total: keys.length
    });
    global.renderAt(curT, totalDur);
  }

  if (keys.length === 0) {
    finishAssets();
  } else {
    keys.forEach(k => {
      const src = BASE_ASSETS[k];
      const im = new Image();
      let settled = false;
      im.onload = () => {
        if (settled) return;
        settled = true;
        loadedAssets.push({ key: k, src });
        doneCount++;
        if (doneCount === keys.length) finishAssets();
      };
      im.onerror = () => {
        if (settled) return;
        settled = true;
        failedAssets.push({ key: k, src });
        console.warn('[editorial-motion] Missing asset:', k, src);
        doneCount++;
        if (doneCount === keys.length) finishAssets();
      };
      im.src = src;
      IMG[k] = im;
    });
  }

  // Defer initial render until images settle in manifest mode so verifyCutoutAlphaRuntime
  // never throws synchronously on unloaded Image() handles before onload completes.
  if (!activeManifest && keys.length > 0) {
    global.renderAt(0, totalDur);
  }

  if (exportMode) return;

  // Interactive Browser Preview Controls
  const bgmAudio = document.getElementById('bgmAudio');
  bgmAudio.src = resolvedDefaultBgm; bgmAudio.volume = 0.42;

  function playSfx(kind) {
    if (bgmAudio.muted || !playing || !kind || !resolvedSfxMap[kind]) return;
    const a = new Audio(resolvedSfxMap[kind]);
    a.volume = kind === 'boom' ? 0.55 : 0.40;
    a.play().catch(() => {});
  }

  const playBtn = document.getElementById('playBtn');
  const resetBtn = document.getElementById('resetBtn');
  const muteBtn = document.getElementById('muteBtn');
  const scrub = document.getElementById('scrub');
  const timeTxt = document.getElementById('timeTxt');
  const shotTxt = document.getElementById('shotTxt');
  const camModeTxt = document.getElementById('camModeTxt');
  const camValTxt = document.getElementById('camValTxt');
  const narrationBox = document.getElementById('narrationBox');
  const narrationTxt = document.getElementById('narrationTxt');
  const shotsGrid = document.getElementById('shotsGrid');

  scenes.forEach(s => {
    const b = document.createElement('button');
    b.className = 'shot-btn'; b.textContent = s.name;
    b.onclick = () => { curT = s.start; lastSceneId = s.id; global.renderAt(curT, totalDur); syncUI(); };
    shotsGrid.appendChild(b);
  });

  document.querySelectorAll('.bgm-opt').forEach(el => {
    if (el.dataset.src === resolvedDefaultBgm) el.classList.add('active');
    el.onclick = () => {
      document.querySelectorAll('.bgm-opt').forEach(x => x.classList.remove('active'));
      el.classList.add('active');
      const wasPlaying = !bgmAudio.paused;
      bgmAudio.src = el.dataset.src;
      if (wasPlaying || playing) bgmAudio.play().catch(() => {});
    };
  });

  function syncUI() {
    scrub.value = curT.toFixed(2);
    timeTxt.textContent = `${formatTime(curT)} / ${formatTime(totalDur)}`;
    const sc = getSceneAt(curT);
    const scIdx = scenes.indexOf(sc);
    shotTxt.textContent = `SCENE ${scIdx + 1} / ${scenes.length}`;
    const transTag = sc.trans ? ` • ${sc.trans.split('_')[0]}` : '';
    camModeTxt.textContent = `${sc.camLabel}${transTag}`;
    const deg = Math.round(((lastCam.roll || 0) * 180) / Math.PI);
    camValTxt.textContent = `Z:${(lastCam.zoom || 1).toFixed(2)}× X:${Math.round(lastCam.x || 0)} Y:${Math.round(lastCam.y || 0)}${deg ? ` R:${deg}°` : ''}`;
    if (sc.narration) {
      narrationBox.style.display = 'block';
      narrationTxt.textContent = sc.narration;
    } else {
      narrationBox.style.display = 'none';
    }
    document.querySelectorAll('.shot-btn').forEach((b, i) => b.classList.toggle('active', i === scIdx));
  }

  function tick(ts) {
    if (!playing) return;
    if (!lastTs) lastTs = ts;
    const dt = Math.min(0.05, (ts - lastTs) / 1000);
    lastTs = ts;
    curT = (curT + dt) % totalDur;
    const sc = getSceneAt(curT);
    if (sc.id !== lastSceneId) { lastSceneId = sc.id; playSfx(sc.sfx); }
    global.renderAt(curT, totalDur);
    syncUI();
    requestAnimationFrame(tick);
  }

  playBtn.onclick = () => {
    playing = !playing;
    playBtn.textContent = playing ? '⏸ Pause' : '▶ Play Preview';
    if (playing) { lastTs = 0; lastSceneId = -1; bgmAudio.play().catch(() => {}); requestAnimationFrame(tick); }
    else bgmAudio.pause();
  };
  resetBtn.onclick = () => { curT = 0; lastSceneId = -1; bgmAudio.currentTime = 0; global.renderAt(0, totalDur); syncUI(); };
  muteBtn.onclick = () => { bgmAudio.muted = !bgmAudio.muted; muteBtn.textContent = bgmAudio.muted ? '🔇 Muted' : '🔊 BGM+SFX'; };
  scrub.oninput = () => { curT = parseFloat(scrub.value); lastSceneId = getSceneAt(curT).id; global.renderAt(curT, totalDur); syncUI(); };
  syncUI();
}

global.EM = {
  W, H, TRANS_DUR, REQUIRED_CORE_LAYERS, ALLOWED_NON_PPT_TRANSITIONS, LAYER_LIMITS,
  clamp01, easeOut, easeOutQuart, easeOutExpo, easeIn, easeInOut, easeOutBack,
  lerp, seeded, stepped, impactShake, withCam, drawCover, traceTornRect,
  createGuardedSceneContext, createCustomSceneContext, verifyCutoutAlphaRuntime,
  drawParallaxLayer, drawForegroundDofLayer, drawZSandwichText, drawGrainBoil, drawCutoutPuppet,
  compositeNonPptTransition, validateSceneManifest, assertValidSceneManifest, renderLayeredBeat, computeBeatCamera,
  drawAnchoredYear, drawTapeReveal, drawSerifPunch, drawSource, drawBlueDottedCurve,
  getSize, getFonts, getChannelConfig, getAnchorLocalT, hasTimingData,
  mountEditorialPreview, mountManifestVideo
};
})(typeof window !== 'undefined' ? window : globalThis);
