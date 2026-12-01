// La nebulosa de Nebulous: esfera de particulas (capa exterior, anillos inclinados y nucleo) dibujada en
// un canvas. Gira despacio en reposo, se expande con tu voz, se arremolina mientras piensa y late con la
// voz del asistente. La usan el centro de mando y el panel.
//
//   const neb = crearNebulosa(canvas);
//   neb.modo("listo" | "grabando" | "pensando" | "hablando");
//   neb.nivel(0..1);          // volumen de la voz (expande la esfera)
//   neb.tinte([r, g, b]);     // color de las particulas (por defecto ambar); null = volver al ambar
"use strict";
window.crearNebulosa = function crearNebulosa(lienzo, opciones = {}) {
  const c = lienzo.getContext("2d");
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const escala = opciones.escala || 0.33;   // radio de la esfera respecto al lienzo
  let W = 0, H = 0, R = 0, dpr = 1;
  function medir() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    const r = lienzo.getBoundingClientRect();
    W = lienzo.width = Math.max(1, Math.round(r.width * dpr));
    H = lienzo.height = Math.max(1, Math.round(r.height * dpr));
    R = Math.min(W, H) * escala;
  }
  const rnd = (a, b) => a + Math.random() * (b - a);
  const P = [];
  for (let i = 0; i < 900; i++) {                       // capa exterior
    const u = rnd(-1, 1), t = rnd(0, Math.PI * 2), s = Math.sqrt(1 - u * u);
    P.push({ x: s * Math.cos(t), y: u, z: s * Math.sin(t), r: rnd(0.86, 1.06), tam: rnd(0.6, 1.7), h: rnd(28, 44), f: rnd(0, 6.28) });
  }
  [[0.35, 0.2], [-0.55, 1.3], [1.1, 2.4]].forEach(([inc, rot]) => {   // anillos con huecos
    for (let i = 0; i < 260; i++) {
      const a = rnd(0, Math.PI * 2);
      if (Math.sin(a * 3 + rot) > 0.55) continue;
      const x = Math.cos(a), y = 0, z = Math.sin(a);
      const y2 = y * Math.cos(inc) - z * Math.sin(inc), z2 = y * Math.sin(inc) + z * Math.cos(inc);
      const x3 = x * Math.cos(rot) - z2 * Math.sin(rot), z3 = x * Math.sin(rot) + z2 * Math.cos(rot);
      P.push({ x: x3, y: y2, z: z3, r: rnd(0.62, 0.74), tam: rnd(0.8, 2.0), h: rnd(32, 48), f: rnd(0, 6.28) });
    }
  });
  for (let i = 0; i < 220; i++) {                       // nucleo denso
    const u = rnd(-1, 1), t = rnd(0, Math.PI * 2), s = Math.sqrt(1 - u * u), k = Math.pow(Math.random(), 1.8);
    P.push({ x: s * Math.cos(t), y: u, z: s * Math.sin(t), r: 0.05 + k * 0.3, tam: rnd(0.8, 2.2), h: rnd(38, 52), f: rnd(0, 6.28), nucleo: 1 });
  }
  P.forEach((p) => { p.estela = !p.nucleo && p.r < 0.8; p.tipo = p.nucleo ? 2 : p.h > 40 ? 1 : 0; });

  // Destellos pre-renderizados (mucho mas baratos que shadowBlur por particula).
  function destello(r, g, b) {
    const s = document.createElement("canvas"); s.width = s.height = 32;
    const x = s.getContext("2d"), gr = x.createRadialGradient(16, 16, 0, 16, 16, 16);
    gr.addColorStop(0, `rgba(${Math.min(255, r + 40)},${Math.min(255, g + 60)},${Math.min(255, b + 90)},1)`);
    gr.addColorStop(0.22, `rgba(${r},${g},${b},.85)`);
    gr.addColorStop(0.55, `rgba(${r},${Math.round(g * .6)},${Math.round(b * .4)},.22)`);
    gr.addColorStop(1, "rgba(0,0,0,0)");
    x.fillStyle = gr; x.fillRect(0, 0, 32, 32); return s;
  }
  const AMBAR = [255, 150, 40];
  let SPR = [], tono = AMBAR, halo1 = "255,205,130", halo2 = "240,140,45", trazo = "255,170,70";
  const aclarar = (rgb, k) => rgb.map((v) => Math.round(v + (255 - v) * k));
  function pintar(rgb) {
    tono = rgb;
    const [a, b, d] = [rgb, aclarar(rgb, 0.25), aclarar(rgb, 0.55)];
    SPR = [destello(...a), destello(...b), destello(...d)];
    halo1 = aclarar(rgb, 0.55).join(","); halo2 = rgb.join(","); trazo = aclarar(rgb, 0.15).join(",");
  }
  pintar(AMBAR);

  const MODOS = {   // velocidad de giro, brillo base, turbulencia
    listo: { giro: 0.0022, brillo: 0.55, turb: 0.010 },
    grabando: { giro: 0.0040, brillo: 0.75, turb: 0.020 },
    pensando: { giro: 0.0140, brillo: 0.65, turb: 0.060 },
    hablando: { giro: 0.0050, brillo: 0.80, turb: 0.025 },
  };
  let modo = MODOS.listo, nivel = 0, objetivo = 0, ang = 0.6, t = 0;

  function cuadro() {
    t += 1; ang += modo.giro + nivel * 0.01;
    nivel += (objetivo - nivel) * 0.18;
    const exp = 1 + nivel * 0.28, brillo = Math.min(1.25, modo.brillo + nivel * 0.7);
    const cx = W / 2, cy = H / 2, ca = Math.cos(ang), sa = Math.sin(ang), inc = 0.32 + Math.sin(t * 0.004) * 0.06;
    const ci = Math.cos(inc), si = Math.sin(inc);
    c.clearRect(0, 0, W, H);
    c.globalCompositeOperation = "lighter";
    const halo = c.createRadialGradient(cx, cy, 0, cx, cy, R * (0.55 + nivel * 0.35));
    halo.addColorStop(0, `rgba(${halo1},${0.55 * brillo})`);
    halo.addColorStop(0.35, `rgba(${halo2},${0.22 * brillo})`);
    halo.addColorStop(1, "rgba(0,0,0,0)");
    c.fillStyle = halo; c.fillRect(0, 0, W, H);
    for (const p of P) {
      const tb = 1 + Math.sin(t * 0.03 + p.f) * modo.turb * (p.nucleo ? 3 : 1);
      const rr = p.r * tb * (p.nucleo ? 1 + nivel * 0.6 : exp);
      const x = p.x * rr, y = p.y * rr, z = p.z * rr;
      const x1 = x * ca - z * sa, z1 = x * sa + z * ca;          // giro horizontal
      const y2 = y * ci - z1 * si, z2 = y * si + z1 * ci;        // inclinacion
      const persp = 1 / (1.9 - z2 * 0.55);
      const px = cx + x1 * R * persp * 1.9, py = cy + y2 * R * persp * 1.9;
      const prof = 0.25 + (z2 + 1) * 0.45;                       // lo de atras, mas tenue
      const a = Math.min(1, prof * brillo * (p.nucleo ? 0.85 : 0.7));
      if (p.estela && p.px !== undefined) {                      // trazo desde la posicion anterior
        c.strokeStyle = `rgba(${trazo},${a * 0.55})`;
        c.lineWidth = 1.1 * dpr;
        c.beginPath(); c.moveTo(p.px, p.py); c.lineTo(px, py); c.stroke();
      }
      p.px = px; p.py = py;
      const tam = p.tam * dpr * (2.6 + prof * 2.4) * (p.nucleo ? 1.2 : 1);
      c.globalAlpha = a;
      c.drawImage(SPR[p.tipo], px - tam / 2, py - tam / 2, tam, tam);
      c.globalAlpha = 1;
    }
    c.globalCompositeOperation = "source-over";
    if (!quieto) requestAnimationFrame(cuadro);
  }
  medir(); cuadro();
  window.addEventListener("resize", () => { medir(); if (quieto) cuadro(); });
  return {
    modo(m) { modo = MODOS[m] || MODOS.listo; if (quieto) cuadro(); },
    nivel(v) { objetivo = Math.max(0, Math.min(1, v)); if (quieto) cuadro(); },
    tinte(rgb) { pintar(rgb || AMBAR); P.forEach((p) => { delete p.px; }); if (quieto) cuadro(); },
    get color() { return tono; },
  };
};
