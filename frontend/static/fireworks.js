/* J.L. FinCore - fireworks for the Diwali Special theme.
   Runs only when the theme and its animations are on and the page is visible.
   Between bursts no animation frames are requested at all. */
(function () {
  "use strict";

  const root = document.documentElement;
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const COLOURS = ["255, 206, 112", "255, 150, 48", "190, 136, 255", "255, 244, 222"];   // gold, saffron, purple, warm white
  const FRAME_MS = 28;
  const MAX_SPARKS = 340;
  const GRAVITY = 46;

  let canvas = null, context = null, sprites = [];
  let width = 0, height = 0, density = 1;
  let rockets = [], sparks = [], lights = [];
  let frame = 0, launchTimer = 0, lastFrame = 0, launches = 0, running = false;

  const random = (low, high) => low + Math.random() * (high - low);
  const pick = (list) => list[Math.floor(Math.random() * list.length)];

  function makeSprite(colour) {
    const sprite = document.createElement("canvas");
    sprite.width = sprite.height = 32;
    const paint = sprite.getContext("2d");
    const glow = paint.createRadialGradient(16, 16, 0, 16, 16, 16);
    glow.addColorStop(0, "rgba(255, 255, 255, 1)");
    glow.addColorStop(0.18, `rgba(${colour}, 0.95)`);
    glow.addColorStop(0.5, `rgba(${colour}, 0.22)`);
    glow.addColorStop(1, `rgba(${colour}, 0)`);
    paint.fillStyle = glow;
    paint.fillRect(0, 0, 32, 32);
    return sprite;
  }

  function resize() {
    if (!canvas) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    density = Math.max(0.55, Math.min(1, (width * height) / 1100000));   // fewer sparks on small screens
  }

  function burst(x, y, large) {
    if (sparks.length > MAX_SPARKS) return;
    const main = Math.floor(Math.random() * COLOURS.length);
    const count = Math.round((large ? 96 : 54) * density);
    const reach = (large ? 400 : 250) * Math.max(density, 0.72);
    for (let index = 0; index < count; index += 1) {
      const angle = Math.random() * Math.PI * 2;
      const speed = reach * Math.sqrt(Math.random()) + 16;
      sparks.push({
        x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
        life: 1, fade: random(0.42, 0.72), size: random(9, large ? 20 : 16),
        colour: Math.random() < 0.28 ? 3 : main,
      });
    }
    lights.push({ x, y, radius: large ? 380 : 250, strength: large ? 0.2 : 0.14, colour: main });
  }

  function launch() {
    if (document.hidden) return;
    launches += 1;
    const large = launches % 6 === 0;
    const sidebar = document.querySelector(".sidebar");
    const left = sidebar ? Math.max(sidebar.getBoundingClientRect().right, 0) : 0;    // the open area of the page
    const x = left + (width - left) * random(0.08, 0.92);
    rockets.push({
      x, y: height + 8, vx: random(-16, 16), vy: -random(height * 0.62, height * 0.82),
      target: height * random(0.08, 0.42), colour: Math.floor(Math.random() * 3), large, tail: [],
    });
    wake();
  }

  function scheduleLaunch() {
    clearTimeout(launchTimer);
    launchTimer = setTimeout(() => {
      launch();
      if (Math.random() < 0.18) setTimeout(() => { if (running) launch(); }, random(300, 650));
      scheduleLaunch();
    }, random(1500, 3600) / Math.max(density, 0.7));
  }

  function wake() {
    if (running && !frame) { lastFrame = performance.now(); frame = requestAnimationFrame(tick); }
  }

  function advance(seconds) {
    rockets = rockets.filter((rocket) => {
      rocket.tail.push(rocket.x, rocket.y);
      if (rocket.tail.length > 14) rocket.tail.splice(0, 2);
      rocket.x += rocket.vx * seconds;
      rocket.y += rocket.vy * seconds;
      if (rocket.y > rocket.target) return true;
      burst(rocket.x, rocket.y, rocket.large);
      return false;
    });
    const drag = Math.pow(0.16, seconds);
    sparks = sparks.filter((spark) => {
      spark.vx *= drag;
      spark.vy = spark.vy * drag + GRAVITY * seconds;
      spark.x += spark.vx * seconds;
      spark.y += spark.vy * seconds;
      spark.life -= spark.fade * seconds;
      return spark.life > 0;
    });
    lights = lights.filter((light) => {
      light.strength -= 0.13 * seconds;     // slow on purpose: the page never flashes
      return light.strength > 0;
    });
  }

  function draw() {
    context.clearRect(0, 0, width, height);
    context.globalCompositeOperation = "lighter";
    context.lineCap = "round";

    lights.forEach((light) => {
      context.globalAlpha = light.strength;
      context.drawImage(sprites[light.colour], light.x - light.radius, light.y - light.radius, light.radius * 2, light.radius * 2);
    });
    rockets.forEach((rocket) => {
      context.globalAlpha = 0.55;
      context.strokeStyle = `rgb(${COLOURS[rocket.colour]})`;
      context.lineWidth = 1.4;
      context.beginPath();
      context.moveTo(rocket.tail[0] ?? rocket.x, rocket.tail[1] ?? rocket.y);
      context.lineTo(rocket.x, rocket.y);
      context.stroke();
      context.drawImage(sprites[rocket.colour], rocket.x - 7, rocket.y - 7, 14, 14);
    });
    context.lineWidth = 1;
    sparks.forEach((spark) => {
      const alpha = Math.pow(spark.life, 1.4) * 0.85;
      context.globalAlpha = alpha * 0.55;
      context.strokeStyle = `rgb(${COLOURS[spark.colour]})`;
      context.beginPath();
      context.moveTo(spark.x - spark.vx * 0.07, spark.y - spark.vy * 0.07);
      context.lineTo(spark.x, spark.y);
      context.stroke();
      context.globalAlpha = alpha;
      context.drawImage(sprites[spark.colour], spark.x - spark.size / 2, spark.y - spark.size / 2, spark.size, spark.size);
    });
    context.globalAlpha = 1;
  }

  function tick(now) {
    frame = 0;
    if (!running) return;
    if (now - lastFrame >= FRAME_MS) {
      advance(Math.min((now - lastFrame) / 1000, 0.05));
      lastFrame = now;
      draw();
    }
    if (rockets.length || sparks.length || lights.length) frame = requestAnimationFrame(tick);
    else context.clearRect(0, 0, width, height);      // idle until the next launch
  }

  function start() {
    const layer = document.querySelector(".theme-fx");
    if (running || !layer) return;
    running = true;
    canvas = document.createElement("canvas");
    canvas.className = "fx-fireworks";
    context = canvas.getContext("2d");
    sprites = COLOURS.map(makeSprite);
    layer.append(canvas);
    resize();
    window.addEventListener("resize", resize);
    launchTimer = setTimeout(() => { launch(); scheduleLaunch(); }, 500);
  }

  function stop() {
    running = false;
    clearTimeout(launchTimer);
    cancelAnimationFrame(frame);
    frame = 0;
    rockets = []; sparks = []; lights = [];
    window.removeEventListener("resize", resize);
    if (canvas) canvas.remove();
    canvas = null; context = null;
  }

  function sync() {
    const wanted = root.dataset.theme === "diwali" && root.dataset.effects === "on" && !calm.matches && !document.hidden;
    if (wanted && !running) start();
    if (!wanted && running) stop();
  }

  new MutationObserver(sync).observe(root, { attributes: true, attributeFilter: ["data-theme", "data-effects"] });
  calm.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", sync);
  sync();
})();
