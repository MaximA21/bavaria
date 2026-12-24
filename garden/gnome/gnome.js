// A living character next to the "Digital garden" link: it blinks all the time and does random things.
//
// Generic engine + one character config (CHARACTERS.gnome below). Another character (sprout in a pot,
// watering can, snail) needs only a new config object and its clips.
//
// How it works
//  - Painted clips (clips/<name>.webp + clips.js, see CONTRACT.md) are drawn on a <canvas> per sprite with
//    drawImage() from ONE decoded Image per clip (c._img). A clip is "ready" only when that Image is decoded,
//    and no element ever gets a new background URL, so a clip switch can never show an empty frame.
//    In every animation frame exactly one gnome frame is drawn (dataset.gnomeGaps counts the frames that were not).
//  - Sheets load on demand: only rest (+ blink) at start; the scheduler picks the NEXT action one turn ahead and
//    prefetches just its sheets while he rests; if they are not ready when its turn comes, another ready action runs.
//  - The sprite box is (fw/45.83)em x (fh/45.83)em; its `anchor` (the ground point under the feet) sits on the slot row.
//    At home he sits in the icon slot. Outside he moves in the slot's row BEHIND the text (z-index -1);
//    flowers, particles and a stolen letter are in a layer in FRONT of the text. Overlays: absolute, pointer-events none.
//  - Blink: at home with a painted `blink` clip, that clip plays; everywhere else two skin-coloured
//    eyelids (clip fields eyes / eye_r / skin) cover the eye centres of the current frame for 170 ms.
//  - Scheduler (every 4-10 s at home): weighted random action, never the same twice in a row. An action is a
//    list of steps (clip / walk). Actions whose clips are not available are skipped.
//  - Greeting (CFG.greet): the first action after load is fixed (the gnome waves), so a visitor who only scans the
//    page sees him move. Its sheet loads first; if it is not there after giveUpMs, the random scheduler takes over.
//  - Steal: he sneaks to a glyph of the link line, grabs it (the real glyph turns transparent, a floating clone
//    replaces it), carries it home and hides it. After 15-30 s, or at once when the visitor hovers / focuses / taps the
//    link ("caught"), he brings it back. While a letter is stolen no other action starts (blink and sleep still work).
//  - Sleep after 60 s without mousemove / scroll / key / touch (yawn, eyes closed, rising "z"); any activity wakes him.
//  - Time is an internal clock advanced from requestAnimationFrame, so everything pauses when the tab is hidden.
//  - prefers-reduced-motion: nothing runs, the static slot icon stays.
//
// Clip fields used: fps, fw, fh, frames, seq, loop, anchor [x,y] px, eyes (per unique frame), eye_r, skin,
//  dx / dy (em moved PER seq step, x right, y DOWN), events {name: [seqFrom, seqTo]}, target [x,y] px (water / grab:
//  where the water lands / where the object sits on the line), hold (per unique frame: where the held letter's bottom
//  centre sits, or null).
//
// Debug parameters
//  ?seed=<n>    all random choices come from a seeded generator (default: random; with ?t or ?act: 1)
//  ?act=<name>  run that action right away, no scheduler:  wave | look | yawn | hop | dance | walk | water | tend |
//               steal | caught | sleep | blink     (tend plants two flowers and wilts one first; steal stays stolen;
//               caught = steal, and 2 s after he is home he is caught and returns the letter)
//  ?t=<ms>      freeze the page <ms> after load: the clock is simulated (deterministic with ?seed), then drawn once
//  ?blinkfast=1 blink every 0.35-1.1 s (to hunt for flicker)
//  Every started action is appended to document.documentElement.dataset.gnomeLog (comma list); the current one is in
//  dataset.gnomeAct, its clips with start-end ms in dataset.gnomeSegs (use it to pick ?t values); dataset.gnomeGaps
//  is the number of animation frames in which no gnome was drawn (must stay 0).
(function () {
    "use strict";

    // ------------------------------------------------------------------ character config (the only gnome-specific part)
    var CHARACTERS = {
        gnome: {
            name: "gnome",
            ppe: 45.83,                         // sprite px per em
            heightEm: 2.4,                      // as big as the icon in the slot
            restClip: "rest",
            blink: { clip: "blink", overlay: true, everyMs: [2000, 6000], doubleChance: 0.25 },
            walk: { clip: "walk", stepout: "stepout", speedEmPerS: 2.2 },
            // playback rate per walking clip: the legs move faster and the strides still match the ground
            walkRate: { "walk": 1.6, "walk-toward": 1.6, "walk-away": 1.6, "sneak": 1.8, "carry": 2.0 },
            roam: { away: "walk-away", toward: "walk-toward", turn: "turn", turnBack: "turn-back", back: "back", shadow: "shadow",
                    maxEm: 9, marginEm: 1, bodyEm: [0.8, 2.3, 0.15] },     // reach of one trip, margin, body box: half width, height up, down
            flowers: { grow: "flower-grow", wilt: "flower-wilt", perk: "flower-perk",
                       letters: [3, 1, 4, 6, 11],            // character index in "Digital garden": i, i, t, l, d
                       wiltAfterMs: [30000, 60000] },
            sleep: { afterMs: 60000, enter: "yawn", loop: "sleep", particle: "z", wake: "wake", zEveryMs: 1300 },
            steal: { whistle: "whistle", note: "note", giveBackAfterMs: [12000, 25000], maxDistEm: 40, noteEveryMs: 650,
                     sneakLastEm: 1.6,                    // walk normally, then peek and tiptoe only the last part
                     bigScale: 1.7, liftPx: 100,          // the letter grows with its height above the ground (sprite px)
                     behind: { dxEm: 0.48, dyEm: -0.75, rotDeg: 14, wobbleDeg: 4, wobbleMs: 1500 } },  // hidden pose
            hover: "wave",                      // mouse enters the link line while he is idle at home
            greet: { action: "wave", atMs: 1000, giveUpMs: 5000 },   // first action after load
            idleEveryMs: [4000, 10000],
            actions: [
                { name: "wave", weight: 3, steps: [{ clip: "wave" }] },
                { name: "look", weight: 3, steps: [{ clip: "look" }] },
                { name: "yawn", weight: 2, steps: [{ clip: "yawn" }] },
                { name: "hop", weight: 2, steps: [{ clip: "hop" }] },
                { name: "dance", weight: 1.5, steps: [{ clip: "dance" }] },
                { name: "wander", weight: 7, roam: true, steps: [
                    { clip: "stepout", optional: true }, { wander: [1, 3] }, { walk: "home" },
                    { clip: "stepout", reverse: true, optional: true } ] },
                { name: "walk", weight: 2, roam: true, steps: [
                    { clip: "stepout", optional: true }, { walk: "free" }, { clip: "look" }, { walk: "home" },
                    { clip: "stepout", reverse: true, optional: true } ] },
                { name: "sit", weight: 2, roam: true, steps: [
                    { clip: "stepout", optional: true }, { walk: "free" }, { sit: [4000, 8000] }, { walk: "home" },
                    { clip: "stepout", reverse: true, optional: true } ] },
                { name: "water", weight: { byFlowers: [9, 9, 9, 3, 3, 0] }, needs: "flowerSlot", stand: "water", roam: true, steps: [
                    { clip: "stepout", optional: true }, { walk: "target" },
                    { clip: "water", onEvent: { pour: "growFlower" } },
                    { walk: "home" }, { clip: "stepout", reverse: true, optional: true } ] },
                { name: "tend", weight: 8, needs: "flowerWilted", stand: "water", roam: true, steps: [
                    { clip: "stepout", optional: true }, { walk: "target" },
                    { clip: "water", onEvent: { pour: "perkFlower" } },
                    { walk: "home" }, { clip: "stepout", reverse: true, optional: true } ] },
                { name: "steal", weight: 10, needs: "noStolen", stand: "pickup", pick: "glyph", roam: true,
                  prefetch: ["whistle", "note", "sheepish", "look"], steps: [
                    { clip: "stepout", optional: true }, { walk: "near" }, { clip: "peek" }, { clip: "sneak-in", optional: true }, { walk: "target", clip: "sneak" },
                    { clip: "pickup", onEvent: { take: "stealGlyph" } },
                    { walk: "home", clip: "carry" }, { clip: "hide" },
                    { clip: "stepout", reverse: true, optional: true } ] },
                { name: "giveback", weight: 0, needs: "stolen", stand: "pickup", roam: true, steps: [   // caught by the visitor
                    { clip: "sheepish", optional: true }, { clip: "stepout", optional: true },
                    { walk: "target", clip: "carry", rate: 1.2 },
                    { clip: "pickup", reverse: true, onEvent: { take: "releaseGlyph" } },
                    { walk: "home" }, { clip: "stepout", reverse: true, optional: true } ] },
                { name: "guilty", weight: 0, needs: "stolen", stand: "pickup", roam: true, steps: [     // nobody caught him: he feels bad
                    { clip: "look" }, { clip: "sheepish" }, { clip: "stepout", optional: true },
                    { walk: "target", clip: "carry", rate: 0.7 },
                    { clip: "pickup", reverse: true, onEvent: { take: "releaseGlyph" } },
                    { clip: "sheepish" },
                    { walk: "home" }, { clip: "stepout", reverse: true, optional: true } ] }
            ]
        },
        sprout: {                                  // seedling in a pot: leans toward the pointer, plants seedlings on letters
            name: "sprout", ppe: 45.83, restClip: "rest",
            blink: { clip: "blink", overlay: true, everyMs: [2000, 6000], doubleChance: 0.25 },
            walk: { clip: "walk", speedEmPerS: 1.5 },
            roam: { maxEm: 6, marginEm: 1, bodyEm: [0.8, 2.2, 0.15] },
            flowers: { grow: "sprout-grow", letters: [0, 2, 5, 8, 13], wiltAfterMs: null },     // D g a g n
            plant: { seed: "seed", flyMs: 900, arcEm: 1.6 },
            track: { clip: "lean", farEm: 25, stepMs: 80 },
            sleep: { afterMs: 60000, loop: "sleep", wake: "wake" },
            hover: "wave", idleEveryMs: [4000, 10000],
            actions: [
                { name: "wave", weight: 3, steps: [{ clip: "wave" }] },
                { name: "stretch", weight: 2, steps: [{ clip: "stretch" }] },
                { name: "wander", weight: 5, roam: true, steps: [{ wander: [1, 2] }, { walk: "home" }] },
                { name: "plant", weight: { byFlowers: [6, 6, 6, 6, 6, 0] }, needs: "flowerSlot", prefetch: ["seed"],
                  steps: [{ clip: "plant", onEvent: { seed: "plantSeed" } }] }
            ]
        },
        can: {                                     // watering can: no face, waters flowers with the gnome's flower clips
            name: "can", ppe: 45.83, restClip: "rest",
            blink: null,
            walk: { clip: "walk", speedEmPerS: 1.5 },
            roam: { maxEm: 7, marginEm: 1, bodyEm: [0.8, 1.6, 0.15] },
            flowers: { grow: "flower-grow", wilt: "flower-wilt", perk: "flower-perk", letters: [3, 1, 4, 6, 11], wiltAfterMs: [30000, 60000] },
            sleep: { afterMs: 60000, loop: "sleep", wake: "wake" },
            idleEveryMs: [4000, 10000],
            actions: [
                { name: "wander", weight: 6, roam: true, steps: [{ wander: [1, 3] }, { walk: "home" }] },
                { name: "water", weight: { byFlowers: [8, 8, 8, 8, 8, 0] }, needs: "flowerSlot", stand: "water", roam: true, steps: [
                    { walk: "target" }, { clip: "water", onEvent: { pour: "growFlower" } }, { walk: "home" } ] },
                { name: "tend", weight: 8, needs: "flowerWilted", stand: "water", roam: true, steps: [
                    { walk: "target" }, { clip: "water", onEvent: { pour: "perkFlower" } }, { walk: "home" } ] },
                { name: "spill", weight: 2, steps: [{ clip: "spill" }] },
                { name: "empty", weight: 2, steps: [{ clip: "empty" }] },
                { name: "hiccup", weight: 3, steps: [{ clip: "hiccup" }] }
            ]
        },
        snail: {                                   // snail: slow, shy (hides when the pointer comes near), leaves a shiny trail
            name: "snail", ppe: 45.83, restClip: "rest",
            blink: { clip: "blink", overlay: true, everyMs: [2000, 6000], doubleChance: 0.2 },
            walk: { clip: "crawl", speedEmPerS: 0.4 },
            roam: { maxEm: 2.5, marginEm: 1, minEm: 0.8, homeClearEm: 0.8, bodyEm: [0.8, 1.5, 0.1] },
            flowers: { grow: "-", letters: [], wiltAfterMs: null },
            shy: { clip: "hide", peek: "peek", radiusEm: 3, leaveMs: [1500, 3000] },
            trail: { fadeMs: 8000, widthEm: 0.16, color: [196, 214, 238] },
            sleep: { afterMs: 60000, loop: "sleep", wake: "peek", noJump: true },
            idleEveryMs: [4000, 10000],
            actions: [
                { name: "wander", weight: 6, roam: true, steps: [{ wander: [1, 2] }, { walk: "home" }] },
                { name: "look", weight: 4, steps: [{ clip: "look" }] },
                { name: "bloom", weight: 3, steps: [{ clip: "bloom" }] }
            ]
        }
    };
    var Q = new URLSearchParams(location.search);
    var thisScript = document.currentScript;
    var WHO = Q.get("who") || (thisScript && thisScript.dataset.critter) || document.documentElement.dataset.critter || window.GNOME_CHARACTER || "gnome";
    if (!Object.prototype.hasOwnProperty.call(CHARACTERS, WHO)) WHO = "gnome";
    var CFG = CHARACTERS[WHO];
    CFG.steal = CFG.steal || {};
    CFG.roam = CFG.roam || {};
    var BL = CFG.blink || { clip: "-", overlay: false, everyMs: [1e9, 1e9], doubleChance: 0, off: true };

    // ------------------------------------------------------------------ setup
    var CLIPS = (window.CRITTER_CLIPS && window.CRITTER_CLIPS[WHO]) || (WHO === "gnome" ? window.GNOME_CLIPS : null);
    var slot = document.getElementById("garden-icon");
    if (!CLIPS || !slot || !CLIPS[CFG.restClip]) return;
    var link = slot.parentNode, row = link.parentNode;
    var debugT = Q.has("t") ? Math.min(Math.max(parseFloat(Q.get("t")) || 0, 0), 120000) : null;
    var debugAct = Q.get("act");
    var frozen = debugT !== null;
    var FORCED = window.matchMedia("(forced-colors: active)").matches;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches && !frozen && !debugAct) return;

    function mulberry32(a) {
        return function () {
            a |= 0; a = a + 0x6D2B79F5 | 0;
            var t = Math.imul(a ^ a >>> 15, 1 | a);
            t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
            return ((t ^ t >>> 14) >>> 0) / 4294967296;
        };
    }
    var seed = Q.has("seed") ? parseInt(Q.get("seed"), 10) : (frozen ? 1 : Math.floor(Math.random() * 1e9));
    var rnd = mulberry32(seed);
    var rr = function (a, b) { return a + (b - a) * rnd(); };
    var rrr = function (r) { return rr(r[0], r[1]); };
    var BLINK_EVERY = Q.has("blinkfast") ? [350, 1100] : BL.everyMs;

    var PPE = CFG.ppe;
    var clock = 0;                         // ms, advanced by step()
    var env = null;                        // measured layout
    var DPR = window.devicePixelRatio || 1;
    var gnomeLayer, flowerLayer, behindLayer, fxLayer, gs, shadow, zEls = [];
    var flowers = [];                      // {k, pt, sp, state, t0}
    var S = { mode: "idle", act: null, segs: null, t0: 0, last: null, nextAt: 3000, blinkAt: rr(1500, 3500),
              blinkPlay: null, lids: [], lastActivity: 0, wakeReq: false, nextWiltAt: null, zAt: 0, jump: null, queued: null, greet: null,
              seeds: [], trail: [], trailDirty: false, ptr: null, touch: false, leanF: -1, leanT: 0, shy: null, stolen: null, giveAt: Infinity, caught: false, debugCaught: false, noteAt: 0, whistleT0: 0 };

    function log(name) {
        var d = document.documentElement.dataset;
        d.gnomeLog = ((d.gnomeLog ? d.gnomeLog + "," : "") + name).split(",").slice(-40).join(",");
        d.gnomeAct = name;
        if ((debugAct || frozen || Q.has("seed")) && window.console && console.info) console.info("[gnome] " + name + " @" + Math.round(clock));
    }

    // ------------------------------------------------------------------ clips: one decoded Image per clip
    function clip(n) { var c = CLIPS[n]; return c && c._img ? c : null; }
    function prefetch(names, done) {                    // download + decode a clip's sheet once and keep the Image
        names.forEach(function (n) {
            var c = CLIPS[n];
            if (!c || c._img || c._loading || c._failed) return;
            c._loading = true;
            var im = new Image();
            var fin = function (ok) { if (ok) c._img = im; if (done) done(n); };
            im.onload = function () { if (im.decode) im.decode().then(function () { fin(true); }, function () { fin(true); }); else fin(true); };
            im.onerror = function () { c._loading = false; c._failed = true; if (done) done(n); };
            im.src = c.src;
        });
    }
    function loadAll(done) {
        var names = Object.keys(CLIPS), left = names.length;
        if (!left) return done();
        names.forEach(function (n) {
            var c = CLIPS[n];
            if (c._img) { if (--left === 0) done(); return; }
            prefetch([n], function () { if (--left === 0) done(); });
        });
    }
    function seqPos(c, lt, rev) {                       // index into seq for a local time (ms)
        var n = c.seq.length, p = Math.floor(lt * c.fps / 1000);
        if (c.loop) return ((p % n) + n) % n;
        p = Math.min(Math.max(p, 0), n - 1);
        return rev ? n - 1 - p : p;
    }
    function clipMs(c) { return c.seq.length * 1000 / c.fps; }
    // dx / dy are movement PER seq STEP (em). Returns the accumulated movement (em) after local time lt.
    function disp(arr, c, lt, rev) {
        if (!arr) return 0;
        var n = c.seq.length, stepMs = 1000 / c.fps, p = Math.floor(lt / stepMs), fr = lt / stepMs - p, i, base = 0, k, cb = 0, tot = 0;
        for (k = 0; k < n; k++) tot += arr[k];
        if (c.loop) { base = Math.floor(p / n) * tot; i = p % n; }
        else if (p >= n) { return rev ? 0 : tot; }
        else i = p;
        if (rev) { i = n - 1 - i; fr = 1 - fr; }
        for (k = 0; k < i; k++) cb += arr[k];
        var f = cb + arr[i] * fr;
        return rev ? f - tot : base + f;
    }
    function dispTotal(arr) { var t = 0; if (arr) for (var k = 0; k < arr.length; k++) t += arr[k]; return t; }

    // ------------------------------------------------------------------ sprites (canvas, drawn from the decoded sheet)
    function mkLayer(z) {
        var el = document.createElement("div");
        el.style.cssText = "position:absolute;left:0;top:0;width:0;height:0;pointer-events:none;";
        el.style.zIndex = String(z);
        el.setAttribute("aria-hidden", "true");
        document.body.appendChild(el);
        return el;
    }
    function mkSprite(parent) {
        var w = document.createElement("div");
        w.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;";
        var cv = document.createElement("canvas");
        cv.style.cssText = "display:block;width:100%;height:100%;";
        w.appendChild(cv);
        parent.appendChild(w);
        return { w: w, cv: cv, ctx: cv.getContext("2d"), key: "", frame: -1, cw: 1, ch: 1 };
    }
    function paint(sp, c, frame) {                      // draw one unique frame of clip c (never leaves the canvas empty)
        var sf = env.fs * DPR / PPE, key = c.name + "|" + sf.toFixed(3);
        if (sp.key !== key) {
            sp.key = key;
            sp.frame = -1;
            sp.cw = Math.max(1, Math.round(c.fw * sf));
            sp.ch = Math.max(1, Math.round(c.fh * sf));
            sp.cv.width = sp.cw;
            sp.cv.height = sp.ch;
            sp.w.style.width = c.fw / PPE + "em";
            sp.w.style.height = c.fh / PPE + "em";
            sp.w.style.transformOrigin = (c.anchor[0] / PPE) + "em " + (c.anchor[1] / PPE) + "em";
        }
        if (sp.frame !== frame) {
            sp.frame = frame;
            sp.ctx.clearRect(0, 0, sp.cw, sp.ch);
            sp.ctx.imageSmoothingQuality = "high";
            sp.ctx.drawImage(c._img, frame * c.fw, 0, c.fw, c.fh, 0, 0, sp.cw, sp.ch);
        }
    }
    function place(sp, c, x, y, mirror) {               // anchor at document point (x, y)
        var tx = x - c.anchor[0] / PPE * env.fs, ty = y - c.anchor[1] / PPE * env.fs;
        var t = "translate(" + tx.toFixed(1) + "px," + ty.toFixed(1) + "px)" + (mirror ? " scaleX(-1)" : "");
        if (sp._t !== t) { sp._t = t; sp.w.style.transform = t; }
    }

    // ------------------------------------------------------------------ the text of the link line
    var measureCtx = null;
    var blockEls = (function () {
        var h = document.querySelector("h1"), els = [];
        if (h) els.push(h);
        var el = h && h.nextElementSibling;
        if (el && el !== row && el.tagName === "P") els.push(el);
        els.push(row);
        return els;
    })();
    function rowNodes() {                               // text nodes of the top block (h1, intro line, link line), in order
        var out = [];
        blockEls.forEach(function (el) {
            var w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
            while (w.nextNode()) out.push(w.currentNode);
        });
        return out;
    }
    function rowText() { return rowNodes().map(function (n) { return n.nodeValue; }).join(""); }
    function locate(i) {                                // block character index -> {node, off}
        var nodes = rowNodes();
        for (var k = 0; k < nodes.length; k++) {
            var len = nodes[k].nodeValue.length;
            if (i < len) return { node: nodes[k], off: i };
            i -= len;
        }
        return null;
    }
    function glyphRect(i) {                             // viewport rect + font info of one character
        var loc = locate(i);
        if (!loc) return null;
        var r = document.createRange();
        r.setStart(loc.node, loc.off);
        r.setEnd(loc.node, loc.off + 1);
        var rects = r.getClientRects();
        if (!rects.length) return null;
        var cs = getComputedStyle(loc.node.parentNode);
        var ctx = measureCtx || (measureCtx = document.createElement("canvas").getContext("2d"));
        ctx.font = cs.fontStyle + " " + cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
        var ch = loc.node.nodeValue.charAt(loc.off), m = ctx.measureText(ch);
        return { rc: rects[0], ch: ch, m: m, cs: cs, fs: parseFloat(cs.fontSize), loc: loc };
    }

    // ------------------------------------------------------------------ measuring the real layout
    function measure() {
        var cs = getComputedStyle(link), fs = parseFloat(cs.fontSize);
        var base = rowText().indexOf("Digital");
        if (base < 0) return null;
        var sx = window.scrollX, sy = window.scrollY, e = { fs: fs, base: base, letters: [] };
        CFG.flowers.letters.forEach(function (rel) {
            var g = glyphRect(base + rel);
            if (!g) { e.letters.push(null); return; }
            var baseline = g.rc.top + sy + (g.m.fontBoundingBoxAscent || fs * 0.9);
            var top = baseline - g.m.actualBoundingBoxAscent;
            e.letters.push({ x: g.rc.left + sx + g.rc.width * (g.ch === "d" ? 0.78 : 0.5),
                             y: g.ch === "i" ? top + fs * 0.07 : top + fs * 0.02 });
        });
        var sr = slot.getBoundingClientRect();
        e.homeX = sr.left + sx + sr.width / 2;
        e.homeY = sr.bottom + sy;
        // the part of the line he can walk on: all text rects of the row that overlap the slot's vertical middle
        var mid = (sr.top + sr.bottom) / 2, lo = Infinity, hi = -Infinity, rg = document.createRange();
        rg.selectNodeContents(row);
        Array.prototype.forEach.call(rg.getClientRects(), function (q) {
            if (q.width > 1 && q.top < mid && q.bottom > mid) { lo = Math.min(lo, q.left); hi = Math.max(hi, q.right); }
        });
        e.lineL = (isFinite(lo) ? lo : sr.left) + sx;
        e.lineR = (isFinite(hi) ? hi : sr.right + 100) + sx;
        e.mid = (sr.top + sr.bottom) / 2 + sy;
        return e;
    }
    function remeasure() {
        var e = measure();
        if (!e) return false;
        env = e;
        gnomeLayer.style.fontSize = flowerLayer.style.fontSize = fxLayer.style.fontSize = e.fs + "px";
        flowers.forEach(function (f) { f.pt = e.letters[f.k]; });
        return true;
    }

    // ------------------------------------------------------------------ stolen letters
    function flowerIdx() { return flowers.map(function (f) { return env.base + CFG.flowers.letters[f.k]; }); }
    function glyphPt(i) {                               // ground point of a glyph: bottom centre on the baseline
        var g = glyphRect(i);
        if (!g) return null;
        return { x: g.rc.left + window.scrollX + g.rc.width / 2, y: g.rc.top + window.scrollY + (g.m.fontBoundingBoxAscent || g.fs * 0.9) };
    }
    function glyphCandidates() {                        // letters (without a flower), "." and "·" of the top block near his home
        var txt = rowText(), out = [], taken = flowerIdx(), maxD = CFG.steal.maxDistEm * env.fs;
        for (var i = 0; i < txt.length; i++) {
            var ch = txt.charAt(i);
            if (!/[A-Za-z\u00b7.]/.test(ch) || taken.indexOf(i) >= 0) continue;
            var pt = glyphPt(i);
            if (!pt || Math.hypot(pt.x - env.homeX, pt.y - env.homeY) > maxD) continue;
            out.push({ idx: i, x: pt.x, y: pt.y });
        }
        return out;
    }
    function takeGlyph(idx) {                           // real glyph -> transparent, floating clone takes its place
        var g = glyphRect(idx);
        if (!g) return null;
        var r = document.createRange();
        r.setStart(g.loc.node, g.loc.off);
        r.setEnd(g.loc.node, g.loc.off + 1);
        var sp = document.createElement("span");
        r.surroundContents(sp);
        var color = g.cs.color;
        sp.style.color = "transparent";
        var label = null, inLink = link.contains(sp);
        if (inLink) {
            label = link.getAttribute("aria-label");
            link.setAttribute("aria-label", link.textContent.replace(/\s+/g, " ").trim());
        }
        var cl = document.createElement("span");
        cl.setAttribute("aria-hidden", "true");
        cl.textContent = g.ch;
        cl.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;white-space:pre;line-height:1;display:none;";
        cl.style.fontFamily = g.cs.fontFamily;
        cl.style.fontSize = g.cs.fontSize;
        cl.style.fontWeight = g.cs.fontWeight;
        cl.style.fontStyle = g.cs.fontStyle;
        cl.style.color = color;
        fxLayer.appendChild(cl);
        var asc = g.m.fontBoundingBoxAscent || g.fs * 0.9, desc = g.m.fontBoundingBoxDescent || g.fs * 0.2;
        var w = cl.offsetWidth || g.rc.width, baseOff = (g.fs - (asc + desc)) / 2 + asc;
        cl.style.transformOrigin = (w / 2).toFixed(1) + "px " + baseOff.toFixed(1) + "px";
        return { idx: idx, span: sp, clone: cl, w: w, baseOff: baseOff, fs: g.fs,
                 label: label, inLink: inLink, shown: false };
    }
    function returnGlyph() {
        var st = S.stolen;
        if (!st) return;
        st.clone.remove();
        st.span.style.color = "";
        var p = st.span.parentNode;
        if (p) { p.replaceChild(document.createTextNode(st.span.textContent), st.span); p.normalize(); }
        if (st.inLink) { if (st.label === null) link.removeAttribute("aria-label"); else link.setAttribute("aria-label", st.label); }
        S.stolen = null;
        S.caught = false;
        S.giveAt = Infinity;
    }

    // ------------------------------------------------------------------ actions
    function flowerCount() { return flowers.length + S.seeds.length; }
    function wiltDelay() { return CFG.flowers.wiltAfterMs ? rrr(CFG.flowers.wiltAfterMs) : Infinity; }
    function wiltedFlower() {
        for (var i = 0; i < flowers.length; i++) if (flowers[i].state === "wilted") return flowers[i];
        return null;
    }
    function weightOf(a) {
        var w = a.weight;
        if (w && typeof w === "object") w = w.byFlowers[Math.min(flowerCount(), w.byFlowers.length - 1)];
        return w;
    }
    function actByName(n) {
        var a = null;
        CFG.actions.forEach(function (x) { if (x.name === n) a = x; });
        return a;
    }
    function stepClip(s) { return s.clip || (s.walk || s.wander ? CFG.walk.clip : s.sit ? "sit" : null); }
    function clipNames(a) {
        var names = [];
        a.steps.forEach(function (st) { var n = stepClip(st); if (n) names.push(n); if (st.wander) names.push("look", "peek"); });
        if (a.needs === "flowerSlot") names.push(CFG.flowers.grow);
        if (a.roam) { var R = CFG.roam; [R.away, R.toward, R.turn, R.turnBack, R.shadow].forEach(function (n) { if (CLIPS[n]) names.push(n); }); }
        return names;
    }
    function usable(a, mustBeReady) {                   // possible now (state + clips exist); optionally all sheets loaded
        if (a.needs === "flowerSlot" && flowerCount() >= CFG.flowers.letters.length) return false;
        if (a.needs === "flowerWilted" && !wiltedFlower()) return false;
        if (a.needs === "noStolen") {
            if (S.stolen || FORCED) return false;
            var gb = actByName("giveback"), gl = actByName("guilty");
            if (!gb || !usable0(gb)) return false;
            if (mustBeReady && (!allReady(gb) || (gl && !allReady(gl)))) return false;
        }
        if (a.needs === "stolen" && !S.stolen) return false;
        if (!usable0(a)) return false;
        if (mustBeReady) {
            var names = clipNames(a);
            for (var j = 0; j < names.length; j++) if (CLIPS[names[j]] && !clip(names[j])) return false;
        }
        return true;
    }
    function allReady(a) {                              // every sheet of the action is loaded (missing optional clips do not count)
        var names = clipNames(a);
        for (var j = 0; j < names.length; j++) if (CLIPS[names[j]] && !clip(names[j])) return false;
        return true;
    }
    function usable0(a) {                               // every non-optional clip exists
        for (var i = 0; i < a.steps.length; i++) {
            var s = a.steps[i], n = stepClip(s);
            if (n && !s.optional && !CLIPS[n]) return false;
        }
        if (a.needs === "flowerSlot" && !CLIPS[CFG.flowers.grow]) return false;
        return true;
    }
    function pickAction(mustBeReady) {
        var cur = S.act && S.act.name;
        var list = CFG.actions.filter(function (a) { return a.name !== S.last && a.name !== cur && usable(a, mustBeReady) && weightOf(a) > 0; });
        if (!list.length) return null;
        var sum = 0;
        list.forEach(function (a) { sum += weightOf(a); });
        var r = rnd() * sum;
        for (var i = 0; i < list.length; i++) { r -= weightOf(list[i]); if (r <= 0) return list[i]; }
        return list[list.length - 1];
    }
    function queueNext() {                              // choose the next action one turn ahead and fetch only its sheets
        var a = S.stolen ? actByName("giveback") : pickAction(false);
        S.queued = a;
        if (a) prefetch(clipNames(a).concat(a.prefetch || []));
        if (S.stolen && actByName("guilty")) prefetch(clipNames(actByName("guilty")));
    }
    // ---- free roaming (top-down: the page is the ground)
    function textRects() {                               // rects of all text in the page, document coordinates
        var out = [], sx = window.scrollX, sy = window.scrollY, root = document.querySelector("main") || document.body;
        var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), rg = document.createRange();
        while (w.nextNode()) {
            var n = w.currentNode;
            if (!n.nodeValue.trim()) continue;
            rg.selectNodeContents(n);
            Array.prototype.forEach.call(rg.getClientRects(), function (q) {
                if (q.width > 1 && q.height > 1) out.push({ l: q.left + sx, t: q.top + sy, r: q.right + sx, b: q.bottom + sy });
            });
        }
        return out;
    }
    function freeAt(rects, x, y) {                       // is the body box of a gnome standing with feet at (x, y) free of text?
        var B = CFG.roam.bodyEm, fs = env.fs;
        var l = x - B[0] * fs, r = x + B[0] * fs, t = y - B[1] * fs, b = y + B[2] * fs;
        for (var i = 0; i < rects.length; i++) {
            var q = rects[i];
            if (q.r > l && q.l < r && q.b > t && q.t < b) return false;
        }
        return true;
    }
    function freeSpot(rects, from, taken) {
        var minD = (CFG.roam.minEm || 2.5), homeClr = (CFG.roam.homeClearEm || 2);              // random free standing spot in the visible area, within reach of `from`
        var fs = env.fs, m = CFG.roam.marginEm * fs, sx = window.scrollX, sy = window.scrollY, B = CFG.roam.bodyEm;
        var vw = document.documentElement.clientWidth, vh = window.innerHeight;
        var xl = sx + m + B[0] * fs, xr = sx + vw - m - B[0] * fs, yt = sy + m + B[1] * fs, yb = sy + vh - m;
        var maxR = CFG.roam.maxEm * fs;
        for (var k = 0; k < 60; k++) {
            var x = rr(Math.max(xl, from.x - maxR), Math.min(xr, from.x + maxR)), y = rr(Math.max(yt, from.y - maxR), Math.min(yb, from.y + maxR));
            if (!(x > xl && x < xr && y > yt && y < yb)) continue;
            if (Math.hypot(x - from.x, y - from.y) < minD * fs || Math.hypot(x - env.homeX, y - env.homeY) < homeClr * fs) continue;
            if (!freeAt(rects, x, y)) continue;
            var ok = true;
            taken.forEach(function (q) { if (Math.hypot(q.x - x, q.y - y) < 2 * fs) ok = false; });
            if (ok) return { x: x, y: y };
        }
        return null;
    }
    function standPt(c, pt) {                            // feet position so that the clip's target point lies on pt (pt.y missing: his home row)
        var t = c.target || [c.anchor[0] + 92, c.anchor[1] - 73];
        return { x: pt.x - (t[0] - c.anchor[0]) / PPE * env.fs,
                 y: pt.y === undefined ? env.homeY : pt.y - (t[1] - c.anchor[1]) / PPE * env.fs };
    }
    function airStart(c) {
        var e = c.events && c.events.air;
        return e && typeof e[0] === "number" ? Math.max(1, Math.min(c.seq.length - 1, e[0])) : Math.max(1, c.seq.length >> 1);
    }
    function build(a, start) {
        var fs = env.fs, segs = [], t = 0, st = { x: start ? start.x : env.homeX, y: start ? start.y : env.homeY, view: "front", mirror: start ? !!start.mirror : false }, target = null, wf = null, glyph = null;
        var stepOff = 0, rects = null, taken = [], R = CFG.roam;
        if (a.needs === "flowerSlot") target = env.letters[flowerCount()];
        if (a.needs === "flowerWilted") { wf = wiltedFlower(); target = wf && wf.pt; }
        if (a.pick === "glyph") {
            var cands = glyphCandidates();
            if (!cands.length) return null;
            glyph = cands[Math.floor(rnd() * cands.length)];
            target = { x: glyph.x, y: glyph.y };
        }
        if (a.needs === "stolen") {
            var gp = glyphPt(S.stolen.idx);
            if (!gp) return null;
            glyph = { idx: S.stolen.idx };
            target = gp;
        }
        if (a.needs && a.needs !== "noStolen" && !target) return null;
        function add(seg) { seg.t0 = t; seg.t1 = t + seg.dur; seg.fired = seg.fired || {}; t = seg.t1; segs.push(seg); }
        function turnTo(view) {                            // front <-> back through turn / turn-back, swapped at the airborne frame
            if (st.view === view) return;
            var c1 = clip(view === "back" ? R.turn : R.turnBack), c2 = clip(view === "back" ? R.turnBack : R.turn);
            st.view = view;
            if (!c1 || !c2 || c1.placeholder || c2.placeholder) return;
            var n = c1.seq.length, m = airStart(c1);
            add({ type: "clip", clip: c1, lo: 0, hi: m, dur: m * 1000 / c1.fps, x0: st.x, y0: st.y, x1: st.x, y1: st.y });
            add({ type: "clip", clip: c2, lo: m, hi: n, dur: (n - m) * 1000 / c2.fps, x0: st.x, y0: st.y, x1: st.x, y1: st.y });
        }
        function leg(x1, y1, forced, rateOv) {                     // straight walk in the floor plane
            var dx = x1 - st.x, dy = y1 - st.y, dist = Math.hypot(dx, dy), c, arr, dom, view = "front";
            if (dist < 0.05 * fs) return;
            if (forced) { c = clip(forced); arr = c && c.dx; dom = dist; }
            else if (Math.abs(dy) > Math.abs(dx)) {
                c = clip(dy < 0 ? R.away : R.toward);
                if (c && c.dy && dispTotal(c.dy)) { arr = c.dy; dom = Math.abs(dy); if (dy < 0 && !c.placeholder) view = "back"; }
                else { c = clip(CFG.walk.clip); arr = c && c.dx; dom = dist; }
            } else { c = clip(CFG.walk.clip); arr = c && c.dx; dom = Math.abs(dx); }
            if (!c) return;
            turnTo(view);
            var cyc = Math.abs(dispTotal(arr)) * fs, seg;
            if (arr && cyc > 0) {
                if (dom < 0.3 * cyc) { st.x = x1; st.y = y1; return; }
                var n = Math.max(1, Math.round(dom / cyc));
                var rate = rateOv || (CFG.walkRate && CFG.walkRate[c.name]) || 1;
                seg = { type: "walk", clip: c, arr: arr, sgn: dispTotal(arr) < 0 ? -1 : 1, scale: dom / (n * cyc), dom: dom, rate: rate, dur: n * clipMs(c) / rate };
            } else {
                seg = { type: "walk", clip: c, scale: 0, dom: dom, dur: Math.max(80, dist / fs / CFG.walk.speedEmPerS * 1000) };
            }
            seg.x0 = st.x; seg.y0 = st.y; seg.x1 = x1; seg.y1 = y1; seg.mirror = dx < 0;
            add(seg);
            st.x = x1; st.y = y1; st.mirror = seg.mirror;
        }
        function clipStep(s) {
            var c = clip(s.clip);
            if (!c) return !!s.optional;
            turnTo("front");
            var mx = dispTotal(c.dx) * fs * (s.reverse ? -1 : 1), my = dispTotal(c.dy) * fs * (s.reverse ? -1 : 1);
            add({ type: "clip", clip: c, mirror: st.mirror, rev: !!s.reverse, x0: st.x, y0: st.y, x1: st.x + mx, y1: st.y + my, dur: clipMs(c),
                  ev: s.onEvent || null, flower: wf, pt: target, glyph: glyph });
            if (s.clip === CFG.walk.stepout) stepOff += mx;
            st.x += mx; st.y += my;
            return true;
        }
        for (var i = 0; i < a.steps.length; i++) {
            var s = a.steps[i];
            if (s.wander) {
                rects = rects || textRects();
                var cnt = s.wander[0] + Math.floor(rnd() * (s.wander[1] - s.wander[0] + 1));
                for (var k = 0; k < cnt; k++) {
                    var sp = freeSpot(rects, st, taken);
                    if (!sp) break;
                    taken.push(sp);
                    leg(sp.x, sp.y);
                    var r = rnd();
                    if (!CLIPS.peek) r = r * 0.55 / 0.75;
                    if (r < 0.55) clipStep({ clip: "look", optional: true });
                    else if (r < 0.75) clipStep({ clip: "peek", optional: true });
                }
            } else if (s.sit) {
                var sc = clip("sit");
                if (!sc) continue;
                turnTo("front");
                var nn = sc.seq.length, lp = sc.events && sc.events.loop, l0 = lp && typeof lp[0] === "number" ? lp[0] : nn >> 1;
                var l1 = lp && typeof lp[1] === "number" ? lp[1] : nn - 1, hold = rr(s.sit[0], s.sit[1]);
                add({ type: "sit", clip: sc, l0: l0, l1: l1, down: l0 * 1000 / sc.fps, hold: hold, dur: 2 * l0 * 1000 / sc.fps + hold,
                      x0: st.x, y0: st.y, x1: st.x, y1: st.y });
            } else if (s.walk) {
                if (s.walk === "home") leg(env.homeX + stepOff, env.homeY, s.clip, s.rate);
                else if (s.walk === "target") { var sp2 = standPt(clip(a.stand), target); leg(sp2.x, sp2.y, s.clip, s.rate); }
                else if (s.walk === "near") {             // normal walk to a point sneakLastEm before the stand point
                    var sp4 = standPt(clip(a.stand), target), ddx = sp4.x - st.x, ddy = sp4.y - st.y, dd = Math.hypot(ddx, ddy);
                    var keep = CFG.steal.sneakLastEm * fs;
                    if (dd > keep * 1.5) leg(sp4.x - ddx / dd * keep, sp4.y - ddy / dd * keep);
                }
                else if (s.walk === "free") {
                    rects = rects || textRects();
                    var sp3 = freeSpot(rects, st, taken);
                    if (sp3) { taken.push(sp3); leg(sp3.x, sp3.y); }
                }
            } else if (s.clip) {
                if (!clipStep(s)) return null;
            }
        }
        turnTo("front");
        return segs.length ? segs : null;
    }
    function startAction(a) {
        if (!remeasure()) return false;
        var segs = build(a);
        if (!segs) return false;
        S.mode = "action"; S.act = a; S.segs = segs; S.t0 = clock; S.blinkPlay = null;
        S.greet = null;                                  // any action (also a hover wave) replaces the greeting
        log(a.name);
        document.documentElement.dataset.gnomeSegs = segs.map(function (q) { return q.clip.name + ":" + Math.round(q.t0) + "-" + Math.round(q.t1); }).join(" ");
        return true;
    }
    function endAction() {
        var name = S.act && S.act.name;
        if (name) S.last = name;
        S.mode = "idle"; S.act = null; S.segs = null;
        S.nextAt = clock + rrr(CFG.idleEveryMs);
        if (name === "steal" && S.stolen) {
            S.whistleT0 = clock;
            S.noteAt = clock + 600;
            S.giveAt = S.debugCaught ? clock + 2000 : clock + rrr(CFG.steal.giveBackAfterMs);
        }
        if (frozen) S.nextAt = Infinity;
        else if (!S.queued) queueNext();
        if (S.stolen && !S.queued) queueNext();
    }

    // ------------------------------------------------------------------ flowers
    function newFlower(k, pt, state) {
        var f = { k: k, pt: pt, sp: mkSprite(flowerLayer), state: state, t0: clock };
        f.sp.w.style.visibility = "hidden";
        flowers.push(f);
        return f;
    }
    var HANDLERS = {
        growFlower: function () {
            var k = flowerCount();
            newFlower(k, env.letters[k], "grow").t0 = clock + 160;
            if (S.nextWiltAt === null) S.nextWiltAt = clock + wiltDelay();
        },
        perkFlower: function (seg) {
            if (seg.flower) { seg.flower.state = "perk"; seg.flower.t0 = clock + 200; }
        },
        stealGlyph: function (seg) {
            if (S.stolen || !seg.glyph) return;
            S.stolen = takeGlyph(seg.glyph.idx);
        },
        releaseGlyph: function () { returnGlyph(); },
        plantSeed: function (seg) {
            var c = seg.clip, sf = c.seed_from || [c.anchor[0], c.anchor[1] - 60], k = flowerCount();
            if (!env.letters[k]) return;
            var sp = mkSprite(fxLayer);
            S.seeds.push({ sp: sp, k: k, t0: clock,
                           from: { x: pose.x + (sf[0] - c.anchor[0]) / PPE * env.fs, y: pose.y + (sf[1] - c.anchor[1]) / PPE * env.fs } });
        }
    };
    function updateFlowers() {
        var F = CFG.flowers;
        flowers.forEach(function (f) {
            var c, lt = clock - f.t0;
            if (f.state === "grow") {
                c = clip(F.grow);
                if (c && lt >= clipMs(c)) { f.state = "open"; f.t0 = clock; if (S.nextWiltAt === null) S.nextWiltAt = clock + wiltDelay(); }
            } else if (f.state === "wilt") {
                c = clip(F.wilt);
                if (!c || lt >= clipMs(c)) f.state = "wilted";
            } else if (f.state === "perk") {
                c = clip(F.perk);
                if (!c || lt >= clipMs(c)) { f.state = "open"; f.t0 = clock; S.nextWiltAt = clock + wiltDelay(); }
            }
        });
        if (S.nextWiltAt !== null && clock >= S.nextWiltAt - 10000) prefetch([F.wilt, F.perk, "water"]);
        if (S.nextWiltAt !== null && clock >= S.nextWiltAt && clip(F.wilt) && clip(F.perk) && !wiltedFlower()) {
            var open = flowers.filter(function (f) { return f.state === "open"; });
            if (open.length) {
                var f = open[Math.floor(rnd() * open.length)];
                f.state = "wilt"; f.t0 = clock; S.nextWiltAt = null;
            } else S.nextWiltAt = clock + 5000;
        }
    }
    function drawFlowers() {
        var F = CFG.flowers;
        flowers.forEach(function (f) {
            if (!f.pt) return;
            var name = f.state === "grow" ? F.grow : f.state === "perk" ? F.perk : f.state === "open" ? F.grow : F.wilt;
            var c = clip(name);
            if (!c) return;                              // not decoded yet: the canvas keeps what it shows
            var lt = clock - f.t0, idx;
            if (lt < 0) { f.sp.w.style.visibility = "hidden"; return; }
            if (f.state === "open" || f.state === "wilted") idx = c.seq[c.seq.length - 1];
            else idx = c.seq[seqPos(c, lt)];
            f.sp.w.style.visibility = "visible";
            paint(f.sp, c, idx);
            place(f.sp, c, f.pt.x, f.pt.y, false);
        });
    }

    // ------------------------------------------------------------------ pose of the character
    var pose = { c: null, frame: 0, x: 0, y: 0, mirror: false, eyes: null };
    function restPose(p) {
        var c = clip(CFG.restClip), pos = 0;
        if (S.stolen && clip(CFG.steal.whistle)) {        // whistling innocently while the letter is hidden
            c = clip(CFG.steal.whistle);
            pos = seqPos(c, clock - S.whistleT0);
        } else if (CFG.track && clip(CFG.track.clip) && S.leanF >= 0 && !(S.blinkPlay && S.leanF === leanMid(clip(CFG.track.clip)) && clip(BL.clip))) {
            c = clip(CFG.track.clip);
            pos = Math.max(0, c.seq.indexOf(S.leanF));
            if (S.blinkPlay) S.blinkPlay = null;
        } else if (S.blinkPlay && clip(BL.clip)) {
            var bc = clip(BL.clip), bl = clock - S.blinkPlay.t0, per = clipMs(bc);
            if (bl < per) { c = bc; pos = seqPos(bc, bl); }
            else if (S.blinkPlay.n > 1 && bl >= per + 110 && bl < 2 * per + 110) { c = bc; pos = seqPos(bc, bl - per - 110); }
            else if (bl >= (S.blinkPlay.n > 1 ? 2 * per + 110 : per)) S.blinkPlay = null;
        }
        p.c = c; p.pos = pos;
    }
    function leanMid(c) { return (c.frames - 1) >> 1; }
    function updateTrack() {                              // pick the lean frame from the pointer direction, one frame per stepMs
        var T = CFG.track, c = clip(T.clip);
        if (!c) return;
        var mid = leanMid(c), target = mid, fs = env.fs;
        if (S.ptr && !S.touch) {
            var dx = S.ptr.x - env.homeX, dy = S.ptr.y - (env.homeY - 1.2 * fs);
            if (Math.hypot(dx, dy) <= T.farEm * fs) {
                var ang = Math.atan2(dx, Math.max(Math.abs(dy), 1.5 * fs)) * 180 / Math.PI;
                ang = Math.max(-30, Math.min(30, ang));
                target = mid + Math.round(ang / (30 / mid));
            }
        }
        if (S.leanF < 0) { S.leanF = mid; S.leanT = clock; }
        if (clock - S.leanT >= T.stepMs && S.leanF !== target) { S.leanF += S.leanF < target ? 1 : -1; S.leanT = clock; }
    }
    // ---- shy: hide when the pointer comes close, peek out again after it has left
    function shyDist() {
        if (!S.ptr || !pose.c) return Infinity;
        return Math.hypot(S.ptr.x - pose.x, S.ptr.y - (pose.y - 0.4 * env.fs));
    }
    function shyStep() {
        var Y = CFG.shy, near = shyDist() < Y.radiusEm * env.fs;
        if (S.ptr && S.ptr.touch && clock > S.ptr.until) { S.ptr = null; near = false; }
        if (S.mode === "shy") {
            var sh = S.shy;
            if (near) { sh.leaveAt = null; return true; }
            if (sh.leaveAt === null) sh.leaveAt = clock + rrr(Y.leaveMs);
            if (clock >= sh.leaveAt) {
                var a = { name: "unshy", steps: [{ clip: Y.peek, optional: true }, { walk: "home" }] };
                S.shy = null;
                var segs = build(a, { x: sh.x, y: sh.y, mirror: sh.mirror });
                if (segs) { S.mode = "action"; S.act = a; S.segs = segs; S.t0 = clock; log("unshy"); }
                else { S.mode = "idle"; S.segs = null; S.act = null; }
                S.nextAt = clock + rrr(CFG.idleEveryMs);
            }
            return true;
        }
        if (near && (S.mode === "idle" || S.mode === "action") && clip(Y.clip)) {
            var hc = clip(Y.clip);
            S.shy = { x: pose.x, y: pose.y, mirror: pose.mirror, leaveAt: null };
            S.mode = "shy"; S.act = { name: "hide" }; S.blinkPlay = null;
            S.segs = [{ t0: 0, t1: Infinity, dur: Infinity, type: "clip", clip: hc, mirror: pose.mirror, x0: pose.x, y0: pose.y, x1: pose.x, y1: pose.y, fired: {} }];
            S.t0 = clock;
            log("hide");
            return true;
        }
        return false;
    }
    // ---- trail: a fading shiny line on the ground behind a crawling character (canvas below the text)
    function trailStep() {
        var T = CFG.trail;
        if (!trailCv) return;
        if (S.mode === "action" && S.segs) {
            var p = currentPose(), c = p.c;
            var seg = null, lt0 = clock - S.t0;
            for (var i = 0; i < S.segs.length; i++) if (lt0 < S.segs[i].t1 || i === S.segs.length - 1) { seg = S.segs[i]; break; }
            if (seg && seg.type === "walk") {
                var tp = c.trail || [c.anchor[0] - 20, c.anchor[1]], sd = p.mirror ? -1 : 1;
                var q = { x: p.x + sd * (tp[0] - c.anchor[0]) / PPE * env.fs, y: p.y + (tp[1] - c.anchor[1]) / PPE * env.fs, t: clock, brk: false };
                var last = S.trail[S.trail.length - 1], gap = clock - (S.trailTick || -1e9) > 150;
                S.trailTick = clock;
                if (!last) S.trail.push(q);
                else if (gap || Math.hypot(q.x - last.x, q.y - last.y) > 2) { q.brk = gap; S.trail.push(q); }
            }
        }
        while (S.trail.length && clock - S.trail[0].t > T.fadeMs) S.trail.shift();
        if (!S.trail.length && !S.trailDirty) return;
        S.trailDirty = S.trail.length > 0;
        var g = trailCv.getContext("2d");
        g.clearRect(0, 0, trailCv.width, trailCv.height);
        g.lineCap = "round"; g.lineJoin = "round";
        for (var pass = 0; pass < 2; pass++) {
            g.lineWidth = env.fs * T.widthEm * (pass ? 0.4 : 1);
            for (var k = 1; k < S.trail.length; k++) {
                var a = S.trail[k - 1], b = S.trail[k];
                if (b.brk) continue;
                var al = (1 - (clock - b.t) / T.fadeMs) * (pass ? 0.7 : 0.45);
                g.strokeStyle = pass ? "rgba(255,255,255," + al.toFixed(3) + ")" : "rgba(" + T.color.join(",") + "," + al.toFixed(3) + ")";
                g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke();
            }
        }
    }
    // ---- plant: a seed flies on an arc to a letter, then the seedling grows there
    function seedStep() {
        for (var i = S.seeds.length - 1; i >= 0; i--) {
            var sd = S.seeds[i], u = (clock - sd.t0) / CFG.plant.flyMs, c = clip(CFG.plant.seed);
            if (u >= 1) {
                sd.sp.w.remove(); S.seeds.splice(i, 1);
                var pt = env.letters[sd.k];
                if (pt) newFlower(sd.k, pt, "grow").t0 = clock;
            } else if (c) {
                var to = env.letters[sd.k] || sd.from;
                paint(sd.sp, c, 0);
                place(sd.sp, c, sd.from.x + (to.x - sd.from.x) * u, sd.from.y + (to.y - sd.from.y) * u - 4 * CFG.plant.arcEm * env.fs * u * (1 - u), false);
            }
        }
    }
    var trailCv = null;
    var lastSeg = null;
    function currentPose() {
        var p = pose, em = env.fs, c, lt, pos;
        p.x = env.homeX; p.y = env.homeY; p.mirror = false;
        var seg = null;
        if (S.segs && (S.mode === "action" || S.mode === "sleep" || S.mode === "wake" || S.mode === "shy")) {
            var lt0 = clock - S.t0, i;
            for (i = 0; i < S.segs.length; i++) { if (lt0 < S.segs[i].t1 || i === S.segs.length - 1) { seg = S.segs[i]; break; } }
            if (seg) {
                if (S.mode === "sleep" || S.mode === "wake") { seg.x0 = seg.x1 = env.homeX; seg.y0 = seg.y1 = env.homeY; }
                c = seg.clip;
                lt = Math.max(0, Math.min(lt0, seg.t1) - seg.t0);
                p.x = seg.x0; p.y = seg.y0;
                if (seg.type === "walk") {
                    var lr = lt * (seg.rate || 1);
                    var u = seg.scale ? Math.min(1, Math.max(0, seg.sgn * disp(seg.arr, c, lr, false) * seg.scale * em / seg.dom)) : Math.min(1, lt / Math.max(1, seg.dur));
                    p.x = seg.x0 + (seg.x1 - seg.x0) * u;
                    p.y = seg.y0 + (seg.y1 - seg.y0) * u;
                    p.mirror = !!seg.mirror;
                    pos = seqPos(c, lr);
                } else if (seg.type === "sit") {
                    var n = c.seq.length, ll = seg.l1 - seg.l0 + 1, stepIdx = Math.floor(lt * c.fps / 1000);
                    if (lt < seg.down) pos = Math.min(stepIdx, seg.l0 - 1);
                    else if (lt < seg.down + seg.hold) pos = seg.l0 + (Math.floor((lt - seg.down) * c.fps / 1000)) % ll;
                    else pos = Math.max(0, seg.l0 - 1 - Math.floor((lt - seg.down - seg.hold) * c.fps / 1000));
                } else if (seg.hi !== undefined) {
                    pos = seg.lo + Math.min(Math.floor(lt * c.fps / 1000), seg.hi - seg.lo - 1);
                } else {
                    p.mirror = !!seg.mirror;
                    p.x = seg.x0 + disp(c.dx, c, lt, seg.rev) * em;
                    p.y = seg.y0 + disp(c.dy, c, lt, !!seg.rev) * em;
                    pos = seqPos(c, lt, seg.rev);
                    if (seg.ev && c.events) {
                        for (var name in seg.ev) {
                            var evr = c.events[name];
                            if (typeof evr === "number") evr = [evr, evr];
                            if (seg.fired[name] || !evr || typeof evr[0] !== "number") continue;
                            if (seg.rev ? pos <= evr[0] : pos >= evr[0]) { seg.fired[name] = true; HANDLERS[seg.ev[name]](seg); }
                        }
                    }
                }
            }
        }
        if (!seg) { restPose(p); c = p.c; pos = p.pos; }
        if (S.jump && clock < S.jump.t1) {                // little startled jump when he wakes without a painted clip
            var uu = (clock - S.jump.t0) / (S.jump.t1 - S.jump.t0);
            p.y -= Math.sin(Math.PI * uu) * 0.3 * env.fs;
        }
        p.gy = p.y;                                       // ground y (shadow)
        p.c = c;
        p.frame = c.seq[pos];
        p.eyes = c.eyes && c.eyes[p.frame];
        p.hold = c.hold ? c.hold[p.frame] : null;
        return p;
    }

    // ------------------------------------------------------------------ rendering
    function draw() {
        var p = currentPose();
        if (!p.c || !p.c._img) return false;                 // cannot happen: only ready clips are ever chosen
        var shc = clip(CFG.roam.shadow);
        if (shc) {                                            // soft shadow on the ground under his feet (stays down when he hops)
            if (shadow.w.style.visibility !== "visible") shadow.w.style.visibility = "visible";
            paint(shadow, shc, 0);
            place(shadow, shc, p.x, p.gy, false);
        }
        paint(gs, p.c, p.frame);
        place(gs, p.c, p.x, p.y, p.mirror);
        if (Q.has("dbg")) document.documentElement.dataset.gnomePos = Math.round(p.x - window.scrollX) + "," + Math.round(p.y - window.scrollY) + "," + S.mode + "," + S.leanF + "," + S.trail.length;
        var on = false, i, k;
        if (p.eyes && S.lids.length) for (i = 0; i < S.lids.length; i++) if (clock >= S.lids[i][0] && clock < S.lids[i][1]) on = true;
        for (k = 0; k < 2; k++) {
            var L = gs.lids[k];
            if (on) {
                var r = (p.c.eye_r || 2.6) / PPE, ex = p.eyes[k];
                L.style.cssText = "position:absolute;border-radius:50%;pointer-events:none;background:" + (p.c.skin || "#f0b894") +
                    ";width:" + 2 * r + "em;height:" + 1.5 * r + "em;left:" + (ex[0] / PPE - r) + "em;top:" + (ex[1] / PPE - r * 0.75) + "em;";
            } else if (L.style.display !== "none") L.style.display = "none";
        }
        // the stolen letter floats between his hands (or is hidden behind his back)
        var st = S.stolen;
        if (st) {
            var SC = CFG.steal, X, Y, k, rot = 0, parent;
            if (p.hold) {                                 // in his hands: in front of him, bigger the higher it is
                var hx = p.hold[0] - p.c.anchor[0];
                if (p.mirror) hx = -hx;
                X = p.x + hx / PPE * env.fs; Y = p.y + (p.hold[1] - p.c.anchor[1]) / PPE * env.fs;
                var kBig = SC.bigScale * env.fs / (st.fs || env.fs);
                k = 1 + (kBig - 1) * Math.max(0, Math.min(1, (p.c.anchor[1] - p.hold[1]) / SC.liftPx));
                parent = fxLayer;
            } else {                                      // hidden: big, tilted, sticking out behind his shoulder
                var B = SC.behind, side = p.mirror ? -1 : 1;
                X = p.x + side * B.dxEm * env.fs; Y = p.y + B.dyEm * env.fs;
                k = SC.bigScale * env.fs / (st.fs || env.fs);
                rot = side * (B.rotDeg + B.wobbleDeg * Math.sin(clock / B.wobbleMs * 2 * Math.PI));
                parent = behindLayer;
            }
            if (st.clone.parentNode !== parent) parent.appendChild(st.clone);
            st.clone.style.transform = "translate(" + (X - st.w / 2).toFixed(1) + "px," + (Y - st.baseOff).toFixed(1) + "px)" +
                " rotate(" + rot.toFixed(1) + "deg) scale(" + k.toFixed(3) + ")";
            if (!st.shown) { st.shown = true; st.clone.style.display = "block"; }
        }
        drawFlowers();
        drawParticles();
        return true;
    }
    function drawParticles() {
        for (var j = zEls.length - 1; j >= 0; j--) {
            var z = zEls[j], zt = (clock - z.t0) / z.life, zc = clip(z.clip);
            if (zt >= 1 || !zc) { z.sp.w.remove(); zEls.splice(j, 1); continue; }
            paint(z.sp, zc, 0);
            var side = z.clip === CFG.sleep.particle ? 1 : 1;
            place(z.sp, zc, env.homeX + env.fs * (0.55 * side + 0.35 * zt + 0.12 * Math.sin(zt * 9 + z.ph)), env.homeY - env.fs * (1.7 + 1.1 * zt), false);
            z.sp.w.style.opacity = String(Math.min(1, zt * 5) * (1 - zt));
        }
    }
    function spawnParticle(name, life) {
        if (!clip(name)) return;
        var sp = mkSprite(fxLayer);
        sp.w.style.opacity = "0";
        zEls.push({ sp: sp, clip: name, t0: clock, ph: rnd() * 6, life: life });
    }

    // ------------------------------------------------------------------ the clock
    function sleepStart() {
        var sc = CFG.sleep, segs = [], t = 0;
        var en = clip(sc.enter), lp = clip(sc.loop);
        if (!lp) return false;
        if (en) { segs.push({ t0: 0, t1: clipMs(en), type: "clip", clip: en, x0: env.homeX, x1: env.homeX }); t = clipMs(en); }
        segs.push({ t0: t, t1: Infinity, type: "clip", clip: lp, x0: env.homeX, x1: env.homeX });
        S.mode = "sleep"; S.act = { name: "sleep" }; S.segs = segs; S.t0 = clock; S.zAt = clock + t + 800;
        log("sleep");
        return true;
    }
    function wake() {
        var sc = CFG.sleep, wc = clip(sc.wake);
        S.wakeReq = false;
        S.last = "sleep";
        if (wc) {
            S.mode = "wake"; S.act = { name: "wake" };
            S.segs = [{ t0: 0, t1: clipMs(wc), type: "clip", clip: wc, x0: env.homeX, x1: env.homeX }];
            S.t0 = clock;
            log("wake");
            S.nextAt = Infinity;
        } else {
            if (!sc.noJump) S.jump = { t0: clock, t1: clock + 350 };
            S.mode = "idle"; S.act = null; S.segs = null;
            log("wake");
            S.nextAt = clock + rrr(CFG.idleEveryMs);
        }
    }
    function startGiveBack() {
        var a = actByName(S.caught ? "giveback" : "guilty") || actByName("giveback");
        if (a && usable(a, true)) return startAction(a);
        var names = a ? clipNames(a) : [];
        var failed = !a || names.some(function (n) { return CLIPS[n] && CLIPS[n]._failed; });
        if (failed) returnGlyph();                       // he cannot walk back: the letter returns on its own
        else prefetch(names);
        return false;
    }
    function step(dt) {
        clock += dt;
        updateFlowers();
        // blink
        if (!BL.off && clock >= S.blinkAt && S.mode !== "sleep" && S.mode !== "shy") {
            var dbl = rnd() < BL.doubleChance;
            if (S.mode === "idle" && !S.stolen && clip(BL.clip) && !(CFG.track && S.leanF >= 0 && S.leanF !== leanMid(clip(CFG.track.clip) || { frames: 1 }))) S.blinkPlay = { t0: clock, n: dbl ? 2 : 1 };
            else if (BL.overlay) {
                S.lids = [[clock, clock + 170]];
                if (dbl) S.lids.push([clock + 300, clock + 470]);
            }
            S.blinkAt = clock + (dbl ? 470 : 0) + rrr(BLINK_EVERY);
        }
        if (S.lids.length && clock > S.lids[S.lids.length - 1][1]) S.lids = [];
        seedStep();
        if (CFG.trail) trailStep();
        if (CFG.shy && !frozen && S.mode !== "sleep" && shyStep()) return;
        if (CFG.track && S.mode === "idle") updateTrack();
        if (S.mode === "sleep") {
            if (S.wakeReq) { wake(); return; }
            if (clock >= S.zAt) { spawnParticle(CFG.sleep.particle, 4200); S.zAt = clock + CFG.sleep.zEveryMs; }
            return;
        }
        if (S.mode === "action" || S.mode === "wake") {
            if (clock - S.t0 >= S.segs[S.segs.length - 1].t1) {
                var wasWake = S.mode === "wake";
                endAction();
                if (wasWake) S.last = "sleep";
            }
            return;
        }
        // idle at home
        if (S.stolen && clip(CFG.steal.whistle) && clock >= S.noteAt) {
            spawnParticle(CFG.steal.note, 3200);
            S.noteAt = clock + CFG.steal.noteEveryMs;
        }
        if (!frozen && clock - S.lastActivity > CFG.sleep.afterMs - 12000) prefetch([CFG.sleep.enter, CFG.sleep.loop, CFG.sleep.particle, CFG.sleep.wake]);
        if (!frozen && clock - S.lastActivity > CFG.sleep.afterMs) { if (sleepStart()) return; }
        if (S.stolen) {                                  // nothing else happens while a letter is stolen
            if (!S.queued) queueNext();
            if ((S.caught || clock >= S.giveAt) && startGiveBack()) return;
            return;
        }
        if (frozen) return;
        if (S.greet && clock >= S.nextAt) {
            if (usable(S.greet, true) && startAction(S.greet)) { queueNext(); return; }
            if (clock < CFG.greet.giveUpMs) return;      // the sheet is still loading
            S.greet = null;
        }
        if (clock >= S.nextAt) {
            var a = S.queued && usable(S.queued, true) ? S.queued : pickAction(true);   // sheets of the queued action may still be loading
            S.queued = null;
            if (!a || !startAction(a)) { S.nextAt = clock + 700; if (!S.queued) queueNext(); }
            else queueNext();
        }
    }

    function forceAction(name) {
        if (name === "blink") { S.lids = [[clock, clock + 170]]; if (clip(BL.clip)) S.blinkPlay = { t0: clock, n: 1 }; S.blinkAt = Infinity; log("blink"); return; }
        if (name === "sleep") { remeasure(); sleepStart(); return; }
        if (name === "tend") {                              // demo: two flowers, one wilted
            remeasure();
            var f1 = newFlower(0, env.letters[0], "open"), f2 = newFlower(1, env.letters[1], "open");
            f1.t0 = f2.t0 = -1e6; f2.state = "wilted";
        }
        if (name === "caught") { S.debugCaught = true; name = "steal"; }
        var a = actByName(name);
        if (!a || !startAction(a)) document.documentElement.dataset.gnomeAct = "unavailable:" + name;
    }

    // ------------------------------------------------------------------ start
    function start() {
        if (!clip(CFG.restClip)) return;                     // no rest sheet: the static icon stays
        flowerLayer = mkLayer(10);
        behindLayer = mkLayer(15);                           // the stolen letter when it is behind his back
        gnomeLayer = mkLayer(20);                            // he is always on top of the text (flat ink on the ground)
        fxLayer = mkLayer(30);                               // held letter, notes, z
        document.documentElement.dataset.gnomeGaps = "0";
        env = { fs: parseFloat(getComputedStyle(link).fontSize) };
        shadow = mkSprite(gnomeLayer);
        shadow.w.style.visibility = "hidden";
        gs = mkSprite(gnomeLayer);
        gs.lids = [];
        for (var i = 0; i < 2; i++) { var L = document.createElement("div"); L.style.display = "none"; gs.w.appendChild(L); gs.lids.push(L); }
        if (!remeasure()) return;
        slot.style.visibility = "hidden";                    // the character sits in the slot now
        draw();
        var setPtr = function (e) {
            var touch = e.pointerType === "touch" || e.type === "touchstart";
            if (e.clientX === undefined) return;
            S.touch = touch;
            S.ptr = { x: e.clientX + window.scrollX, y: e.clientY + window.scrollY, touch: touch, until: clock + 900 };
        };
        window.addEventListener("pointermove", setPtr, { passive: true });
        window.addEventListener("mousemove", setPtr, { passive: true });
        window.addEventListener("pointerdown", setPtr, { passive: true });
        document.documentElement.addEventListener("mouseleave", function () { S.ptr = null; });
        if (CFG.trail) {
            trailCv = document.createElement("canvas");
            trailCv.style.cssText = "position:absolute;left:0;top:0;pointer-events:none;z-index:-1;";
            document.body.appendChild(trailCv);
            var sizeTrail = function () {
                trailCv.width = Math.max(document.documentElement.scrollWidth, window.innerWidth);
                trailCv.height = Math.max(document.documentElement.scrollHeight, window.innerHeight);
                S.trailDirty = true;
            };
            sizeTrail();
            window.addEventListener("resize", sizeTrail);
        }
        var activity = function () {
            S.lastActivity = clock;
            if (S.mode === "sleep") S.wakeReq = true;
        };
        ["mousemove", "scroll", "keydown", "touchstart", "pointerdown", "wheel"].forEach(function (ev) {
            window.addEventListener(ev, activity, { passive: true });
        });
        var caught = function () {                           // the visitor goes for the link while a letter is stolen
            activity();
            if (S.stolen) S.caught = true;
        };
        ["mouseenter", "focus", "touchstart"].forEach(function (ev) { link.addEventListener(ev, caught, { passive: true }); });
        var hover = function () {
            activity();
            if (S.stolen) return;
            if (S.mode === "idle" && CFG.hover) { var a = actByName(CFG.hover); if (a && usable(a, true)) startAction(a); else if (a) prefetch(clipNames(a)); }
        };
        row.addEventListener("mouseenter", hover);
        row.addEventListener("touchstart", hover, { passive: true });
        var lastW = window.innerWidth;
        var re = function () {
            var dpr = window.devicePixelRatio || 1;
            if (window.innerWidth === lastW && dpr === DPR) return;
            lastW = window.innerWidth;
            DPR = dpr;
            if (S.mode === "action") { endAction(); S.mode = "idle"; }
            remeasure();
            draw();
        };
        window.addEventListener("resize", function () { window.requestAnimationFrame(re); });
        if (window.ResizeObserver) {
            var ro = new ResizeObserver(function () { if (S.mode !== "action") { remeasure(); } });
            ro.observe(document.body);
        }
        var run = function () {
            if (frozen) {
                if (debugAct) forceAction(debugAct);
                var dt = 1000 / 60;
                while (clock < debugT) step(Math.min(dt, debugT - clock));
                draw();
                return;
            }
            if (debugAct) forceAction(debugAct);
            var last = 0, gaps = 0;
            var tick = function (now) {
                var d = last ? Math.min(now - last, 100) : 0;
                last = now;
                if (!document.hidden) {
                    step(d);
                    if (!draw()) { gaps++; document.documentElement.dataset.gnomeGaps = String(gaps); }
                }
                window.requestAnimationFrame(tick);
            };
            window.requestAnimationFrame(tick);
        };
        if (frozen || debugAct) loadAll(run);
        else {                                               // only rest + blink are loaded now; sheets come one action ahead
            S.greet = CFG.greet ? actByName(CFG.greet.action) : null;
            if (S.greet) { S.nextAt = CFG.greet.atMs; prefetch(clipNames(S.greet)); }
            run();
            if (!S.greet) queueNext();                       // otherwise the next action is queued when the greeting starts
        }
    }

    // initial load: the rest clip (+ blink); every other sheet is fetched one action ahead
    var need = [CFG.restClip];
    [BL.clip, CFG.track && CFG.track.clip, CFG.shy && CFG.shy.clip, CFG.shy && CFG.shy.peek, CFG.roam.shadow].forEach(function (n) { if (n && CLIPS[n]) need.push(n); });
    var got = 0;
    prefetch(need, function () { if (++got === need.length) start(); });
})();
