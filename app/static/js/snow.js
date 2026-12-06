// @ts-nocheck
const snow = document.querySelector(".snow");
const paint = snow.getContext("2d");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const snowStateKey = "santa:snow";

let pointer = null;
let flakes = [];
let width = 0;
let height = 0;
let frame;
let lastTime;
let snowTime = 0;

function resizeSnow() {
    width = snow.clientWidth;
    height = snow.clientHeight;
    const scale = Math.min(devicePixelRatio, 1.5, 1400 / width, 1000 / height);

    snow.width = Math.round(width * scale);
    snow.height = Math.round(height * scale);
    paint.setTransform(scale, 0, 0, scale, 0, 0);
    paint.fillStyle = "#fff";

    const phone = width < 640;
    const [min, max] = phone ? [60, 80] : [120, 150];
    const count = Math.min(max, Math.max(min, Math.round(width * height / 9000)));
    flakes = Array.from({ length: count }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        radius: 1 + Math.random() * 2.4,
        opacity: 0.4 + Math.random() * 0.5,
        fall: 14 + Math.random() * 40,
        phase: Math.random() * Math.PI * 2,
        vx: 0,
        vy: 0
    }));
}

function drawSnow(time) {
    const delta = lastTime === undefined ? 0 : Math.min((time - lastTime) / 1000, 0.035);
    lastTime = time;
    snowTime += delta;
    const damping = Math.exp(-3.4 * delta);
    paint.clearRect(0, 0, width, height);

    for (const flake of flakes) {
        flake.vx *= damping;
        flake.vy *= damping;

        if (pointer) {
            const dx = flake.x - pointer.x;
            const dy = flake.y - pointer.y;
            const distance = Math.hypot(dx, dy);
            const reach = 120;

            if (distance > 0 && distance < reach) {
                const strength = 520 * (1 - distance / reach) ** 2;
                const push = strength * delta / distance;
                flake.vx += dx * push;
                flake.vy += dy * push;
            }
        }

        flake.x += (flake.vx + Math.sin(snowTime / 1.4 + flake.phase) * 11) * delta;
        flake.y += (flake.fall + flake.vy) * delta;

        if (flake.y > height + 6) {
            flake.x = Math.random() * width;
            flake.y = -6;
            flake.vx = 0;
            flake.vy = 0;
        }
        if (flake.x < -6) {
            flake.x = width + 6;
        }
        else if (flake.x > width + 6) {
            flake.x = -6;
        }

        paint.globalAlpha = flake.opacity;
        paint.beginPath();
        paint.arc(flake.x, flake.y, flake.radius, 0, Math.PI * 2);
        paint.fill();
    }

    if (!reducedMotion.matches) {
        frame = requestAnimationFrame(drawSnow);
    }
}

function saveSnow() {
    if (reducedMotion.matches || !flakes.length) {
        return;
    }

    try {
        const state = { flakes, width, height, snowTime, savedAt: Date.now() };
        sessionStorage.setItem(snowStateKey, JSON.stringify(state));
    } catch {}
}

function restoreSnow() {
    try {
        const state = JSON.parse(sessionStorage.getItem(snowStateKey));
        sessionStorage.removeItem(snowStateKey);

        if (reducedMotion.matches || !state || Date.now() - state.savedAt > 15000) {
            return;
        }
        for (const flake of state.flakes) {
            flake.x *= width / state.width;
            flake.y *= height / state.height;
        }

        flakes = state.flakes;
        snowTime = state.snowTime;
    } catch {}
}

function clearPointer() {
    pointer = null;
}

function syncSnow() {
    cancelAnimationFrame(frame);
    lastTime = undefined;
    pointer = null;
    if (document.hidden) {
        return;
    }
    if (snow.clientWidth !== width || snow.clientHeight !== height) {
        resizeSnow();
    }
    drawSnow(performance.now());
}

if (paint) {
    function trackPointer(event) {
        if (reducedMotion.matches) {
            return;
        }
        pointer = { x: event.clientX, y: event.clientY };
    }
    window.addEventListener("pointermove", trackPointer, { passive: true });
    window.addEventListener("pointerdown", trackPointer, { passive: true });
    window.addEventListener("pointerup", (event) => {
        if (event.pointerType === "touch") clearPointer();
    });
    window.addEventListener("pointercancel", clearPointer);
    document.documentElement.addEventListener("pointerleave", clearPointer);
    window.addEventListener("blur", clearPointer);
    window.addEventListener("resize", syncSnow);
    document.addEventListener("visibilitychange", syncSnow);
    reducedMotion.addEventListener("change", syncSnow);
    window.addEventListener("pagehide", saveSnow);
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            restoreSnow();
            syncSnow();
        }
    });
    syncSnow();
    restoreSnow();
}
