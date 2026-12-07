(function initRealPlanetarium() {
  const canvas = document.getElementById("starfieldCanvas");
  const moonWrap = document.getElementById("realMoonWrap");
  if (!canvas) return;
  const ctx = canvas.getContext("2d"), D2R = Math.PI / 180;

  const CAT = [
    // Большая Медведица (0..6)
    {ra:11.062,dec:61.751,m:1.79,c:"#fef08a"},{ra:11.031,dec:56.382,m:2.37,c:"#e0f2fe"},{ra:11.897,dec:53.695,m:2.44,c:"#e0f2fe"},{ra:12.257,dec:57.033,m:3.31,c:"#fff"},{ra:12.900,dec:55.960,m:1.77,c:"#fff"},{ra:13.399,dec:54.925,m:2.23,c:"#bae6fd"},{ra:13.792,dec:49.313,m:1.86,c:"#bae6fd"},
    // Малая Медведица (7..13, 7 = Полярная)
    {ra:2.530,dec:89.264,m:1.98,c:"#fef9c3"},{ra:17.537,dec:86.586,m:4.35,c:"#fff"},{ra:16.766,dec:82.037,m:4.23,c:"#e0f2fe"},{ra:15.734,dec:77.794,m:4.32,c:"#fff"},{ra:14.845,dec:74.156,m:2.08,c:"#fed7aa"},{ra:15.345,dec:71.834,m:3.05,c:"#e0f2fe"},{ra:16.292,dec:75.755,m:4.95,c:"#fff"},
    // Кассиопея (14..18)
    {ra:0.153,dec:59.150,m:2.27,c:"#e0f2fe"},{ra:0.675,dec:56.537,m:2.23,c:"#fde047"},{ra:0.945,dec:60.717,m:2.47,c:"#bae6fd"},{ra:1.430,dec:60.235,m:2.68,c:"#fff"},{ra:1.907,dec:63.670,m:3.37,c:"#e0f2fe"},
    // Орион (19..25)
    {ra:5.919,dec:7.407,m:0.42,c:"#fdba74"},{ra:5.419,dec:6.350,m:1.64,c:"#bae6fd"},{ra:5.679,dec:-1.943,m:1.77,c:"#bae6fd"},{ra:5.603,dec:-1.202,m:1.69,c:"#e0f2fe"},{ra:5.533,dec:-0.299,m:2.23,c:"#bae6fd"},{ra:5.796,dec:-9.670,m:2.09,c:"#bae6fd"},{ra:5.242,dec:-8.202,m:0.13,c:"#7dd3fc"},
    // Лебедь (26..33)
    {ra:20.691,dec:45.280,m:1.25,c:"#fff"},{ra:20.370,dec:40.257,m:2.20,c:"#fef08a"},{ra:19.938,dec:35.083,m:3.89,c:"#fed7aa"},{ra:19.512,dec:27.960,m:3.08,c:"#fde047"},{ra:20.770,dec:33.970,m:2.46,c:"#fed7aa"},{ra:21.216,dec:30.227,m:3.20,c:"#fef08a"},{ra:19.750,dec:45.131,m:2.87,c:"#e0f2fe"},{ra:19.495,dec:51.730,m:3.79,c:"#e0f2fe"},
    // Цефей (34..38)
    {ra:21.310,dec:62.586,m:2.44,c:"#fff"},{ra:21.478,dec:70.561,m:3.23,c:"#bae6fd"},{ra:23.656,dec:77.632,m:3.21,c:"#fed7aa"},{ra:22.181,dec:58.201,m:3.35,c:"#fdba74"},{ra:22.828,dec:66.200,m:3.52,c:"#fef08a"},
    // Навигационные (39..43)
    {ra:6.752,dec:-16.716,m:-1.46,c:"#e0f2fe"},{ra:18.616,dec:38.784,m:0.03,c:"#bae6fd"},{ra:5.278,dec:45.998,m:0.08,c:"#fef08a"},{ra:14.261,dec:19.182,m:-0.05,c:"#fdba74"},{ra:4.599,dec:16.509,m:0.86,c:"#fb923c"},
    // Южный Крест, Центавр, Канопус, Ахернар, Сигма Октанта (44..52)
    {ra:12.443,dec:-63.099,m:0.77,c:"#bae6fd"},{ra:12.795,dec:-59.689,m:1.25,c:"#e0f2fe"},{ra:12.519,dec:-57.113,m:1.63,c:"#fdba74"},{ra:12.252,dec:-58.749,m:2.79,c:"#bae6fd"},
    {ra:14.660,dec:-60.834,m:-0.01,c:"#fef08a"},{ra:14.064,dec:-60.373,m:0.61,c:"#bae6fd"},{ra:6.399,dec:-52.696,m:-0.74,c:"#fff"},{ra:1.629,dec:-57.237,m:0.46,c:"#bae6fd"},{ra:21.146,dec:-88.956,m:5.47,c:"#e2e8f0"}
  ];
  const LINES = [
    [0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[3,0],[7,8],[8,9],[9,10],[10,11],[11,12],[12,13],[13,10],
    [14,15],[15,16],[16,17],[17,18],[19,20],[19,21],[20,23],[21,22],[22,23],[21,24],[23,25],[24,25],
    [26,27],[27,28],[28,29],[27,30],[30,31],[27,32],[32,33],[34,35],[35,36],[36,38],[38,37],[37,34],[35,38],
    [44,46],[45,47],[48,49]
  ];

  let bg = [], skyOnly = false, timeWarp = 1, lastActiveWarp = 3600, simAnchorReal = Date.now(), simAnchorVirt = Date.now(), lastMoonStep = 0;
  // viewDec: экваториальное склонение центра обзора от +90° (Северный полюс) до -90° (Южный полюс), старт = +45° (видны и Полярная, и Экватор)
  let viewDec = 45, skyZoom = 1.0, dragY = null;

  const getAstroNow = () => new Date(simAnchorVirt + (Date.now() - simAnchorReal) * timeWarp);
  const setWarp = (w) => {
    simAnchorVirt = getAstroNow().getTime(); simAnchorReal = Date.now(); timeWarp = w;
    if (w > 0) lastActiveWarp = w;
    if (w === 1) simAnchorVirt = simAnchorReal;
    const wb = document.getElementById("btnSkyWarp");
    if (wb) wb.innerHTML = w === 0 ? "⏸ Пауза (Space)" : (w === 1 ? "⏩ Демо: 1× (Реал)" : (w === 600 ? "⏩ Демо: 600× (10м/с)" : (w === 3600 ? "⏩ Демо: 3600× (1ч/с)" : "⏩ Демо: 14400× (4ч/с)")));
    updateMoon();
  };

  window.addEventListener("wheel", (e) => {
    if (!skyOnly) return;
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    skyZoom = Math.max(0.45, Math.min(3.2, +(skyZoom * factor).toFixed(2)));
    updateMoon();
  }, { passive: true });

  window.addEventListener("pointerdown", (e) => { if (skyOnly && e.target.tagName !== "BUTTON") dragY = e.clientY; });
  window.addEventListener("pointermove", (e) => {
    if (dragY === null) return;
    viewDec = Math.max(-90, Math.min(90, viewDec + (e.clientY - dragY) * 0.25));
    dragY = e.clientY; updateMoon();
  });
  window.addEventListener("pointerup", () => { dragY = null; });

  const appRoot = document.querySelector(".wrap") || document.querySelector(".container");
  if (appRoot) {
    appRoot.style.transition = "opacity 0.35s ease, transform 0.35s ease";
    const skyBar = document.createElement("div");
    skyBar.id = "skyControlBar";
    skyBar.style.cssText = "position:fixed !important; right:18px !important; bottom:18px !important; left:auto !important; top:auto !important; transform:none !important; z-index:2147483647 !important; display:flex; align-items:center; gap:8px; opacity:0; pointer-events:none; transition:opacity 0.3s ease; user-select:none;";
    const btnStyle = "width:auto !important; min-width:0 !important; padding:8px 13px; border-radius:10px; background:rgba(15,23,42,0.85); border:1px solid rgba(148,163,184,0.38); color:#e2e8f0; font-size:12px; font-weight:600; cursor:pointer; backdrop-filter:blur(6px); display:inline-flex; align-items:center; gap:6px;";
    const wb = document.createElement("button"); wb.id = "btnSkyWarp"; wb.innerHTML = "⏩ Демо: 1× (Реал)"; wb.style.cssText = btnStyle;
    const rb = document.createElement("button"); rb.id = "btnRestoreUi"; rb.innerHTML = "🔭 Показать интерфейс <span style='opacity:0.75;font-size:11px;'>(Alt+H)</span>"; rb.style.cssText = btnStyle;
    const hudEl = document.createElement("div"); hudEl.id = "skyAstroHud"; hudEl.style.cssText = "padding:8px 12px; border-radius:10px; background:rgba(15,23,42,0.82); border:1px solid rgba(148,163,184,0.28); color:#cbd5e1; font-size:12px; font-family:monospace; backdrop-filter:blur(6px);";
    skyBar.appendChild(hudEl); skyBar.appendChild(wb); skyBar.appendChild(rb);
    document.documentElement.appendChild(skyBar);

    const toggleSky = (st) => {
      skyOnly = typeof st === "boolean" ? st : !skyOnly;
      appRoot.style.opacity = skyOnly ? "0" : "1"; appRoot.style.transform = skyOnly ? "scale(0.97)" : "scale(1)"; appRoot.style.pointerEvents = skyOnly ? "none" : "auto";
      skyBar.style.opacity = skyOnly ? "1" : "0"; skyBar.style.pointerEvents = skyOnly ? "auto" : "none";
      if (!skyOnly && timeWarp !== 1) setWarp(1);
    };
    wb.addEventListener("click", () => setWarp(timeWarp <= 1 ? 600 : (timeWarp === 600 ? 3600 : (timeWarp === 3600 ? 14400 : 1))));
    rb.addEventListener("click", () => toggleSky(false));
    document.addEventListener("keydown", (e) => {
      if (e.altKey && e.code === "KeyH") { e.preventDefault(); toggleSky(); }
      else if (e.key === "Escape" && skyOnly) toggleSky(false);
      else if (skyOnly && e.code === "Space") { e.preventDefault(); setWarp(timeWarp === 0 ? lastActiveWarp : 0); }
      else if (skyOnly && e.key === "ArrowUp") { e.preventDefault(); viewDec = Math.min(90, Math.round(viewDec / 5) * 5 + 5); updateMoon(); }
      else if (skyOnly && e.key === "ArrowDown") { e.preventDefault(); viewDec = Math.max(-90, Math.round(viewDec / 5) * 5 - 5); updateMoon(); }
      else if (skyOnly && (e.key === "+" || e.key === "=")) { e.preventDefault(); skyZoom = Math.min(3.2, +(skyZoom * 1.15).toFixed(2)); updateMoon(); }
      else if (skyOnly && (e.key === "-" || e.key === "_")) { e.preventDefault(); skyZoom = Math.max(0.45, +(skyZoom * 0.87).toFixed(2)); updateMoon(); }
    });
    document.addEventListener("dblclick", (e) => { if (e.target === document.body || e.target.classList.contains("space-backdrop") || e.target.id === "starfieldCanvas") toggleSky(); });
  }
  function buildBg() {
    canvas.width = window.innerWidth; canvas.height = window.innerHeight;
    if (bg.length) return;
    const pal = ["#fff","#e0f2fe","#bae6fd","#fef08a","#ddd6fe","#fed7aa"];
    bg = Array.from({ length: 1400 }, () => ({
      ra: Math.random() * 24, dec: Math.asin(2 * Math.random() - 1) / D2R,
      r: Math.random() < 0.88 ? 0.45 + Math.random() * 0.55 : 1.05 + Math.random() * 0.45,
      a: 0.22 + Math.random() * 0.48, sp: 0.008 + Math.random() * 0.02, ph: Math.random() * 6.283,
      c: pal[Math.floor(Math.random() * pal.length)]
    }));
  }

  function getGMST(dt) {
    const jd = dt.getTime() / 86400000 + 2440587.5;
    return (((18.697374558 + 24.06570982441908 * (jd - 2451545.0))) % 24 + 24) % 24;
  }

  // Чистая небесная сфера: привязка к Полярной звезде (+90°), Небесному экватору (0°) и Южному полюсу (-90°)
  function proj(ra, decDeg, gmst, w, h) {
    const ha = (gmst - ra) * 15 * D2R;
    const dec = decDeg * D2R;
    const cosDec = Math.cos(dec);

    const x0 = cosDec * Math.cos(ha);
    const y0 = cosDec * Math.sin(ha);
    const z0 = Math.sin(dec);

    const phi = viewDec * D2R;
    const cp = Math.cos(phi), sp = Math.sin(phi);

    // Взгляд ИЗНУТРИ небесной сферы (наблюдатель в центре, смотрит на купол неба)
    const forward = x0 * cp + z0 * sp;
    const right = y0;
    const up = -x0 * sp + z0 * cp;

    if (forward <= 0.05) return { x: -9999, y: -9999, right, up, vis: false };

    const scale = (Math.max(w, h) * 0.65 * skyZoom) / (1 + forward);
    const x = w * 0.50 + right * scale;
    const y = h * 0.50 - up * scale;

    return { x, y, right, up, vis: x > -120 && x < w + 120 && y > -120 && y < h + 120 };
  }

  function render(ts) {
    const w = canvas.width, h = canvas.height; ctx.clearRect(0, 0, w, h);
    const astroNow = getAstroNow(), gmst = getGMST(astroNow);
    for (const st of bg) {
      const sp = proj(st.ra, st.dec, gmst, w, h);
      if (!sp.vis) continue;
      ctx.globalAlpha = st.a * (0.6 + 0.4 * Math.sin(ts * 0.0014 * (st.sp * 60) + st.ph));
      ctx.fillStyle = st.c; ctx.beginPath(); ctx.arc(sp.x, sp.y, st.r, 0, 6.283); ctx.fill();
    }
    const pts = CAT.map(s => ({ ...proj(s.ra, s.dec, gmst, w, h), m: s.m, r: Math.max(0.85, 2.35 - s.m * 0.34), a: Math.min(1, Math.max(0.32, 0.96 - s.m * 0.13)), c: s.c }));
    ctx.globalAlpha = 0.14; ctx.strokeStyle = "#7dd3fc"; ctx.lineWidth = 1; ctx.beginPath();
    for (const [a,b] of LINES) if (pts[a].vis && pts[b].vis) { ctx.moveTo(pts[a].x, pts[a].y); ctx.lineTo(pts[b].x, pts[b].y); }
    ctx.stroke();
    for (const p of pts) if (p.vis) {
      ctx.globalAlpha = p.a; ctx.fillStyle = p.c; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.283); ctx.fill();
      if (p.m < 2.6) { ctx.globalAlpha = p.a * 0.22; ctx.beginPath(); ctx.arc(p.x, p.y, p.r * (p.m < 1.0 ? 3.4 : 2.5), 0, 6.283); ctx.fill(); }
    }
    if (timeWarp > 0 && ts - lastMoonStep > 16) { lastMoonStep = ts; updateMoon(); }
    ctx.globalAlpha = 1; requestAnimationFrame(render);
  }

  function updateMoon() {
    if (!moonWrap) return;
    const now = getAstroNow(), jd = now.getTime() / 86400000 + 2440587.5, d = jd - 2451545.0, T = d / 36525.0;
    const L = (218.316 + 13.176396 * d) * D2R, M = (134.963 + 13.064993 * d) * D2R, F = (93.272095 + 483202.0175233 * T - 0.0036539 * T * T) * D2R;
    const lon = L + 6.289 * D2R * Math.sin(M), lat = 5.128 * D2R * Math.sin(F), eps = 23.439 * D2R;
    const raM = Math.atan2(Math.sin(lon) * Math.cos(eps) - Math.tan(lat) * Math.sin(eps), Math.cos(lon));
    const decM = Math.asin(Math.sin(lat) * Math.cos(eps) + Math.cos(lat) * Math.sin(eps) * Math.sin(lon));
    const gmst = getGMST(now), w = window.innerWidth, h = window.innerHeight;
    const mPt = proj((((raM / D2R) / 15) % 24 + 24) % 24, decM / D2R, gmst, w, h);

    moonWrap.style.transition = "none";
    if (mPt.vis) { moonWrap.style.left = mPt.x.toFixed(1) + "px"; moonWrap.style.top = mPt.y.toFixed(1) + "px"; moonWrap.style.opacity = "1"; }
    else { moonWrap.style.opacity = "0"; }

    const D0 = (297.8501921 + 445267.1114034 * T - 0.0018819 * T * T) * D2R;
    const Ms = (357.5291092 + 35999.0502909 * T - 0.0001536 * T * T) * D2R;
    const Mm = (134.9633964 + 477198.8675055 * T + 0.0087414 * T * T) * D2R;
    const Dtrue = D0 + (6.288774 * Math.sin(Mm) + 1.274027 * Math.sin(2 * D0 - Mm) + 0.658314 * Math.sin(2 * D0) + 0.213618 * Math.sin(2 * Mm) - 1.851160 * Math.sin(Ms)) * D2R;
    const lonS = ((280.46646 + 36000.76983 * T) * D2R) + (1.914602 * Math.sin(Ms) + 0.019993 * Math.sin(2 * Ms)) * D2R;
    const k = Math.cos(lon - lonS);
    const raS = Math.atan2(Math.cos(eps) * Math.sin(lonS), Math.cos(lonS)), decS = Math.asin(Math.sin(eps) * Math.sin(lonS));
    const sPt = proj((((raS / D2R) / 15) % 24 + 24) % 24, decS / D2R, gmst, w, h);
    const sunLimbRot = Math.atan2(-(sPt.up - mPt.up), sPt.right - mPt.right);

    const hud = document.getElementById("skyAstroHud");
    if (hud) {
      const deg = Math.round(viewDec);
      const posLabel = deg === 90 ? "Сев. полюс (+90°)" : (deg === -90 ? "Южн. полюс (-90°)" : (deg === 0 ? "Небесный экватор (0°)" : (deg > 0 ? `Сев. полушарие (+${deg}°)` : `Южн. полушарие (${deg}°)`)));
      const dtStr = now.toLocaleString("ru-RU", { day:"2-digit", month:"2-digit", year:"numeric", hour:"2-digit", minute:"2-digit" });
      hud.textContent = `🧭 ${posLabel} • 🔍 ${skyZoom.toFixed(1)}× • 🕒 ${dtStr} • 🌓 ${Math.round(((1 - k) / 2) * 100)}%`;
    }

    const phCan = document.getElementById("realMoonPhaseCanvas"), moonImg = document.getElementById("realMoonImg");
    if (phCan && moonImg) {
      const drawUnifiedMoon = () => {
        const pctx = phCan.getContext("2d"), W = phCan.width, H = phCan.height, R = W / 2 - 2.5;
        pctx.clearRect(0, 0, W, H); pctx.save(); pctx.beginPath(); pctx.arc(W/2, H/2, R, 0, Math.PI * 2); pctx.clip();
        pctx.filter = "contrast(1.12) brightness(1.06)"; pctx.drawImage(moonImg, -W * 0.08, -H * 0.08, W * 1.16, H * 1.16); pctx.filter = "none";
        const off = document.createElement("canvas"); off.width = W; off.height = H; const octx = off.getContext("2d");
        octx.translate(W / 2, H / 2); octx.rotate(sunLimbRot); octx.translate(-W / 2, -H / 2);
        octx.filter = "blur(6.5px)"; octx.fillStyle = "rgba(2, 5, 13, 0.96)";
        octx.beginPath(); octx.arc(W/2, H/2, R + 12, Math.PI / 2, -Math.PI / 2, false);
        octx.ellipse(W/2, H/2, Math.abs(k) * R, R + 12, 0, -Math.PI / 2, Math.PI / 2, k < 0);
        octx.closePath(); octx.fill(); pctx.drawImage(off, 0, 0);
        pctx.restore();
      };
      if (moonImg.complete) drawUnifiedMoon(); else moonImg.onload = drawUnifiedMoon;
      moonWrap.style.boxShadow = "none"; moonWrap.style.filter = "none";
    }

    let sunWrap = document.getElementById("realSunWrap");
    if (!sunWrap) {
      sunWrap = document.createElement("div"); sunWrap.id = "realSunWrap";
      sunWrap.style.cssText = "position:absolute; width:11vmin; height:11vmin; min-width:84px; min-height:84px; max-width:136px; max-height:136px; transform:translate(-50%,-50%); pointer-events:none;";
      const sc = document.createElement("canvas"); sc.width = 160; sc.height = 160; sc.style.cssText = "width:100%; height:100%; display:block;";
      sunWrap.appendChild(sc); moonWrap.parentNode.insertBefore(sunWrap, moonWrap);
    }
    const sc = sunWrap.firstChild, sctx = sc.getContext("2d");
    sctx.clearRect(0, 0, 160, 160);
    const g = sctx.createRadialGradient(80, 80, 34, 80, 80, 79);
    g.addColorStop(0.0, "rgba(255, 220, 130, 0.88)"); g.addColorStop(0.45, "rgba(251, 146, 60, 0.36)"); g.addColorStop(1.0, "rgba(245, 158, 11, 0)");
    sctx.fillStyle = g; sctx.fillRect(0, 0, 160, 160);
    sctx.save(); sctx.beginPath(); sctx.arc(80, 80, 44, 0, Math.PI * 2); sctx.clip();
    sctx.fillStyle = "#fde047"; sctx.fillRect(32, 32, 96, 96);
    const dNew = Math.abs(((Dtrue / D2R + 180) % 360) - 180), bDeg = Math.abs(lat / D2R);
    if (dNew < 1.5 && bDeg < 1.0) {
      const shiftX = (((Dtrue / D2R + 180) % 360) - 180) * 28, shiftY = (lat / D2R) * 42;
      sctx.fillStyle = "#02050d"; sctx.beginPath(); sctx.arc(80 + shiftX, 80 + shiftY, 43.5, 0, Math.PI * 2); sctx.fill();
    }
    sctx.restore();

    sunWrap.style.transition = "none";
    if (sPt.vis) { sunWrap.style.display = "block"; sunWrap.style.left = sPt.x.toFixed(1) + "px"; sunWrap.style.top = sPt.y.toFixed(1) + "px"; }
    else { sunWrap.style.display = "none"; }
  }
  window.addEventListener("resize", buildBg);
  buildBg(); requestAnimationFrame(render); updateMoon(); setInterval(updateMoon, 15000);
})();
