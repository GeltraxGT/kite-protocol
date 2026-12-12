"use strict";
/* Kite Protocol — in-browser simulation.
   Qualitative mirror of the core model; bench numbers are authoritative.
   Zero external resources. Seeded RNG so a reset replays the same sky. */

(function () {
  var canvas = document.getElementById("field");
  var ctx = canvas.getContext("2d");
  var W = canvas.width, H = canvas.height;
  var GROUND = H - 56;

  var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // --- seeded RNG (mulberry32) -------------------------------------------
  var seed = 20261213;
  function rng() {
    seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
    var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }

  // --- scenarios: wind = demand drift; gustiness = crash pressure -------
  var SCENARIOS = {
    stable:   { windX: 0.10, windY: 0.00, gustRate: 0.0006, label: "Stable wind: demand barely drifts." },
    shifting: { windX: 0.55, windY: 0.10, gustRate: 0.0012, label: "Shifting wind: demand hotspots drift across the field." },
    gusty:    { windX: 0.35, windY: 0.05, gustRate: 0.0060, label: "Gusty wind: frequent gusts spike string tension." },
    calm:     { windX: 0.02, windY: 0.00, gustRate: 0.0002, label: "Calm: almost no wind — kites sag and coverage shrinks." }
  };

  var state;
  function reset(scenarioName) {
    seed = 20261213;
    var anchors = [0.18, 0.42, 0.66, 0.88].map(function (f) { return f * W; });
    state = {
      scenario: scenarioName || "shifting",
      mode: "kite",            // "kite" | "fixed"
      tails: true,
      stringLen: 110,          // metres, reel control 45..175
      tick: 0,
      crashes: 0,
      cost: 0,
      gustTicks: 0,            // remaining ticks of a manual/auto gust
      gustStrength: 0,
      paused: false,
      coverageSmooth: 0,
      hotspots: [],
      kites: anchors.map(function (ax, i) {
        return {
          anchorX: ax, x: ax, y: GROUND - 200, vx: 0, vy: 0,
          crashed: 0,          // ticks of relaunch downtime remaining
          phase: i * 1.7,
          fixedX: ax, fixedY: GROUND - 210
        };
      })
    };
    for (var i = 0; i < 5; i++) {
      state.hotspots.push({
        x: 90 + rng() * (W - 180),
        y: 90 + rng() * (GROUND - 220),
        r: 34 + rng() * 30,
        weight: 0.6 + rng() * 0.9,
        wobble: rng() * Math.PI * 2
      });
    }
    // Fixed towers sit at the initial hotspot positions (same count as kites),
    // exactly as in the core: placed once, never move, never crash.
    state.kites.forEach(function (k, i) {
      var h = state.hotspots[i % state.hotspots.length];
      k.fixedX = h.x; k.fixedY = h.y;
    });
    syncControls();
    setStatus(SCENARIOS[state.scenario].label + " Kites flying with tails on.", false);
  }

  // --- model helpers ------------------------------------------------------
  function coverageRadius() {
    // Grows with string length (altitude); calm air sags it back down.
    var calmPenalty = state.scenario === "calm" ? 0.62 : 1;
    return (62 + state.stringLen * 0.78) * calmPenalty;
  }
  function tensionFor(kite) {
    // Tension derived from string length + wind + gust, in [0, ~1.4].
    var sc = SCENARIOS[state.scenario];
    var wind = Math.abs(sc.windX) + (state.gustTicks > 0 ? state.gustStrength : 0);
    var base = state.stringLen / 175;
    return base * (0.45 + wind * 0.85);
  }
  function demandCentroid() {
    var sx = 0, sy = 0, sw = 0;
    state.hotspots.forEach(function (h) { sx += h.x * h.weight; sy += h.y * h.weight; sw += h.weight; });
    return { x: sx / sw, y: sy / sw };
  }
  function coverage() {
    // Fraction of demand weight inside any live node's coverage radius.
    var r = coverageRadius(), served = 0, total = 0;
    state.hotspots.forEach(function (h) {
      total += h.weight;
      var hit = state.kites.some(function (k) {
        if (state.mode === "kite" && k.crashed > 0) return false;
        var px = state.mode === "fixed" ? k.fixedX : k.x;
        var py = state.mode === "fixed" ? k.fixedY : k.y;
        var dx = h.x - px, dy = h.y - py;
        return dx * dx + dy * dy <= (r + h.r * 0.4) * (r + h.r * 0.4);
      });
      if (hit) served += h.weight;
    });
    return total ? served / total : 0;
  }

  // --- step ---------------------------------------------------------------
  function step() {
    var sc = SCENARIOS[state.scenario];
    var speed = reducedMotion ? 0.35 : 1;
    state.tick++;

    // Demand drifts with the wind, wrapping softly at the field edges.
    state.hotspots.forEach(function (h) {
      h.wobble += 0.008 * speed;
      h.x += (sc.windX + Math.sin(h.wobble) * 0.12) * speed;
      h.y += (sc.windY + Math.cos(h.wobble * 0.7) * 0.08) * speed;
      if (h.x > W + 40) h.x = -40;
      if (h.x < -40) h.x = W + 40;
      h.y = Math.max(60, Math.min(GROUND - 90, h.y));
    });

    // Ambient gusts in gusty weather; manual gust via button / G key.
    if (state.gustTicks > 0) state.gustTicks--;
    else if (rng() < sc.gustRate) triggerGust(0.55 + rng() * 0.5, true);

    if (state.mode === "kite") {
      var c = demandCentroid();
      state.kites.forEach(function (k, i) {
        if (k.crashed > 0) {
          k.crashed--;
          k.y += (GROUND - 14 - k.y) * 0.08;      // settle on the ground
          if (k.crashed === 0) {
            k.x = k.anchorX; k.y = GROUND - 160;   // relaunch
            setStatus("Kite " + (i + 1) + " relaunched and climbing back to station.", false);
          }
          return;
        }
        // Adaptive policy: drift toward a per-kite share of the demand
        // centroid, constrained to the tether around the anchor.
        var spread = (i - (state.kites.length - 1) / 2) * 150;
        var tx = c.x + spread, ty = Math.min(c.y, GROUND - 130);
        if (state.scenario === "calm") ty = GROUND - 90;  // sag without wind
        var sway = reducedMotion ? 0 : Math.sin(state.tick * 0.03 + k.phase) * (state.tails ? 3 : 10);
        var ease = state.tails ? 0.020 : 0.030;           // tails: steadier, slower
        k.x += (tx + sway - k.x) * ease * speed + sc.windX * 0.25 * speed;
        k.y += (ty - k.y) * ease * speed;

        // Tether constraint: string length bounds distance from anchor.
        var maxDist = 90 + state.stringLen * 1.55;
        var dx = k.x - k.anchorX, dy = k.y - GROUND;
        var d = Math.sqrt(dx * dx + dy * dy);
        if (d > maxDist) { k.x = k.anchorX + dx / d * maxDist; k.y = GROUND + dy / d * maxDist; }
        k.y = Math.min(k.y, GROUND - 40);

        // Crash risk rises with tension and gusts; tails cut it.
        var tension = tensionFor(k);
        var risk = Math.max(0, tension - 0.72) * 0.0045;
        if (state.gustTicks > 0) risk += Math.max(0, tension - 0.55) * 0.005;
        if (state.tails) risk *= 0.35;
        if (rng() < risk) {
          k.crashed = 260;                                 // relaunch downtime
          state.crashes++;
          state.cost += 25;                                // relaunch cost
          setStatus("Kite " + (i + 1) + " crashed — tension " + tension.toFixed(2) +
            " was too high. Relaunching after downtime (cost +25).", true);
        }
      });
      // Running costs: string upkeep + tail upkeep.
      state.cost += state.kites.length * (state.stringLen / 175) * 0.004;
      if (state.tails) state.cost += state.kites.length * 0.006;
    }

    var cov = coverage();
    state.coverageSmooth += (cov - state.coverageSmooth) * 0.05;
  }

  function triggerGust(strength, ambient) {
    state.gustTicks = 150;
    state.gustStrength = strength;
    if (state.mode === "fixed") {
      setStatus("Gust blowing — fixed towers do not crash, but demand keeps drifting away from them.", false);
    } else {
      setStatus((ambient ? "A gust rolls across the field" : "Gust!") +
        " — string tension spiking, crash risk up" +
        (state.tails ? "; tails are holding the kites steadier." : "; no tails fitted, kites are swinging wild."), true);
    }
  }

  // --- drawing --------------------------------------------------------------
  function draw() {
    var sky = ctx.createLinearGradient(0, 0, 0, GROUND);
    sky.addColorStop(0, "#cfe8ef"); sky.addColorStop(1, "#f7ecd2");
    ctx.fillStyle = sky; ctx.fillRect(0, 0, W, GROUND);
    // Field
    ctx.fillStyle = "#b9cf9a"; ctx.fillRect(0, GROUND, W, H - GROUND);
    ctx.fillStyle = "#9db87f";
    for (var gx = 0; gx < W; gx += 64) ctx.fillRect(gx, GROUND, 32, H - GROUND);
    ctx.strokeStyle = "rgba(60,80,50,.35)"; ctx.beginPath();
    ctx.moveTo(0, GROUND); ctx.lineTo(W, GROUND); ctx.stroke();

    // Wind streaks during a gust (skipped under reduced motion)
    if (state.gustTicks > 0 && !reducedMotion) {
      ctx.strokeStyle = "rgba(90,120,130,.45)"; ctx.lineWidth = 2;
      for (var s = 0; s < 9; s++) {
        var sy = 50 + s * 52, off = (state.tick * 14 + s * 137) % (W + 220) - 110;
        ctx.beginPath(); ctx.moveTo(off, sy);
        ctx.quadraticCurveTo(off + 55, sy - 7, off + 115, sy); ctx.stroke();
      }
      ctx.lineWidth = 1;
    }

    // Demand hotspots
    state.hotspots.forEach(function (h) {
      var g = ctx.createRadialGradient(h.x, h.y, 4, h.x, h.y, h.r);
      g.addColorStop(0, "rgba(242,193,78,.95)");
      g.addColorStop(0.55, "rgba(242,193,78,.45)");
      g.addColorStop(1, "rgba(242,193,78,0)");
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(h.x, h.y, h.r, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#8a5a12";
      ctx.beginPath(); ctx.arc(h.x, h.y, 3.5, 0, Math.PI * 2); ctx.fill();
    });

    var r = coverageRadius();
    state.kites.forEach(function (k, i) {
      var px = state.mode === "fixed" ? k.fixedX : k.x;
      var py = state.mode === "fixed" ? k.fixedY : k.y;
      var down = state.mode === "kite" && k.crashed > 0;

      if (!down) {  // coverage disc
        ctx.fillStyle = "rgba(46,111,106,.13)";
        ctx.strokeStyle = "rgba(46,111,106,.4)";
        ctx.beginPath(); ctx.arc(px, py, r, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      }

      if (state.mode === "fixed") {
        // Tower: mast + crossbar, planted at the initial hotspot.
        ctx.strokeStyle = "#5a6d76"; ctx.lineWidth = 4;
        ctx.beginPath(); ctx.moveTo(px, GROUND); ctx.lineTo(px, py); ctx.stroke();
        ctx.lineWidth = 3;
        ctx.beginPath(); ctx.moveTo(px - 18, py + 16); ctx.lineTo(px + 18, py + 16); ctx.stroke();
        ctx.fillStyle = "#5a6d76";
        ctx.fillRect(px - 9, py - 9, 18, 18);
        ctx.fillStyle = "#fffdf6"; ctx.font = "bold 12px ui-monospace, monospace";
        ctx.textAlign = "center"; ctx.fillText(String(i + 1), px, py + 4);
        ctx.lineWidth = 1;
        return;
      }

      // String: sagging curve from anchor to kite; tauter as tension rises.
      var tension = tensionFor(k);
      var sag = down ? 26 : Math.max(4, 34 - tension * 30);
      ctx.strokeStyle = down ? "rgba(120,90,70,.6)" : "rgba(70,60,50,.75)";
      ctx.beginPath(); ctx.moveTo(k.anchorX, GROUND);
      ctx.quadraticCurveTo((k.anchorX + px) / 2, (GROUND + py) / 2 + sag, px, py);
      ctx.stroke();
      // Anchor spool
      ctx.fillStyle = "#6b4a2f";
      ctx.beginPath(); ctx.arc(k.anchorX, GROUND - 4, 6, 0, Math.PI * 2); ctx.fill();

      // Tail: ribbon of bows below the kite (only when fitted)
      if (state.tails && !down) {
        ctx.strokeStyle = "rgba(179,84,30,.8)";
        ctx.beginPath(); ctx.moveTo(px, py + 20);
        var swayT = reducedMotion ? 0 : Math.sin(state.tick * 0.05 + k.phase) * 8;
        ctx.quadraticCurveTo(px + swayT, py + 48, px - swayT, py + 76); ctx.stroke();
        ctx.fillStyle = "#b3541e";
        for (var b = 1; b <= 3; b++) {
          var bx = px + Math.sin(state.tick * 0.05 + k.phase + b) * (reducedMotion ? 0 : 6) * b / 2;
          var by = py + 20 + b * 18;
          ctx.beginPath();
          ctx.moveTo(bx - 7, by - 4); ctx.lineTo(bx + 7, by + 4);
          ctx.lineTo(bx + 7, by - 4); ctx.lineTo(bx - 7, by + 4);
          ctx.closePath(); ctx.fill();
        }
      }

      // Kite body: diamond, tilted by sway; greyed with an X when crashed.
      var tilt = down ? 0.9 : (reducedMotion ? 0 : Math.sin(state.tick * 0.03 + k.phase) * (state.tails ? 0.06 : 0.22));
      ctx.save(); ctx.translate(px, py); ctx.rotate(tilt);
      ctx.beginPath();
      ctx.moveTo(0, -24); ctx.lineTo(17, 0); ctx.lineTo(0, 26); ctx.lineTo(-17, 0); ctx.closePath();
      ctx.fillStyle = down ? "#9a958c" : ["#e2703a", "#2e6f6a", "#c94f6d", "#4a6fa5"][i % 4];
      ctx.fill(); ctx.strokeStyle = "rgba(40,30,20,.55)"; ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, -24); ctx.lineTo(0, 26);
      ctx.moveTo(-17, 0); ctx.lineTo(17, 0); ctx.stroke();
      if (down) {
        ctx.strokeStyle = "#a4262c"; ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(-11, -11); ctx.lineTo(11, 11);
        ctx.moveTo(11, -11); ctx.lineTo(-11, 11); ctx.stroke();
        ctx.lineWidth = 1;
      } else {
        ctx.fillStyle = "#fffdf6"; ctx.font = "bold 12px ui-monospace, monospace";
        ctx.textAlign = "center"; ctx.fillText(String(i + 1), 0, 4);
      }
      ctx.restore();

      if (down) {
        ctx.fillStyle = "#a4262c"; ctx.font = "13px ui-monospace, monospace";
        ctx.textAlign = "center";
        ctx.fillText("crashed — relaunch in " + Math.ceil(k.crashed / 60) + "s",
          Math.max(96, Math.min(W - 96, px)), py - 34);
      }
    });

    // Mode caption on the field itself (words, not colour alone)
    ctx.fillStyle = "rgba(28,43,51,.75)";
    ctx.font = "14px ui-monospace, monospace"; ctx.textAlign = "left";
    ctx.fillText(state.mode === "fixed"
      ? "FIXED TOWERS — never move, never crash"
      : "KITES — adaptive, tethered" + (state.tails ? ", tails fitted" : ", no tails"),
      14, 26);
    if (state.gustTicks > 0) {
      ctx.fillStyle = "#a4262c"; ctx.textAlign = "right";
      ctx.fillText("GUST — tension high", W - 14, 26);
    }
    if (state.paused) {
      ctx.fillStyle = "rgba(28,43,51,.8)"; ctx.textAlign = "center";
      ctx.font = "bold 20px ui-monospace, monospace";
      ctx.fillText("PAUSED", W / 2, 44);
    }
  }

  // --- counters / status ----------------------------------------------------
  var el = {};
  ["status", "c-coverage", "c-crashes", "c-tension", "c-cost",
   "reel", "reel-out", "gust", "tail", "mode", "pause", "reset", "loading"]
    .forEach(function (id) { el[id] = document.getElementById(id); });

  function setStatus(msg, warn) {
    el.status.textContent = msg;
    el.status.className = warn ? "warn" : "";
    el.status.id = "status";
  }
  var lastStatusTick = 0;
  function refreshCounters() {
    var cov = Math.round(state.coverageSmooth * 100);
    el["c-coverage"].textContent = cov + "%";
    el["c-crashes"].textContent = String(state.crashes);
    if (state.mode === "fixed") {
      el["c-tension"].textContent = "n/a";
    } else {
      var live = state.kites.filter(function (k) { return k.crashed === 0; });
      var mean = live.length
        ? live.reduce(function (a, k) { return a + tensionFor(k); }, 0) / live.length : 0;
      el["c-tension"].textContent = mean.toFixed(2);
    }
    el["c-cost"].textContent = state.cost.toFixed(1);

    // Periodic plain-words summary so status is never colour alone.
    if (state.tick - lastStatusTick > 900 && state.gustTicks === 0 &&
        !state.kites.some(function (k) { return k.crashed > 0; })) {
      lastStatusTick = state.tick;
      if (state.mode === "fixed") {
        setStatus("Fixed towers holding position. Coverage " + cov +
          "% and falling as demand drifts — zero crashes, zero adaptation.", cov < 45);
      } else if (state.scenario === "calm") {
        setStatus("Calm air: kites sagging low, coverage radius shrunk to " + cov +
          "%. Calm hurts kites — fixed towers would not care.", cov < 45);
      } else {
        setStatus("Kites on station. Coverage " + cov + "%, mean tension " +
          el["c-tension"].textContent + ", " + state.crashes + " crash" +
          (state.crashes === 1 ? "" : "es") + " so far.", false);
      }
    }
  }

  // --- controls ---------------------------------------------------------------
  function syncControls() {
    el.reel.value = String(state.stringLen);
    el["reel-out"].textContent = String(state.stringLen);
    el.tail.setAttribute("aria-pressed", String(state.tails));
    el.tail.textContent = state.tails ? "Tails on (T)" : "Tails off (T)";
    el.mode.setAttribute("aria-pressed", String(state.mode === "fixed"));
    el.mode.textContent = state.mode === "fixed" ? "Kites (F)" : "Fixed towers (F)";
    el.pause.setAttribute("aria-pressed", String(state.paused));
    el.pause.textContent = state.paused ? "Resume (Space)" : "Pause (Space)";
    document.querySelectorAll("[data-scenario]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.scenario === state.scenario));
    });
  }

  el.reel.addEventListener("input", function () {
    state.stringLen = Number(el.reel.value);
    el["reel-out"].textContent = el.reel.value;
    setStatus("Reeled " + (state.stringLen >= 130 ? "out" : state.stringLen <= 70 ? "in" : "to mid-string") +
      ": string " + state.stringLen + " m. " +
      (state.stringLen >= 130
        ? "Coverage radius up, but tension and crash risk climb with it."
        : state.stringLen <= 70
          ? "Tension down and safer, but the coverage radius shrinks."
          : "Balanced reach against tension."), state.stringLen >= 150);
  });
  el.gust.addEventListener("click", function () { triggerGust(0.85, false); });
  el.tail.addEventListener("click", toggleTails);
  el.mode.addEventListener("click", toggleMode);
  el.pause.addEventListener("click", togglePause);
  el.reset.addEventListener("click", function () {
    var sc = state.scenario; reset(sc);
    setStatus("Reset. " + SCENARIOS[sc].label, false);
  });
  document.querySelectorAll("[data-scenario]").forEach(function (b) {
    b.addEventListener("click", function () {
      state.scenario = b.dataset.scenario;
      syncControls();
      setStatus(SCENARIOS[state.scenario].label, state.scenario === "gusty");
    });
  });

  function toggleTails() {
    state.tails = !state.tails;
    syncControls();
    setStatus(state.tails
      ? "Tails fitted: crash risk and sway cut, at a running cost per kite."
      : "Tails removed: cheaper and quicker to chase demand, but gusts will swing and crash kites more often.",
      !state.tails);
  }
  function toggleMode() {
    state.mode = state.mode === "kite" ? "fixed" : "kite";
    syncControls();
    setStatus(state.mode === "fixed"
      ? "Fixed towers mode: same node count, planted at the initial hotspots. They never move and never crash — watch coverage as demand drifts away."
      : "Kite mode: adaptive nodes drift toward demand within their tethers, trading tension and crash risk for coverage.",
      false);
  }
  function togglePause() {
    state.paused = !state.paused;
    syncControls();
    setStatus(state.paused ? "Paused. Press Space to resume." : "Resumed.", false);
  }

  document.addEventListener("keydown", function (e) {
    if (e.target && (e.target.tagName === "INPUT" && e.target.type !== "range")) return;
    var k = e.key.toLowerCase();
    if (k === "g") { triggerGust(0.85, false); }
    else if (k === "t") { toggleTails(); }
    else if (k === "f") { toggleMode(); }
    else if (k === " " || k === "spacebar") { e.preventDefault(); togglePause(); }
    else if (e.key === "ArrowUp") {
      e.preventDefault();
      state.stringLen = Math.min(175, state.stringLen + 5);
      syncControls();
      setStatus("Reeled out: string " + state.stringLen + " m — more coverage, more tension.", state.stringLen >= 150);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      state.stringLen = Math.max(45, state.stringLen - 5);
      syncControls();
      setStatus("Reeled in: string " + state.stringLen + " m — safer, smaller coverage radius.", false);
    }
  });

  // --- main loop --------------------------------------------------------------
  var frame = 0;
  function loop() {
    if (!state.paused) {
      step();
      if (reducedMotion) step();  // keep counters honest at slower visual drift
    }
    draw();
    if (++frame % 6 === 0) refreshCounters();
    requestAnimationFrame(loop);
  }

  reset("shifting");
  // Loading state clears once the first frame is ready to paint.
  requestAnimationFrame(function () {
    draw(); refreshCounters();
    el.loading.hidden = true;
    setStatus("Shifting wind: demand hotspots drift across the field. Kites flying with tails on — press G to throw a gust at them.", false);
    requestAnimationFrame(loop);
  });
})();
