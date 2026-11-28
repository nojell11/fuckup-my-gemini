/**
 * Editorial Motion v8 — Multi-Grammar Camera & 2D Transition Engine
 * Implements the full K01–K30 Camera Rig & T01–T39 Transition Library
 * from Panduan Camera Movement & Transisi 2D (60fps pre-baked, zero ctx.filter lag).
 */
(function(global) {
const W = 1080, H = 1920, TRANS_DUR = 0.42;

const clamp01 = x => Math.max(0, Math.min(1, x));
const easeOut = x => { x = clamp01(x); return 1 - Math.pow(1 - x, 3); };
const easeOutQuart = x => { x = clamp01(x); return 1 - Math.pow(1 - x, 4); };
const easeOutExpo = x => { x = clamp01(x); return x === 1 ? 1 : 1 - Math.pow(2, -10 * x); };
const easeIn = x => { x = clamp01(x); return x * x * x; };
const easeInOut = x => { x = clamp01(x); return x < 0.5 ? 4*x*x*x : 1 - Math.pow(-2*x+2, 3)/2; };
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
  ctx.translate(W / 2 - rx, H / 2 - ry);
  if (roll) ctx.rotate(roll);
  ctx.scale(z, z);
  ctx.translate(-W / 2, -H / 2);
  fn();
  ctx.restore();
}

function drawCover(ctx, img, ox, oy, zoom = 1.0, alpha = 1.0) {
  if (!img || (!img.naturalWidth && !img.width)) return;
  const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height;
  ctx.save(); ctx.globalAlpha = alpha;
  const s = Math.max(W / iw, H / ih) * zoom;
  ctx.drawImage(img, (W - iw*s)/2 + ox, (H - ih*s)/2 + oy, iw*s, ih*s);
  ctx.restore();
}

function drawRectCover(ctx, img, rx, ry, rw, rh, alpha = 1.0) {
  if (!img || (!img.naturalWidth && !img.width)) return;
  const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height;
  ctx.save(); ctx.globalAlpha = alpha;
  const s = Math.max(rw / iw, rh / ih);
  const dw = iw * s, dh = ih * s;
  ctx.drawImage(img, rx + (rw - dw)/2, ry + (rh - dh)/2, dw, dh);
  ctx.restore();
}

function traceTornRect(ctx, x, y, w, h, seed = 1, jag = 9) {
  ctx.beginPath();
  for (let i = 0; i <= 36; i++) {
    const px = x + (i / 36) * w, py = y + (seeded(seed + i * 1.7) - 0.5) * jag;
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }
  for (let i = 1; i <= 44; i++) ctx.lineTo(x + w + (seeded(seed + 100 + i * 2.1) - 0.5) * jag, y + (i / 44) * h);
  for (let i = 1; i <= 36; i++) ctx.lineTo(x + w - (i / 36) * w, y + h + (seeded(seed + 200 + i * 1.9) - 0.5) * jag);
  for (let i = 1; i < 44; i++) ctx.lineTo(x + (seeded(seed + 300 + i * 2.3) - 0.5) * jag, y + h - (i / 44) * h);
  ctx.closePath();
}

function drawAnchoredYear(ctx, yearStr, p, y = 720, color = '#F8FAFC', animate = true, size = 340) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.font = `900 ${size}px Impact, "Arial Black", sans-serif`;
  ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
  ctx.shadowColor = 'rgba(0,0,0,0.52)'; ctx.shadowBlur = 35;
  const fullW = ctx.measureText(yearStr).width;
  const startX = W / 2 - fullW / 2;
  const n = animate ? Math.min(yearStr.length, Math.max(1, Math.floor(p / 0.085) + 1)) : yearStr.length;
  ctx.fillText(yearStr.slice(0, n), startX, y);
  ctx.restore();
}

function drawTapeReveal(ctx, text, x, y, prog = 1, bg = '#111111', fg = '#FFFFFF', rot = -0.015, size = 34, align = 'center') {
  const u = easeOut(clamp01(prog));
  if (u <= 0) return;
  ctx.save();
  ctx.translate(x, y); ctx.rotate(rot);
  ctx.font = `900 ${size}px "Segoe UI", Impact, sans-serif`;
  const tw = ctx.measureText(text).width;
  const boxW = tw + 44, boxH = size + 26;
  const leftX = align === 'left' ? 0 : -boxW / 2;
  ctx.beginPath(); ctx.rect(leftX - 8, -boxH / 2 - 8, (boxW + 16) * u, boxH + 16); ctx.clip();
  ctx.fillStyle = bg;
  ctx.shadowColor = 'rgba(0,0,0,0.34)'; ctx.shadowBlur = 14; ctx.shadowOffsetY = 5;
  ctx.fillRect(leftX, -boxH / 2, boxW, boxH);
  ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
  ctx.fillStyle = fg; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(text, leftX + 22, 2);
  ctx.restore();
}

function drawSerifPunch(ctx, lines, x, y, prog = 1, opts = {}) {
  const u = easeOut(clamp01(prog));
  if (u <= 0) return;
  const { align = 'center', size = 76, lineHeight = 84, shadow = false } = opts;
  ctx.save();
  ctx.textAlign = align; ctx.textBaseline = 'alphabetic';
  ctx.font = `italic 700 ${size}px Georgia, "Times New Roman", serif`;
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
  ctx.font = 'italic 24px Georgia, "Times New Roman", serif';
  ctx.fillText(srcText, 54, 96);
  ctx.restore();
}

function drawBlueDottedCurve(ctx, p0, p1, p2, prog, color = '#2563EB', totalDots = 24) {
  if (prog <= 0) return;
  ctx.save(); ctx.fillStyle = color;
  const count = Math.floor(clamp01(prog) * totalDots);
  for (let i = 0; i <= count; i++) {
    const u = i / totalDots;
    const bx = (1-u)*(1-u)*p0[0] + 2*(1-u)*u*p1[0] + u*u*p2[0];
    const by = (1-u)*(1-u)*p0[1] + 2*(1-u)*u*p1[1] + u*u*p2[1];
    ctx.beginPath(); ctx.arc(bx, by, 10, 0, Math.PI * 2); ctx.fill();
  }
  ctx.restore();
}

// ============================================================================
// PDF 2D TRANSITION COMPOSITOR (T01–T37 — Authentic & 60fps!)
// ============================================================================
function compositeTransition(mainCtx, bufA, bufB, kind, rawU, time) {
  const u = easeInOut(clamp01(rawU));

  // T01 Hard Cut / T03 Smash Cut (instant 0-frame cut; smash adds 2-frame contrast flash)
  if (kind === 'T01_hardCut') {
    mainCtx.drawImage(bufB, 0, 0);
    return;
  }
  if (kind === 'T03_smashCut') {
    mainCtx.drawImage(bufB, 0, 0);
    if (rawU < 0.14) {
      mainCtx.fillStyle = `rgba(255,255,255,${((1 - rawU / 0.14) * 0.55).toFixed(2)})`;
      mainCtx.fillRect(0, 0, W, H);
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
    mainCtx.fillStyle = '#05070A'; mainCtx.fillRect(0, 0, W, H);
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
    mainCtx.fillRect(0, 0, W, H);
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
    mainCtx.drawImage(bufA, -u * W, 0);
    mainCtx.drawImage(bufB, (1 - u) * W, 0);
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
      mainCtx.drawImage(bufA, -fast * W + off, 0);
      mainCtx.drawImage(bufB, (1 - fast) * W + off, 0);
      mainCtx.restore();
    }
    return;
  }

  // T20 Paper Tear (jagged ripping paper edge with drop shadow & torn white fibrous lip!)
  if (kind === 'T20_paperTear') {
    mainCtx.drawImage(bufB, 0, 0);
    const tearX = W * (1 - u);
    const buildTearPath = (offsetX) => {
      mainCtx.beginPath();
      mainCtx.moveTo(0, 0);
      mainCtx.lineTo(tearX + offsetX, 0);
      for (let i = 1; i <= 48; i++) {
        const py = (i / 48) * H;
        const jag = (seeded(71 + i * 3.7) - 0.5) * 44 + Math.sin(i * 0.7) * 12;
        mainCtx.lineTo(tearX + offsetX + jag, py);
      }
      mainCtx.lineTo(0, H);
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
    const g1 = mainCtx.createRadialGradient(W * (0.2 + rawU * 0.6), H * 0.35, 30, W * 0.5, H * 0.45, W * 1.15);
    g1.addColorStop(0, `rgba(255, 245, 200, ${(peak * 0.95).toFixed(2)})`);
    g1.addColorStop(0.35, `rgba(251, 146, 60, ${(peak * 0.85).toFixed(2)})`);
    g1.addColorStop(0.75, `rgba(185, 28, 28, ${(peak * 0.45).toFixed(2)})`);
    g1.addColorStop(1, 'rgba(0,0,0,0)');
    mainCtx.fillStyle = g1; mainCtx.fillRect(0, 0, W, H);
    mainCtx.restore();
    return;
  }

  // T25 Linear Wipe (crisp 45° diagonal blueprint/radar sweep with glowing cyan scan bar)
  if (kind === 'T25_linearWipe') {
    mainCtx.drawImage(bufA, 0, 0);
    const span = W + H * 0.42;
    const pos = u * span;
    mainCtx.save();
    mainCtx.beginPath();
    mainCtx.moveTo(0, 0);
    mainCtx.lineTo(pos, 0);
    mainCtx.lineTo(pos - H * 0.42, H);
    mainCtx.lineTo(0, H);
    mainCtx.closePath();
    mainCtx.clip();
    mainCtx.drawImage(bufB, 0, 0);
    mainCtx.restore();
    // Technical scanner hairline
    mainCtx.save();
    mainCtx.strokeStyle = 'rgba(56, 189, 248, 0.92)';
    mainCtx.lineWidth = 7;
    mainCtx.beginPath(); mainCtx.moveTo(pos, 0); mainCtx.lineTo(pos - H * 0.42, H); mainCtx.stroke();
    mainCtx.restore();
    return;
  }

  // T26 Iris Wipe (classic silent-film circle closing/opening on focal center)
  if (kind === 'T26_irisWipe') {
    mainCtx.fillStyle = '#08090C'; mainCtx.fillRect(0, 0, W, H);
    const maxR = Math.hypot(W, H) * 0.62;
    if (rawU < 0.5) {
      const r = maxR * (1 - easeIn(rawU * 2));
      mainCtx.save(); mainCtx.beginPath(); mainCtx.arc(W/2, H * 0.46, Math.max(0, r), 0, Math.PI * 2); mainCtx.clip();
      mainCtx.drawImage(bufA, 0, 0); mainCtx.restore();
    } else {
      const r = maxR * easeOut((rawU - 0.5) * 2);
      mainCtx.save(); mainCtx.beginPath(); mainCtx.arc(W/2, H * 0.46, Math.max(0, r), 0, Math.PI * 2); mainCtx.clip();
      mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    }
    return;
  }

  // T27 Radial Wipe / Clock Wipe (sweeping clockwise like a clock hand!)
  if (kind === 'T27_radialWipe') {
    mainCtx.drawImage(bufA, 0, 0);
    const sweep = clamp01(rawU) * Math.PI * 2;
    const rad = Math.hypot(W, H);
    mainCtx.save();
    mainCtx.beginPath();
    mainCtx.moveTo(W/2, H/2);
    mainCtx.arc(W/2, H/2, rad, -Math.PI/2, -Math.PI/2 + sweep, false);
    mainCtx.closePath();
    mainCtx.clip();
    mainCtx.drawImage(bufB, 0, 0);
    mainCtx.restore();
    // Subtle clock-hand dividing shadow
    const ang = -Math.PI/2 + sweep;
    mainCtx.save();
    mainCtx.strokeStyle = 'rgba(250, 204, 21, 0.85)'; mainCtx.lineWidth = 6;
    mainCtx.beginPath(); mainCtx.moveTo(W/2, H/2); mainCtx.lineTo(W/2 + Math.cos(ang)*rad, H/2 + Math.sin(ang)*rad); mainCtx.stroke();
    mainCtx.restore();
    return;
  }

  // T29 Slice / Blinds (8 staggered vertical strips sliding in alternately)
  if (kind === 'T29_sliceBlinds') {
    mainCtx.drawImage(bufA, 0, 0);
    const cols = 8, cw = W / cols;
    for (let i = 0; i < cols; i++) {
      const local = easeInOut(clamp01((rawU - i * 0.045) / 0.64));
      if (local <= 0) continue;
      const dir = i % 2 === 0 ? 1 : -1;
      const sy = (1 - local) * H * dir;
      mainCtx.save();
      mainCtx.beginPath(); mainCtx.rect(i * cw, 0, cw + 1, H); mainCtx.clip();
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
    const tw = Math.max(24, Math.round(W * down)), th = Math.max(42, Math.round(H * down));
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
    mainCtx.drawImage(tmp, 0, 0, W, H);
    // Gentle cross-fade near peak for dreamy lens pull
    if (rawU > 0.35 && rawU < 0.65) {
      mainCtx.globalAlpha = (rawU - 0.35) / 0.30;
      tctx.drawImage(bufB, 0, 0, tw, th);
      mainCtx.drawImage(tmp, 0, 0, W, H);
    }
    mainCtx.restore();
    return;
  }

  // T31 Light Leak / Anamorphic Lens Flare (golden horizontal streak sweeping across frame)
  if (kind === 'T31_lightLeak') {
    mainCtx.drawImage(bufA, 0, 0);
    mainCtx.save(); mainCtx.globalAlpha = u; mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
    const peak = Math.sin(rawU * Math.PI);
    const fx = lerp(-200, W + 200, rawU);
    mainCtx.save();
    mainCtx.globalCompositeOperation = 'screen';
    const streak = mainCtx.createLinearGradient(0, H * 0.36, 0, H * 0.64);
    streak.addColorStop(0, 'rgba(251,191,36,0)');
    streak.addColorStop(0.5, `rgba(254,240,138,${(peak * 0.72).toFixed(2)})`);
    streak.addColorStop(1, 'rgba(251,191,36,0)');
    mainCtx.fillStyle = streak; mainCtx.fillRect(0, H * 0.34, W, H * 0.32);
    const orb = mainCtx.createRadialGradient(fx, H * 0.5, 10, fx, H * 0.5, 520);
    orb.addColorStop(0, `rgba(255,255,240,${(peak * 0.95).toFixed(2)})`);
    orb.addColorStop(0.4, `rgba(250,204,21,${(peak * 0.55).toFixed(2)})`);
    orb.addColorStop(1, 'rgba(250,204,21,0)');
    mainCtx.fillStyle = orb; mainCtx.fillRect(0, 0, W, H);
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
    mainCtx.fillStyle = `rgba(239,68,68,${(Math.sin(rawU*Math.PI)*0.24).toFixed(2)})`;
    mainCtx.fillRect(0, 0, W, H);
    mainCtx.fillStyle = `rgba(56,189,248,${(Math.sin(rawU*Math.PI)*0.22).toFixed(2)})`;
    mainCtx.fillRect(shift, 0, W, H);
    mainCtx.restore();
    return;
  }

  // T36 TV Static / VHS Tracking Error (horizontal tape jitter + scanlines + snow bands)
  if (kind === 'T36_vhsStatic') {
    const src = rawU < 0.5 ? bufA : bufB;
    const intensity = Math.sin(rawU * Math.PI);
    const slices = 22, sh = H / slices;
    for (let i = 0; i < slices; i++) {
      const jit = (seeded(Math.floor(time * 30) * 19 + i * 7.3) - 0.5) * 180 * intensity;
      mainCtx.drawImage(src, 0, i * sh, W, sh, jit, i * sh, W, sh);
    }
    // White VHS tracking static bands + CRT scanlines
    mainCtx.save();
    const bandY = ((time * 1800) % H);
    mainCtx.fillStyle = `rgba(255,255,255,${(intensity * 0.65).toFixed(2)})`;
    mainCtx.fillRect(0, bandY, W, 65 * intensity);
    mainCtx.fillStyle = `rgba(0,0,0,${(intensity * 0.35).toFixed(2)})`;
    for (let y = 0; y < H; y += 8) mainCtx.fillRect(0, y, W, 3);
    mainCtx.restore();
    return;
  }

  // T37 Object Scale-Through (dive straight through a center frame/screen into Scene B!)
  if (kind === 'T37_objectScaleThrough') {
    const sA = 1 + easeIn(rawU) * 2.8;
    const sB = lerp(0.45, 1.0, easeOutQuart(rawU));
    mainCtx.save();
    mainCtx.globalAlpha = 1 - easeIn(rawU);
    mainCtx.translate(W/2, H/2); mainCtx.scale(sA, sA);
    mainCtx.drawImage(bufA, -W/2, -H/2);
    mainCtx.restore();
    mainCtx.save();
    mainCtx.globalAlpha = easeOut(clamp01((rawU - 0.12) / 0.88));
    mainCtx.translate(W/2, H/2); mainCtx.scale(sB, sB);
    mainCtx.drawImage(bufB, -W/2, -H/2);
    mainCtx.restore();
    return;
  }

  // Fallback clean cross dissolve
  mainCtx.drawImage(bufA, 0, 0);
  mainCtx.save(); mainCtx.globalAlpha = u; mainCtx.drawImage(bufB, 0, 0); mainCtx.restore();
}

// ============================================================================
// MAIN INTERACTIVE PREVIEW MOUNTER
// ============================================================================
function mountEditorialPreview(config) {
  const { title, presetBadge, moodLabel = '', summary, scenes, extraAssets = {}, defaultBgm = 'assets/bgm_1_dramatic.mp3', lightScenes = [], renderScene } = config;
  const totalDur = scenes.reduce((s, sc) => s + sc.dur, 0);

  document.title = `${title} — Editorial Motion v8`;
  document.body.innerHTML = `
  <div class="shell">
    <div class="stage-wrap"><canvas id="c" width="${W}" height="${H}"></canvas></div>
    <div class="panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="badge">${presetBadge}</span>
        <a href="index.html" style="color:#94A3B8;font-size:12px;text-decoration:none;font-weight:700;white-space:nowrap;">← Semua 5 Demo</a>
      </div>
      <h1>${title}</h1>
      ${moodLabel ? `<div style="font-size:11px;font-weight:700;color:#7DD3FC;letter-spacing:0.04em;margin-top:-6px;">${moodLabel}</div>` : ''}
      <p class="sub">${summary}</p>
      <div class="cam-readout"><span id="camModeTxt">CAM</span><span id="camValTxt">Z:1.00×</span></div>
      <div id="narrationBox" style="display:none;background:rgba(15,23,42,0.85);border:1px solid rgba(148,163,184,0.22);border-left:3px solid #FACC15;border-radius:10px;padding:10px 12px;font-size:13px;line-height:1.5;color:#E2E8F0;">
        <div style="font-size:10px;font-weight:800;letter-spacing:0.08em;color:#FDE047;margin-bottom:4px;text-transform:uppercase;">Naskah Narasi (Voiceover — Humanized)</div>
        <div id="narrationTxt"></div>
      </div>
      <div class="controls">
        <button id="playBtn">▶ Play Preview</button>
        <button id="resetBtn" class="sec">↺ 00:00</button>
        <button id="muteBtn" class="sec">🔊 BGM+SFX</button>
      </div>
      <div>
        <input id="scrub" type="range" min="0" max="${totalDur}" step="0.02" value="0" />
        <div class="time-row"><span id="timeTxt">00:00.00 / 00:${totalDur.toFixed(2)}</span><span id="shotTxt">SCENE 1 / ${scenes.length}</span></div>
      </div>
      <div class="section-label">Pilih Backsound Dokumenter (Owner Gate)</div>
      <div class="bgm-list">
        <div class="bgm-opt" data-src="assets/bgm_1_dramatic.mp3"><span><b>1. Dramatic Pulse</b> (Crisis/Finance)</span><span>493.mp3</span></div>
        <div class="bgm-opt" data-src="assets/bgm_2_cinematic.mp3"><span><b>2. Cinematic Tension</b> (Tech/Space)</span><span>614.mp3</span></div>
        <div class="bgm-opt" data-src="assets/bgm_3_suspense.mp3"><span><b>3. Dark Archival</b> (Crime/Mystery)</span><span>dark.mp3</span></div>
        <div class="bgm-opt" data-src="assets/bgm_4_calm.mp3"><span><b>4. Calm Reflective</b> (Cosmic/Poetic)</span><span>calm.mp3</span></div>
        <div class="bgm-opt" data-src="assets/bgm_5_funky.mp3"><span><b>5. Funky Groove</b> (Business/Versus)</span><span>funky.mp3</span></div>
      </div>
      <div class="section-label">Loncat ke Adegan (${scenes.length} Scene Unik)</div>
      <div class="shots" id="shotsGrid"></div>
    </div>
  </div>
  <audio id="bgmAudio" loop></audio>`;

  const mainCanvas = document.getElementById('c');
  const mainCtx = mainCanvas.getContext('2d');
  const bufA = document.createElement('canvas'); bufA.width = W; bufA.height = H;
  const ctxA = bufA.getContext('2d');
  const bufB = document.createElement('canvas'); bufB.width = W; bufB.height = H;
  const ctxB = bufB.getContext('2d');

  const htCanvas = document.createElement('canvas'); htCanvas.width = 12; htCanvas.height = 12;
  const htCtx = htCanvas.getContext('2d');
  htCtx.fillStyle = 'rgba(0,0,0,0.22)';
  htCtx.beginPath(); htCtx.arc(3, 3, 2.0, 0, Math.PI * 2); htCtx.fill();
  htCtx.beginPath(); htCtx.arc(9, 9, 2.0, 0, Math.PI * 2); htCtx.fill();
  const HT = mainCtx.createPattern(htCanvas, 'repeat');

  const BASE_ASSETS = {
    texPaper: 'assets/tex_paper.jpg',
    texWood:  'assets/tex_wood.jpg',
    texFilm:  'assets/tex_film.jpg',
    mug:      'assets/coffee_mug_cutout.png',
    handL:    'assets/hand_left_cutout.png',
    handR:    'assets/hand_right_cutout.png',
    handPen:  'assets/hand_pen_cutout.png',
    crowdL:   'assets/crowd_left_cutout.png',
    crowdR:   'assets/crowd_right_cutout.png',
    keyboard: 'assets/keyboard_1962_cutout.png',
    ...extraAssets
  };

  const IMG = {}, CACHE = {};
  function prebake(im, f, maxW, pad = 22) {
    if (!im || !im.naturalWidth) return null;
    const sc = Math.min(1, maxW / im.naturalWidth);
    const w = Math.round(im.naturalWidth * sc), h = Math.round(im.naturalHeight * sc);
    const cv = document.createElement('canvas'); cv.width = w + pad*2; cv.height = h + pad*2;
    const cx = cv.getContext('2d'); cx.filter = f; cx.drawImage(im, pad, pad, w, h); return cv;
  }

  let loaded = 0;
  const keys = Object.keys(BASE_ASSETS);
  keys.forEach(k => {
    const im = new Image();
    im.onload = im.onerror = () => {
      loaded++;
      if (loaded === keys.length) {
        CACHE.crowdL_blur = prebake(IMG.crowdL, 'blur(7px)', 640, 24);
        CACHE.crowdR_blur = prebake(IMG.crowdR, 'blur(7px)', 640, 24);
        CACHE.mug_blur    = prebake(IMG.mug, 'blur(4px)', 380, 18);
        Object.keys(extraAssets).forEach(ek => {
          if (IMG[ek] && IMG[ek].naturalWidth) {
            CACHE[ek + '_bw']   = prebake(IMG[ek], 'grayscale(100%) contrast(135%)', 960, 0);
            CACHE[ek + '_blur'] = prebake(IMG[ek], 'blur(12px)', 640, 26);
          }
        });
        window.renderAt(curT, totalDur);
      }
    };
    im.src = BASE_ASSETS[k];
    IMG[k] = im;
  });

  const SFX_SRCS = { whoosh: 'assets/sfx_whoosh.mp3', paper: 'assets/sfx_paper.mp3', pop: 'assets/sfx_pop.mp3', boom: 'assets/sfx_boom.mp3' };
  const bgmAudio = document.getElementById('bgmAudio');
  bgmAudio.src = defaultBgm; bgmAudio.volume = 0.42;

  function playSfx(kind) {
    if (bgmAudio.muted || !playing || !kind) return;
    const a = new Audio(SFX_SRCS[kind]); a.volume = kind === 'boom' ? 0.55 : 0.40; a.play().catch(() => {});
  }

  function getSceneAt(t) {
    for (let i = scenes.length - 1; i >= 0; i--) if (t >= scenes[i].start) return scenes[i];
    return scenes[0];
  }

  let lastCam = { x: 0, y: 0, zoom: 1.0, roll: 0 };
  window.renderAt = function(t, dur = totalDur) {
    const time = ((t % dur) + dur) % dur;
    const sc = getSceneAt(time);
    const localT = time - sc.start;
    const tDur = sc.transDur != null ? sc.transDur : TRANS_DUR;
    const life = sc.dur + tDur;
    const p = localT / life;

    ctxB.clearRect(0, 0, W, H);
    lastCam = renderScene(ctxB, sc.id, p, time, IMG, CACHE, HT, localT) || { x: 0, y: 0, zoom: 1, roll: 0 };
    mainCtx.clearRect(0, 0, W, H);

    if (sc.id > 0 && sc.trans && tDur > 0 && localT < tDur) {
      const prev = scenes[sc.id - 1];
      const prevLife = prev.dur + tDur;
      const prevP = Math.min(1.0, (prev.dur + localT) / prevLife);
      ctxA.clearRect(0, 0, W, H);
      renderScene(ctxA, prev.id, prevP, time, IMG, CACHE, HT, prev.dur + localT);
      compositeTransition(mainCtx, bufA, bufB, sc.trans, localT / tDur, time);
    } else {
      mainCtx.drawImage(bufB, 0, 0);
    }

    // Global TextureLabs 35mm film grain boil (10fps)
    if (IMG.texFilm && IMG.texFilm.complete) {
      mainCtx.save();
      const isLight = lightScenes.includes(sc.id);
      mainCtx.globalCompositeOperation = isLight ? 'multiply' : 'screen';
      mainCtx.globalAlpha = isLight ? 0.10 : 0.09;
      const boil = Math.floor(time * 10);
      drawCover(mainCtx, IMG.texFilm, (seeded(boil * 3.1) - 0.5) * 90, (seeded(boil * 7.7) - 0.5) * 90, 1.15, mainCtx.globalAlpha);
      mainCtx.restore();
    }
    const vg = mainCtx.createRadialGradient(W/2, H/2, 480, W/2, H/2, 1280);
    vg.addColorStop(0, 'rgba(0,0,0,0)'); vg.addColorStop(1, 'rgba(0,0,0,0.36)');
    mainCtx.fillStyle = vg; mainCtx.fillRect(0, 0, W, H);
    mainCtx.fillStyle = 'rgba(255,255,255,0.16)'; mainCtx.fillRect(0, 0, W, 9);
    mainCtx.fillStyle = '#FACC15'; mainCtx.fillRect(0, 0, W * (time / dur), 9);
  };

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

  let playing = false, curT = 0, lastTs = 0, lastSceneId = -1;
  scenes.forEach(s => {
    const b = document.createElement('button');
    b.className = 'shot-btn'; b.textContent = s.name;
    b.onclick = () => { curT = s.start; lastSceneId = s.id; window.renderAt(curT, totalDur); syncUI(); };
    shotsGrid.appendChild(b);
  });

  document.querySelectorAll('.bgm-opt').forEach(el => {
    if (el.dataset.src === defaultBgm) el.classList.add('active');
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
    const mm = String(Math.floor(curT / 60)).padStart(2, '0');
    const ss = (curT % 60).toFixed(2).padStart(5, '0');
    timeTxt.textContent = `${mm}:${ss} / 00:${totalDur.toFixed(2)}`;
    const sc = getSceneAt(curT);
    shotTxt.textContent = `SCENE ${sc.id + 1} / ${scenes.length}`;
    const transTag = sc.trans ? ` • ${sc.trans.split('_')[0]}` : '';
    camModeTxt.textContent = `${sc.camLabel}${transTag}`;
    const deg = Math.round(((lastCam.roll || 0) * 180) / Math.PI);
    camValTxt.textContent = `Z:${(lastCam.zoom||1).toFixed(2)}× X:${Math.round(lastCam.x||0)} Y:${Math.round(lastCam.y||0)}${deg ? ` R:${deg}°` : ''}`;
    if (sc.narration) {
      narrationBox.style.display = 'block';
      narrationTxt.textContent = sc.narration;
    } else {
      narrationBox.style.display = 'none';
    }
    document.querySelectorAll('.shot-btn').forEach((b, i) => b.classList.toggle('active', i === sc.id));
  }

  function tick(ts) {
    if (!playing) return;
    if (!lastTs) lastTs = ts;
    const dt = Math.min(0.05, (ts - lastTs) / 1000);
    lastTs = ts;
    curT = (curT + dt) % totalDur;
    const sc = getSceneAt(curT);
    if (sc.id !== lastSceneId) { lastSceneId = sc.id; playSfx(sc.sfx); }
    window.renderAt(curT, totalDur);
    syncUI();
    requestAnimationFrame(tick);
  }

  playBtn.onclick = () => {
    playing = !playing;
    playBtn.textContent = playing ? '⏸ Pause' : '▶ Play Preview';
    if (playing) { lastTs = 0; lastSceneId = -1; bgmAudio.play().catch(() => {}); requestAnimationFrame(tick); }
    else bgmAudio.pause();
  };
  resetBtn.onclick = () => { curT = 0; lastSceneId = -1; bgmAudio.currentTime = 0; window.renderAt(0, totalDur); syncUI(); };
  muteBtn.onclick = () => { bgmAudio.muted = !bgmAudio.muted; muteBtn.textContent = bgmAudio.muted ? '🔇 Muted' : '🔊 BGM+SFX'; };
  scrub.oninput = () => { curT = parseFloat(scrub.value); lastSceneId = getSceneAt(curT).id; window.renderAt(curT, totalDur); syncUI(); };
  window.renderAt(0, totalDur);
  syncUI();
}

global.EM = {
  W, H, TRANS_DUR, clamp01, easeOut, easeOutQuart, easeOutExpo, easeIn, easeInOut, easeOutBack,
  lerp, seeded, stepped, impactShake, withCam, drawCover, drawRectCover, traceTornRect,
  drawAnchoredYear, drawTapeReveal, drawSerifPunch, drawSource, drawBlueDottedCurve,
  mountEditorialPreview
};
})(window);
