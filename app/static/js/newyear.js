(() => {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");

    const countdown = document.querySelector("[data-countdown]");
    if (countdown) {
        const time = countdown.querySelector("time");
        const lang = document.documentElement.lang || "en";

        const tick = () => {
            const now = new Date();
            if (now.getMonth() === 0 && now.getDate() <= 7) {
                countdown.hidden = true;
                return;
            }
            const target = new Date(now.getFullYear() + 1, 0, 1);
            const ms = target - now;
            const days = Math.floor(ms / 864e5);
            const hours = Math.floor(ms / 36e5);
            const minutes = Math.max(1, Math.floor(ms / 6e4));
            const [value, unit] = days >= 1 ? [days, "day"] : hours >= 1 ? [hours, "hour"] : [minutes, "minute"];
            try {
                time.textContent = new Intl.RelativeTimeFormat(lang, { numeric: "always" }).format(value, unit);
            } catch {
                time.textContent = value + " " + unit;
            }
            time.dateTime = target.toISOString();
        };

        tick();
        setInterval(tick, 60000);
    }

    window.celebrate = (x, y) => {
        if (reduced.matches) return;

        const canvas = document.createElement("canvas");
        canvas.className = "confetti";
        canvas.setAttribute("aria-hidden", "true");
        document.body.append(canvas);

        const scale = Math.min(devicePixelRatio || 1, 2);
        const w = innerWidth;
        const h = innerHeight;
        canvas.width = Math.round(w * scale);
        canvas.height = Math.round(h * scale);
        const paint = canvas.getContext("2d");
        paint.setTransform(scale, 0, 0, scale, 0, 0);

        const style = getComputedStyle(document.documentElement);
        const colors = [1, 2, 3, 4].map((i) => style.getPropertyValue("--confetti-" + i).trim());
        const originX = x ?? w / 2;
        const originY = y ?? h * 0.6;

        const pieces = Array.from({ length: 90 }, () => {
            const angle = -Math.PI / 2 + (Math.random() - 0.5) * Math.PI * 1.1;
            const speed = 6 + Math.random() * 9;
            return {
                x: originX, y: originY,
                vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
                size: 5 + Math.random() * 6,
                rot: Math.random() * Math.PI, vr: (Math.random() - 0.5) * 0.3,
                color: colors[Math.floor(Math.random() * colors.length)],
            };
        });

        const life = 2400;
        const start = performance.now();
        const frame = (now) => {
            const age = now - start;
            if (age > life) return canvas.remove();
            paint.clearRect(0, 0, w, h);
            paint.globalAlpha = Math.min(1, (life - age) / 600);
            for (const p of pieces) {
                p.vx *= 0.985;
                p.vy = p.vy * 0.985 + 0.28;
                p.x += p.vx;
                p.y += p.vy;
                p.rot += p.vr;
                paint.save();
                paint.translate(p.x, p.y);
                paint.rotate(p.rot);
                paint.fillStyle = p.color;
                paint.fillRect(-p.size / 2, -p.size / 4, p.size, p.size / 2);
                paint.restore();
            }
            requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
    };

    const stage = document.querySelector("[data-celebrate]");
    if (stage) {
        const { left, top, width } = stage.getBoundingClientRect();
        setTimeout(() => window.celebrate(left + width / 2, top + 80), 300);
    }
})();
