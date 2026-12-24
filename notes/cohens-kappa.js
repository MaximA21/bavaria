// Cohen's kappa page. One number (how often both raters say "good") drives every picture. 20 replies, always 16 matches.
(function () {
    "use strict";
    var root = document.documentElement, input = document.getElementById("yes");
    root.classList.add("js");
    function all(sel, fn) { document.querySelectorAll(sel).forEach(fn); }
    function tiles(sel, list) {
        all(sel, function (e) {
            e.replaceChildren.apply(e, list.map(function (c) { var t = document.createElement("i"); t.className = c[0]; t.textContent = c[1] || ""; return t; }));
        });
    }
    function draw() {
        var yes = +input.value, g = yes / 2, b = 10 - g, luck = g * g + b * b, real = 80 - luck, room = 100 - luck, z = real / room, A = [], B = [], S = [], i;
        for (i = 0; i < 20; i++) {                       // order: both good, both bad, then the 4 mismatches
            var a = i < yes - 2 || i === 16 || i === 17, c = i < yes - 2 || i > 17;
            A.push([a ? "on" : ""]); B.push([c ? "on" : ""]); S.push(a === c ? ["", "="] : ["no", "×"]);
        }
        tiles("[data-a]", A); tiles("[data-b]", B); tiles("[data-same]", S);
        all(".cause", function (e) { var t = e.querySelectorAll(".ti"); if (t.length === 20) t.forEach(function (r, j) { r.setAttribute("class", j % 10 < g ? "ti on" : "ti"); }); });
        var kappa = (Math.round(z * 100 + 1e-6) / 100).toFixed(2), two = function (v) { return (v / 100).toFixed(2); };
        var out = { yes: g * 10, gg: g * g, p: two(g * 10), q: two(b * 10), gp: two(g * g), bp: two(b * b), pe: two(luck), rd: two(real), rm: two(room), kappa: kappa };
        all("[data-k]", function (e) { if (e.dataset.k in out) e.textContent = String(out[e.dataset.k]).replace(/^-/, "−"); });
        var css = { l: luck, r: Math.max(0, real), z: Math.max(0, z) * 100, g: g * 10, b: b * 10, gg: g * g, mix: g * b, dot: (z + 0.2) / 1.2 * 100 };   // the scale runs from -0.2 to 1
        Object.keys(css).forEach(function (n) { root.style.setProperty("--" + n, css[n] + "%"); });
        all("[data-zoom]", function (e) { e.setAttribute("points", luck + ",0 100,0 100,20 0,20"); });
        root.classList.toggle("tiny", b === 1);
        input.setAttribute("aria-valuetext", two(g * 10) + ", kappa " + kappa);
    }
    input.addEventListener("input", draw);
    draw();

    var button = document.getElementById("all");
    button.addEventListener("click", function () {
        var open = button.getAttribute("aria-pressed") !== "true";
        all("details", function (d) { d.open = open; });
        button.setAttribute("aria-pressed", open); button.textContent = open ? "Close every why" : "Open every why";
    });
})();
