// XVideo — ReactBits 风格视觉特效引擎（重构版：零漂移、零背景脏污、精准贴合圆角）
// 包含: Canvas 淡紫色 Electric Border + 全屏舒缓 Swarm Cursor + 4 角独立插值 Target Cursor

(function () {
    const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const isFinePointer = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;

    function isDarkTheme() {
        return document.documentElement.getAttribute('data-theme') !== 'light';
    }

    /* ======================================================================
       1. Electric Border — Canvas 精准沿圆角矩形周长绘制淡紫色电流
       ====================================================================== */
    function initElectricBorders() {
        if (prefersReduced) return;
        const shells = document.querySelectorAll('.electric-card-shell[data-electric="true"]');
        if (!shells.length) return;

        function pointOnRoundedRect(t, w, h, r) {
            const cr = Math.min(r, w * 0.5, h * 0.5);
            const straightW = Math.max(0, w - 2 * cr);
            const straightH = Math.max(0, h - 2 * cr);
            const arc = 0.5 * Math.PI * cr;
            const perim = 2 * (straightW + straightH) + 4 * arc;
            let d = (((t % 1) + 1) % 1) * perim;

            if (d < straightW) return { x: cr + d, y: 0, nx: 0, ny: -1 };
            d -= straightW;
            if (d < arc) {
                const a = -Math.PI / 2 + d / cr;
                return { x: w - cr + Math.cos(a) * cr, y: cr + Math.sin(a) * cr, nx: Math.cos(a), ny: Math.sin(a) };
            }
            d -= arc;
            if (d < straightH) return { x: w, y: cr + d, nx: 1, ny: 0 };
            d -= straightH;
            if (d < arc) {
                const a = d / cr;
                return { x: w - cr + Math.cos(a) * cr, y: h - cr + Math.sin(a) * cr, nx: Math.cos(a), ny: Math.sin(a) };
            }
            d -= arc;
            if (d < straightW) return { x: w - cr - d, y: h, nx: 0, ny: 1 };
            d -= straightW;
            if (d < arc) {
                const a = Math.PI / 2 + d / cr;
                return { x: cr + Math.cos(a) * cr, y: h - cr + Math.sin(a) * cr, nx: Math.cos(a), ny: Math.sin(a) };
            }
            d -= arc;
            if (d < straightH) return { x: 0, y: h - cr - d, nx: -1, ny: 0 };
            d -= straightH;
            const a = Math.PI + d / cr;
            return { x: cr + Math.cos(a) * cr, y: cr + Math.sin(a) * cr, nx: Math.cos(a), ny: Math.sin(a) };
        }

        function noise1D(x, t) {
            return (
                Math.sin(x * 11.0 + t * 2.2) * 0.50 +
                Math.sin(x * 23.0 - t * 3.4) * 0.30 +
                Math.sin(x * 47.0 + t * 4.8) * 0.20
            );
        }

        const PAD = 12;
        const instanceMap = new Map();
        const instances = Array.from(shells).map((shell) => {
            const canvas = document.createElement('canvas');
            canvas.className = 'electric-canvas';
            canvas.setAttribute('aria-hidden', 'true');
            shell.prepend(canvas);
            const ctx = canvas.getContext('2d');
            const inst = { shell, canvas, ctx, w: 0, h: 0, r: 28 };
            instanceMap.set(shell, inst);
            return inst;
        });

        function updateInstanceSize(inst, width, height) {
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            if (width < 2 || height < 2) {
                inst.w = 0;
                inst.h = 0;
                return;
            }
            if (Math.abs(width - inst.w) > 0.5 || Math.abs(height - inst.h) > 0.5) {
                inst.w = width;
                inst.h = height;
                inst.r = parseFloat(getComputedStyle(inst.shell).borderRadius) || 28;
                inst.canvas.width = Math.ceil((inst.w + PAD * 2) * dpr);
                inst.canvas.height = Math.ceil((inst.h + PAD * 2) * dpr);
                inst.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            }
        }

        // 使用 ResizeObserver 替代每帧 getBoundingClientRect()，消除同步布局回流
        if (typeof ResizeObserver !== 'undefined') {
            const ro = new ResizeObserver((entries) => {
                for (const entry of entries) {
                    const inst = instanceMap.get(entry.target);
                    if (inst) {
                        const rect = entry.target.getBoundingClientRect();
                        updateInstanceSize(inst, rect.width, rect.height);
                    }
                }
            });
            instances.forEach((inst) => {
                const rect = inst.shell.getBoundingClientRect();
                updateInstanceSize(inst, rect.width, rect.height);
                ro.observe(inst.shell);
            });
        } else {
            instances.forEach((inst) => {
                const rect = inst.shell.getBoundingClientRect();
                updateInstanceSize(inst, rect.width, rect.height);
            });
        }

        function draw(now) {
            if (document.hidden) {
                requestAnimationFrame(draw);
                return;
            }
            const t = now * 0.001;
            const dark = isDarkTheme();

            for (const inst of instances) {
                if (inst.w === 0 || inst.h === 0) continue;
                const { ctx, w, h, r } = inst;
                ctx.clearRect(0, 0, w + PAD * 2, h + PAD * 2);

                const steps = 160;
                ctx.beginPath();
                for (let i = 0; i <= steps; i++) {
                    const u = i / steps;
                    const pt = pointOnRoundedRect(u, w, h, r);
                    const disp = noise1D(u * Math.PI * 2, t) * 2.4;
                    const px = PAD + pt.x + pt.nx * disp;
                    const py = PAD + pt.y + pt.ny * disp;
                    if (i === 0) ctx.moveTo(px, py);
                    else ctx.lineTo(px, py);
                }
                ctx.closePath();

                ctx.save();
                ctx.strokeStyle = dark ? 'rgba(196, 181, 253, 0.34)' : 'rgba(167, 139, 250, 0.28)';
                ctx.lineWidth = 4.5;
                ctx.shadowColor = '#c4b5fd';
                ctx.shadowBlur = 11;
                ctx.stroke();

                ctx.strokeStyle = dark ? '#ddd6fe' : '#a78bfa';
                ctx.lineWidth = 1.35;
                ctx.shadowBlur = 0;
                ctx.stroke();
                ctx.restore();
            }

            requestAnimationFrame(draw);
        }
        requestAnimationFrame(draw);
    }

    /* ======================================================================
       2. Swarm Cursor — 浅色/深色双主题高对比自适应粒子群（含静止衰减 + 禁区 + 互斥）
       ====================================================================== */
    function initSwarmCursor() {
        const canvas = document.getElementById('swarmCanvas');
        if (!canvas || prefersReduced) return;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        let width = 0;
        let height = 0;
        let dpr = 1;
        let particles = [];

        const INFLUENCE_R = 230;
        const EXCLUSION_R = 52;
        const SEP_DIST = 32;
        const LINK_MIN = 30;
        const LINK_MAX = 88;

        const PALETTE = {
            light: [
                [124, 58, 237],   // #7c3aed
                [139, 92, 246],   // #8b5cf6
                [14, 165, 233],   // #0ea5e9
                [71, 85, 105],    // #475569
            ],
            dark: [
                [216, 180, 254],  // #d8b4fe
                [125, 211, 252],  // #7dd3fc
                [244, 114, 182],  // #f472b6
                [196, 181, 253],  // #c4b5fd
            ],
        };

        function seedParticles() {
            const count = Math.min(100, Math.max(68, Math.floor((width * height) / 15500)));
            particles = Array.from({ length: count }, (_, i) => {
                const x = Math.random() * width;
                const y = Math.random() * height;
                const angle = Math.random() * Math.PI * 2;
                return {
                    x,
                    y,
                    homeX: x,
                    homeY: y,
                    vx: Math.cos(angle) * 0.5,
                    vy: Math.sin(angle) * 0.5,
                    heading: angle,
                    phase: Math.random() * Math.PI * 2,
                    size: 1.8 + Math.random() * 1.5,
                    tint: i % 4,
                    energy: 0,
                };
            });
        }

        function resize() {
            dpr = Math.min(window.devicePixelRatio || 1, 2);
            width = window.innerWidth;
            height = window.innerHeight;
            canvas.width = Math.floor(width * dpr);
            canvas.height = Math.floor(height * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            seedParticles();
        }
        resize();
        window.addEventListener('resize', resize);

        const mouse = { x: -9999, y: -9999, active: false, lastMove: 0 };

        window.addEventListener('pointermove', (e) => {
            mouse.x = e.clientX;
            mouse.y = e.clientY;
            mouse.active = true;
            mouse.lastMove = performance.now();
        });

        window.addEventListener('pointerleave', () => {
            mouse.active = false;
        });

        function tick(now) {
            if (document.hidden) {
                requestAnimationFrame(tick);
                return;
            }
            ctx.clearRect(0, 0, width, height);
            const dark = isDarkTheme();
            const colors = dark ? PALETTE.dark : PALETTE.light;
            const t = now * 0.0007;

            // 鼠标静止超过 350ms 后在 900ms 内平滑衰减至 0，彻底消除停留聚团
            const idleMs = now - mouse.lastMove;
            const attractStrength = !mouse.active
                ? 0
                : idleMs <= 350
                    ? 1
                    : Math.max(0, 1 - (idleMs - 350) / 900);

            ctx.globalCompositeOperation = 'source-over';
            const activeNearMouse = [];

            for (const p of particles) {
                const driftX = p.homeX + Math.sin(t + p.phase) * 34;
                const driftY = p.homeY + Math.cos(t * 0.9 + p.phase) * 28;

                const dx = mouse.x - p.x;
                const dy = mouse.y - p.y;
                const dist = Math.hypot(dx, dy);

                if (mouse.active && dist < EXCLUSION_R && dist > 0.01) {
                    const push = (1 - dist / EXCLUSION_R) * 1.4;
                    p.vx -= (dx / dist) * push;
                    p.vy -= (dy / dist) * push;
                } else if (attractStrength > 0.02 && dist < INFLUENCE_R) {
                    const factor = (1 - dist / INFLUENCE_R) * attractStrength;
                    const nx = dx / dist;
                    const ny = dy / dist;
                    p.vx += (nx * 0.34 - ny * 0.24) * factor * 1.05;
                    p.vy += (ny * 0.34 + nx * 0.24) * factor * 1.05;
                    p.energy = Math.min(1, p.energy + 0.07 * attractStrength);
                    activeNearMouse.push(p);
                } else {
                    p.vx += (driftX - p.x) * 0.005;
                    p.vy += (driftY - p.y) * 0.005;
                    p.energy = Math.max(0, p.energy - 0.035);
                }
            }

            // Boids 粒子互斥分离（防止重叠成团）
            for (let i = 0; i < activeNearMouse.length; i++) {
                const a = activeNearMouse[i];
                for (let j = i + 1; j < activeNearMouse.length; j++) {
                    const b = activeNearMouse[j];
                    const sx = a.x - b.x;
                    const sy = a.y - b.y;
                    const sd = Math.hypot(sx, sy);
                    if (sd > 0.01 && sd < SEP_DIST) {
                        const repel = (1 - sd / SEP_DIST) * 0.45;
                        const rx = (sx / sd) * repel;
                        const ry = (sy / sd) * repel;
                        a.vx += rx;
                        a.vy += ry;
                        b.vx -= rx;
                        b.vy -= ry;
                    }
                }
            }

            for (const p of particles) {
                p.vx *= 0.90;
                p.vy *= 0.90;
                p.x += p.vx;
                p.y += p.vy;

                const speed = Math.hypot(p.vx, p.vy);
                if (speed > 0.05) {
                    p.heading = Math.atan2(p.vy, p.vx);
                }

                const len = Math.min(18, 5.0 + speed * 2.8);
                const [r, g, b] = colors[p.tint];
                const baseAlpha = dark ? 0.46 : 0.40;
                const alpha = Math.min(0.86, baseAlpha + p.energy * 0.36);

                ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
                ctx.lineWidth = p.size + p.energy * 0.5;
                ctx.lineCap = 'round';
                ctx.beginPath();
                ctx.moveTo(p.x, p.y);
                ctx.lineTo(
                    p.x - Math.cos(p.heading) * len,
                    p.y - Math.sin(p.heading) * len
                );
                ctx.stroke();
            }

            if (attractStrength > 0.15 && activeNearMouse.length > 1) {
                ctx.lineWidth = 0.8;
                for (let i = 0; i < activeNearMouse.length; i++) {
                    const a = activeNearMouse[i];
                    let links = 0;
                    for (let j = i + 1; j < activeNearMouse.length && links < 2; j++) {
                        const b = activeNearMouse[j];
                        const d = Math.hypot(a.x - b.x, a.y - b.y);
                        if (d >= LINK_MIN && d < LINK_MAX) {
                            const lineAlpha = (1 - d / LINK_MAX) * attractStrength * (dark ? 0.28 : 0.22);
                            ctx.strokeStyle = dark
                                ? `rgba(196, 181, 253, ${lineAlpha.toFixed(3)})`
                                : `rgba(124, 58, 237, ${lineAlpha.toFixed(3)})`;
                            ctx.beginPath();
                            ctx.moveTo(a.x, a.y);
                            ctx.lineTo(b.x, b.y);
                            ctx.stroke();
                            links++;
                        }
                    }
                }
            }

            requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
    }

    /* ======================================================================
       3. Target Cursor — 静止正向方形准星（不旋转）+ 磁吸锁定 + 微视差 + 点击回弹
       ====================================================================== */
    function initTargetCursor() {
        if (!isFinePointer || prefersReduced) return;
        const cursor = document.getElementById('targetCursor');
        if (!cursor) return;

        const dot = cursor.querySelector('.tc-dot');
        const corners = [
            cursor.querySelector('.tc-tl'),
            cursor.querySelector('.tc-tr'),
            cursor.querySelector('.tc-br'),
            cursor.querySelector('.tc-bl'),
        ];

        document.body.classList.add('has-target-cursor');

        let mx = window.innerWidth / 2;
        let my = window.innerHeight / 2;
        let lockedEl = null;
        let isPressed = false;

        const cur = corners.map(() => ({ x: mx, y: my }));
        const PAD = 5;
        const IDLE_HALF = 13;
        const CORNER_SIZE = 10;

        window.addEventListener('pointermove', (e) => {
            mx = e.clientX;
            my = e.clientY;
            cursor.classList.add('visible');
            dot.style.transform = `translate3d(${mx}px, ${my}px, 0)`;

            const hit = e.target && e.target.closest ? e.target.closest('.cursor-target') : null;
            lockedEl = hit;
            cursor.classList.toggle('locked', Boolean(lockedEl));
        });

        window.addEventListener('pointerdown', () => {
            isPressed = true;
        });

        window.addEventListener('pointerup', () => {
            isPressed = false;
        });

        window.addEventListener('pointerleave', () => {
            cursor.classList.remove('visible', 'locked');
            lockedEl = null;
            isPressed = false;
        });

        function animate() {
            if (document.hidden) {
                requestAnimationFrame(animate);
                return;
            }
            const pressInset = isPressed ? 3 : 0;
            let targets;

            if (lockedEl && document.contains(lockedEl) && lockedEl.offsetParent !== null) {
                const r = lockedEl.getBoundingClientRect();
                // ReactBits parallaxOn 风格：鼠标在目标内部移动时提供 ±3px 柔和视差
                const relX = r.width > 0 ? ((mx - (r.left + r.width / 2)) / (r.width / 2)) : 0;
                const relY = r.height > 0 ? ((my - (r.top + r.height / 2)) / (r.height / 2)) : 0;
                const px = Math.max(-1, Math.min(1, relX)) * 3;
                const py = Math.max(-1, Math.min(1, relY)) * 3;
                const pad = PAD - pressInset;

                targets = [
                    { x: r.left - pad + px, y: r.top - pad + py },
                    { x: r.right + pad - CORNER_SIZE + px, y: r.top - pad + py },
                    { x: r.right + pad - CORNER_SIZE + px, y: r.bottom + pad - CORNER_SIZE + py },
                    { x: r.left - pad + px, y: r.bottom + pad - CORNER_SIZE + py },
                ];
            } else {
                if (lockedEl) {
                    lockedEl = null;
                    cursor.classList.remove('locked');
                }
                // 保持稳重的正向方形准星，不做无意义旋转
                const half = IDLE_HALF - pressInset;
                targets = [
                    { x: mx - half, y: my - half },
                    { x: mx + half - CORNER_SIZE, y: my - half },
                    { x: mx + half - CORNER_SIZE, y: my + half - CORNER_SIZE },
                    { x: mx - half, y: my + half - CORNER_SIZE },
                ];
            }

            for (let i = 0; i < 4; i++) {
                cur[i].x += (targets[i].x - cur[i].x) * 0.28;
                cur[i].y += (targets[i].y - cur[i].y) * 0.28;
                corners[i].style.transform = `translate3d(${cur[i].x.toFixed(1)}px, ${cur[i].y.toFixed(1)}px, 0)`;
            }
            requestAnimationFrame(animate);
        }
        requestAnimationFrame(animate);
    }

    initElectricBorders();
    initSwarmCursor();
    initTargetCursor();
})();
