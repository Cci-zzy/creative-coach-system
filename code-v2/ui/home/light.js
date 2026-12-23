const TAU = Math.PI * 2;
const RING_TIME = 5.8;
const COOL = ["#58a4ec", "#86c4ff", "#b8dfff", "#e6f7ff"];
const WARM = ["#c8b66c", "#e5ce85", "#f5e5a5", "#fff5d6"];

function ease(start, end, value) {
    const t = Math.max(0, Math.min(1, (value - start) / (end - start)));
    return t * t * (3 - 2 * t);
}

function seededRandom(seed) {
    return () => {
        seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
        return seed / 4294967296;
    };
}

function createParticles(count) {
    const random = seededRandom(3271);
    return Array.from({ length: count }, (_, index) => {
        const across = random() * 2 - 1;
        return {
            offset: (index + random()) / count,
            band: Math.sign(across) * Math.pow(Math.abs(across), 1.65),
            drift: random() * 2 - 1,
            phase: random() * TAU,
            light: random(),
            size: random(),
        };
    });
}

function glowSprite(rgb) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 128;
    const context = canvas.getContext("2d");
    const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradient.addColorStop(0, `rgba(${rgb},.8)`);
    gradient.addColorStop(.25, `rgba(${rgb},.26)`);
    gradient.addColorStop(.58, `rgba(${rgb},.05)`);
    gradient.addColorStop(1, `rgba(${rgb},0)`);
    context.fillStyle = gradient;
    context.fillRect(0, 0, 128, 128);
    return canvas;
}

function grainLayer(width, height, scale) {
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const context = canvas.getContext("2d");
    context.scale(scale, scale);
    const random = seededRandom(7574);
    const count = Math.min(10000, Math.round(width * height / 105));
    context.fillStyle = "#a8c8f1";
    for (let i = 0; i < count; i++) {
        const x = random() * width;
        const y = random() * height;
        context.globalAlpha = (0.025 + random() * .15) * (.46 + .54 * x / width);
        const size = random() > .97 ? 1.45 : .62;
        context.fillRect(x, y, size, size);
    }
    return canvas;
}

export default function mountHome({ parentElement, setTriggerValue }) {
    const root = parentElement.querySelector(".cc-home");
    if (!root) return;
    const events = new AbortController();
    const options = { signal: events.signal };
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");

    root.querySelectorAll("[data-scroll]").forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();
            root.scrollIntoView({ behavior: preference.matches ? "instant" : "smooth" });
        }, options);
    });
    root.querySelectorAll("[data-enter]").forEach((link) => {
        link.addEventListener("click", (event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            setTriggerValue("enter", true);
        }, options);
    });

    const wordmark = root.querySelector(".wordmark");
    const anchor = wordmark.querySelector(".wordmark-anchor");
    const hero = root.querySelector(".hero");
    const alignCopy = () => {
        const x = anchor.getBoundingClientRect().left - hero.getBoundingClientRect().left;
        hero.style.setProperty("--wordmark-anchor-x", `${x}px`);
    };
    const alignment = new ResizeObserver(alignCopy);
    alignment.observe(wordmark);
    alignment.observe(root);
    alignCopy();

    const canvas = root.querySelector(".light-canvas");
    const context = canvas.getContext("2d", { alpha: true });
    const cleanup = () => {
        events.abort();
        alignment.disconnect();
    };
    if (!context) return cleanup;

    const particles = createParticles(6400);
    const blueGlow = glowSprite("66,138,255");
    const goldGlow = glowSprite("236,214,120");
    const controls = root.querySelector(".art-controls");
    const replay = root.querySelector(".replay");
    const pause = root.querySelector(".pause");
    const symbols = ["·", "+", "·", "×", "⋮", "∗"];
    let width = 0;
    let height = 0;
    let mobile = false;
    let scale = 1;
    let grain;
    let frame = 0;
    let previous;
    let elapsedSinceDraw = 0;
    let clock = preference.matches ? RING_TIME : 0;
    let paused = preference.matches;
    let inView = true;

    function updateControl() {
        controls.hidden = false;
        pause.toggleAttribute("data-paused", paused);
        const label = paused ? "播放动效" : "暂停动效";
        pause.setAttribute("aria-label", label);
        pause.title = label;
    }

    function draw() {
        if (width < 1 || height < 1) return;
        context.setTransform(scale, 0, 0, scale, 0, 0);
        context.clearRect(0, 0, width, height);
        context.globalCompositeOperation = "source-over";
        context.globalAlpha = 1;
        context.drawImage(grain, 0, 0, width, height);

        const t = clock;
        const bend = ease(1.1, RING_TIME, t);
        const travel = ease(.25, RING_TIME, t);
        const seal = ease(3.35, RING_TIME, t);
        const straightWidth = width * (mobile ? .80 : .49);
        const startX = width * (mobile ? .025 : .34) + travel * width * .07;
        const cx = width * ((mobile ? .59 : .741) - (1 - travel) * .125);
        const cy = height * (mobile ? .48 : .51);
        const radius = Math.min(width * (mobile ? .335 : .225), height * .405);
        const tilt = -.28;
        const tiltCos = Math.cos(tilt);
        const tiltSin = Math.sin(tilt);
        const angleStart = 2.82;
        const span = TAU - (1 - seal) * 1.72;
        const ringRatio = .84;

        // Each point follows the same curve as it moves from a ribbon to a closed orbit.
        function point(u, band, phase) {
            const angle = angleStart + u * span;
            const breath = 1 + .024 * Math.cos(3 * angle - t * .69)
                + .017 * Math.sin(5 * angle + t * .84);
            const waveWidth = .130 + .063 * Math.sin(2 * angle + t * .51);
            const r = radius * (breath + band * waveWidth);
            const ringX = r * Math.cos(angle);
            const ringY = r * Math.sin(angle) * ringRatio;
            const straightX = startX + straightWidth * u;
            const straightY = cy + radius * (
                .39 * Math.sin(TAU * (u * 1.13 + .1) + t * .26)
                + .155 * Math.sin(TAU * u * 2.18 - t * .92)
                + band * (.19 + .13 * Math.sin(Math.PI * u))
                - .36 * u
            );
            return [
                straightX + bend * (cx + ringX * tiltCos - ringY * tiltSin - straightX),
                straightY + bend * (cy + ringX * tiltSin + ringY * tiltCos - straightY)
                    + Math.sin(phase + t * 1.9) * radius * .009,
            ];
        }

        context.globalCompositeOperation = "screen";
        for (let i = 0; i < 25; i++) {
            const u = i / 25;
            const rich = Math.pow(.5 + .5 * Math.sin(u * TAU * 2 - t * .76), 5);
            const [x, y] = point(u, 0, 0);
            const size = radius * (1.05 + rich * .1);
            context.globalAlpha = .11 + rich * .27;
            context.drawImage(blueGlow, x - size / 2, y - size / 2, size, size);
            if (rich > .12) {
                context.globalAlpha = rich * .33;
                context.drawImage(goldGlow, x - size / 2, y - size / 2, size, size);
            }
        }

        for (let lane = 0; lane < 15; lane++) {
            context.beginPath();
            const track = (lane - 7) / 7;
            for (let i = 0; i <= 160; i++) {
                const u = i / 160;
                const ripple = Math.sin(u * TAU * 4 - t + lane * .58) * .15;
                const [x, y] = point(u, track + ripple, 0);
                if (i === 0) context.moveTo(x, y);
                else context.lineTo(x, y);
            }
            context.globalAlpha = .08 + (1 - Math.abs(track)) * .08;
            context.strokeStyle = lane % 4 === 0 ? "#d9d7a3" : "#71aaf2";
            context.lineWidth = lane % 4 === 0 ? .74 : .55;
            context.stroke();
        }

        const count = mobile ? 3850 : particles.length;
        for (let i = 0; i < count; i++) {
            const p = particles[Math.floor(i * particles.length / count)];
            const u = (p.offset + t * (.049 + .014 * p.drift)) % 1;
            const outer = p.size > .84;
            const ripple = .17 * Math.sin(u * TAU * 5 - t * 1.8 + p.phase);
            const band = p.band * (outer ? 2.75 : 1.08) + ripple;
            const [x, y] = point(u, band, p.phase);
            const shimmer = .5 + .5 * Math.sin(u * TAU * 3 - t * 1.95 + p.phase * .38);
            const highlight = Math.pow(.5 + .5 * Math.sin(u * TAU * 2 - t * .76), 4);
            const tip = ease(0, .09, u) * (1 - ease(.89, 1, u));
            const pulse = .62 + .38 * Math.sin(t * 2.25 + p.phase);
            const brightness = (.14 + .55 * shimmer * shimmer + .16 * highlight)
                * (.40 + p.light * .60) * (.24 + .76 * (tip + seal * (1 - tip)));
            context.globalAlpha = Math.min(.92, brightness * pulse * (outer ? .48 : 1.21));
            const colorIndex = Math.min(3, Math.floor(p.light * 4));
            context.fillStyle = highlight > .31 && p.light > .14 ? WARM[colorIndex] : COOL[colorIndex];
            const size = (mobile ? .72 : .83) + p.size * (outer ? .57 : 1.02);
            context.fillRect(x, y, size * (outer ? 1 : 1.35), size);

            if (p.light > .992 && shimmer > .62) {
                context.globalAlpha *= .70;
                const length = 2.1 + 2.75 * pulse;
                context.fillRect(x - length, y, length * 2, .7);
                context.fillRect(x, y - length, .7, length * 2);
            } else if (i % 131 === 0 && !outer) {
                context.globalAlpha *= .68;
                context.font = (mobile ? "9px" : "12px") + " ui-monospace, monospace";
                context.fillText(symbols[i % symbols.length], x, y);
            }
        }
        context.globalAlpha = 1;
        context.globalCompositeOperation = "source-over";
    }

    function tick(now) {
        frame = 0;
        if (paused || !inView || document.hidden) return;
        if (previous !== undefined) {
            const elapsed = Math.min(64, now - previous);
            clock += elapsed / 1000;
            elapsedSinceDraw += elapsed;
            // Keep the cadence on both 60 Hz and higher-refresh displays.
            const interval = 1000 / (mobile ? 36 : 50);
            if (elapsedSinceDraw >= interval) {
                elapsedSinceDraw %= interval;
                draw();
            }
        }
        previous = now;
        frame = requestAnimationFrame(tick);
    }

    function sync() {
        if (frame) cancelAnimationFrame(frame);
        frame = 0;
        previous = undefined;
        elapsedSinceDraw = 0;
        if (!paused && inView && !document.hidden) frame = requestAnimationFrame(tick);
    }

    const resize = new ResizeObserver(() => {
        width = canvas.clientWidth;
        height = canvas.clientHeight;
        if (!width || !height) return;
        mobile = width <= 720;
        scale = Math.min(window.devicePixelRatio || 1, 1.6);
        canvas.width = Math.round(width * scale);
        canvas.height = Math.round(height * scale);
        grain = grainLayer(width, height, scale);
        draw();
    });
    resize.observe(canvas);
    const visible = new IntersectionObserver(([entry]) => {
        inView = entry.isIntersecting;
        sync();
    });
    visible.observe(canvas);
    document.addEventListener("visibilitychange", sync, options);
    preference.addEventListener("change", () => {
        paused = preference.matches;
        if (paused) clock = RING_TIME;
        updateControl();
        draw();
        sync();
    }, options);
    pause.addEventListener("click", () => {
        paused = !paused;
        updateControl();
        sync();
    }, options);
    replay.addEventListener("click", () => {
        clock = 0;
        paused = false;
        updateControl();
        draw();
        sync();
    }, options);
    updateControl();
    sync();

    return () => {
        if (frame) cancelAnimationFrame(frame);
        cleanup();
        resize.disconnect();
        visible.disconnect();
    };
}
