import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { advanceIntroTime, introPose, introFullyCovered, BLACKOUT_OPACITY_MULTIPLIER, medianFrameInterval, nextIntroPixelBudget } from './introMotion.mjs';
import { dismissStartupLoader } from '../../utils/startupLoader.js';
import './IntroAnimation.css';

// Пул "команд" для терминала — создаёт эффект живого деплоя/апгрейда
const COMMAND_POOL = [
  '$ npm install',
  'added 842 packages in 6s',
  '$ npm run build',
  '✓ compiled successfully',
  '$ git add .',
  '$ git commit -m "update portfolio"',
  '$ git push origin main',
  '$ npm run deploy',
  'uploading assets... done',
  'optimizing bundle... done',
  'deploying to production...',
  '✓ deploy complete',
  '$ npm run dev',
  'ready on http://localhost:5173',
];

/**
 * Вступительная 3D-сцена: тёмная комната, стол с текстурой дерева,
 * детализированный монитор (объёмный корпус + рамка + подставка),
 * полноэкранный терминал с прокруткой команд и таскбаром снизу,
 * геймерская мышка с RGB-подсветкой и аккуратным проводом.
 * Камера "влетает" в экран, растущий чёрный круг стягивает кадр
 * до полной тьмы, затем сайт проявляется поверх.
 */
function IntroAnimation({ onReveal, onFinish }) {
  const canvasRef = useRef(null);
  const overlayRef = useRef(null);
  const [hidden, setHidden] = useState(false);
  const containerRef = useRef(null);
  const skipRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    let cancelled = false, finished = false;
    let rafId = 0, pendingFrame = null, finishTimer = 0, watchdog = 0;
    let renderer, scene, woodTexture, termTexture;
    let handleResize = null, revealComplete = null;

    function phase(value) {
      if (containerRef.current) containerRef.current.dataset.phase = value;
    }

    function cancelFrame() {
      cancelAnimationFrame(rafId);
      // Release a pending preparation step on skip/unmount.
      pendingFrame?.(null);
      pendingFrame = null;
    }

    function nextFrame() {
      return new Promise(resolve => {
        pendingFrame = resolve;
        rafId = requestAnimationFrame(now => {
          pendingFrame = null;
          resolve(now);
        });
      });
    }

    function finish(fallback = false) {
      if (cancelled || finished) return;
      finished = true;
      cancelFrame();
      clearTimeout(watchdog);
      phase('finishing');
      if (fallback || document.getElementById('app-loader')) {
        // A missing/lost context or failed preparation must never trap the
        // visitor under the loader. Retain the normal site's entry path.
        onFinish?.();
        dismissStartupLoader();
      } else {
        // Reveal the prepared home behind the overlay immediately; activate
        // its existing animations only after the overlay has faded.
        onReveal?.();
        const container = containerRef.current;
        revealComplete = event => {
          if (event && (event.target !== container || event.propertyName !== 'opacity')) return;
          clearTimeout(finishTimer);
          container?.removeEventListener('transitionend', revealComplete);
          if (!cancelled) onFinish?.();
        };
        container?.addEventListener('transitionend', revealComplete);
        setHidden(true);
        finishTimer = setTimeout(revealComplete, 680);
      }
    }

    function contextLost() { finish(true); }
    canvas.addEventListener('webglcontextlost', contextLost);
    skipRef.current = () => finish();
    phase('preparing');
    watchdog = setTimeout(() => finish(true), 8000);

    async function prepare() {
      // Give the HTML loader a paint/compositor opportunity before opening a
      // WebGL context, and yield between geometry/texture construction stages.
      let previous = await nextFrame();
      if (previous === null || cancelled || finished) return;
      const idleSamples = [];
      for (let i = 0; i < 4; i++) {
        const now = await nextFrame();
        if (now === null || cancelled || finished) return;
        idleSamples.push(now - previous);
        previous = now;
      }
      const displayInterval = medianFrameInterval(idleSamples);
      // Облегчённый режим для телефонов и слабых машин — те же критерии, что
      // в EmberField: ширина, тач-указатель (ловит планшеты, которые по
      // ширине сошли бы за десктоп) и число ядер (слабые ноутбуки).
      const isCoarsePointer = window.matchMedia?.('(pointer: coarse)').matches ?? false;
      const fewCores = (navigator.hardwareConcurrency ?? 8) <= 4;
      const lite = window.innerWidth < 900 || isCoarsePointer || fewCores;

      scene = new THREE.Scene();
      scene.background = new THREE.Color('#050505');
      scene.fog = new THREE.FogExp2('#050505', 0.045);

      const camera = new THREE.PerspectiveCamera(
          50,
          window.innerWidth / window.innerHeight,
          0.1,
          100
      );
      camera.position.set(0, 1.6, 6.5);

      // antialias на мобильном стоит дорого, а при высоком DPR разница почти
      // не читается — сглаживание берёт на себя сама плотность пикселей
      renderer = new THREE.WebGLRenderer({ canvas, antialias: !lite });
      let pixelBudget = lite ? 1000000 : 2000000;
      const minPixelBudget = lite ? 180000 : 350000;
      function resizeRenderer() {
        const width = window.innerWidth;
        const height = window.innerHeight;
        renderer.setDrawingBufferSize(width, height, Math.min(
          window.devicePixelRatio || 1, lite ? 1.5 : 2, Math.sqrt(pixelBudget / (width * height))
        ));
      }
      resizeRenderer();
      if (await nextFrame() === null || cancelled || finished) return;

      scene.add(new THREE.AmbientLight('#404040', 1.4));
      const key = new THREE.DirectionalLight('#ffffff', 0.7);
      key.position.set(3, 5, 4);
      scene.add(key);

      // --- Процедурная текстура дерева для стола ---
      function createWoodTexture() {
        const c = document.createElement('canvas');
        // Вдвое меньше на мобильном: текстура стола видна мельком и под углом
        const size = lite ? 256 : 512;
        c.width = size;
        c.height = size;
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#8a5a30';
        ctx.fillRect(0, 0, c.width, c.height);
        for (let i = 0; i < 26; i++) {
          const y = (i / 26) * c.height + (Math.random() - 0.5) * 14;
          ctx.strokeStyle = `rgba(58, 32, 14, ${0.08 + Math.random() * 0.14})`;
          ctx.lineWidth = 1 + Math.random() * 2;
          ctx.beginPath();
          ctx.moveTo(0, y);
          for (let x = 0; x <= c.width; x += 32) {
            const wobble = Math.sin(x * 0.02 + i) * 6 + (Math.random() - 0.5) * 4;
            ctx.lineTo(x, y + wobble);
          }
          ctx.stroke();
        }
        const tex = new THREE.CanvasTexture(c);
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        tex.repeat.set(2, 1);
        return tex;
      }
      woodTexture = createWoodTexture();

      // --- Стол ---
      const deskMat = new THREE.MeshStandardMaterial({
        map: woodTexture,
        flatShading: true,
        roughness: 0.75,
      });
      const desk = new THREE.Mesh(new THREE.BoxGeometry(6, 0.15, 2.2), deskMat);
      desk.position.set(0, 0, 0.5);
      scene.add(desk);

      // Ножки — слегка конические (реалистичнее плоского бокса), симметрично по x
      const legMat = new THREE.MeshStandardMaterial({ color: '#4a2c14', flatShading: true });
      [-2.5, 2.5].forEach((x) => {
        const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.09, 1.4, 8), legMat);
        leg.position.set(x, -0.7, 1.1);
        scene.add(leg);
      });

      // --- Монитор: объёмный корпус + рамка + подставка ---
      const monitor = new THREE.Group();
      scene.add(monitor);
      const silverMat = new THREE.MeshStandardMaterial({
        color: '#c7cbd1',
        metalness: 0.75,
        roughness: 0.3,
        flatShading: true,
      });
      const casingMat = new THREE.MeshStandardMaterial({
        color: '#161616',
        metalness: 0.4,
        roughness: 0.55,
        flatShading: true,
      });

      const base = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.32, 0.05, 20), silverMat);
      base.position.set(0, 0.1, 0.25);
      monitor.add(base);

      const neck = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.5, 0.1), silverMat);
      neck.position.set(0, 0.375, 0.22);
      monitor.add(neck);

      // Тёмный корпус сзади — даёт реальный объём вместо плоской панели
      const casing = new THREE.Mesh(new THREE.BoxGeometry(2.5, 1.5, 0.28), casingMat);
      casing.position.set(0, 1.35, -0.06);
      monitor.add(casing);

      // Тонкая серебристая рамка спереди
      const frame = new THREE.Mesh(new THREE.BoxGeometry(2.62, 1.62, 0.05), silverMat);
      frame.position.set(0, 1.35, 0.09);
      monitor.add(frame);

      // Веб-камера — маленькая деталь для реализма
      const webcam = new THREE.Mesh(
          new THREE.SphereGeometry(0.015, 8, 8),
          new THREE.MeshStandardMaterial({ color: '#000000' })
      );
      webcam.position.set(0, 2.13, 0.14);
      monitor.add(webcam);

      if (await nextFrame() === null || cancelled || finished) return;

      // --- Экран: полноэкранный терминал с таскбаром и прокруткой команд ---
      const termCanvas = document.createElement('canvas');
      // На мобильном экран монитора занимает малую часть кадра — текстура
      // вдвое меньше по стороне, то есть вчетверо меньше пикселей на
      // перерисовку каждый кадр
      termCanvas.width = lite ? 512 : 1024;
      termCanvas.height = lite ? 292 : 584;
      const termCtx = termCanvas.getContext('2d');
      termTexture = new THREE.CanvasTexture(termCanvas);
      // Все размеры внутри терминала считались под 1024×584 — множитель
      // сохраняет пропорции при уменьшенной текстуре
      const ts = lite ? 0.5 : 1;

      let termLines = [];
      let cmdIndex = 0;
      function pushLine() {
        termLines.push(COMMAND_POOL[cmdIndex % COMMAND_POOL.length]);
        cmdIndex++;
        if (termLines.length > 15) termLines.shift();
      }

      // Время в таскбаре меняется раз в минуту, а не раз в кадр: форматирование
      // даты — операция недешёвая, чтобы делать её тридцать раз в секунду
      let cachedTime = '';
      let cachedTimeAt = 0;
      function currentTime(now) {
        if (!cachedTime || now - cachedTimeAt > 10000) {
          cachedTime = new Date().toLocaleTimeString('ru-RU', {
            hour: '2-digit',
            minute: '2-digit',
          });
          cachedTimeAt = now;
        }
        return cachedTime;
      }

      function drawTerminal(cursorOn, now) {
        const w = termCanvas.width;
        const h = termCanvas.height;
        const taskbarH = h * 0.1;

        termCtx.fillStyle = '#0a0a0a';
        termCtx.fillRect(0, 0, w, h - taskbarH);

        termCtx.font = `${22 * ts}px monospace`;
        termCtx.textBaseline = 'top';
        const lineHeight = 30 * ts;
        termLines.forEach((line, i) => {
          termCtx.fillStyle = line.startsWith('✓')
              ? '#2bd97f'
              : line.startsWith('$')
                  ? '#7fe0a8'
                  : '#54946f';
          termCtx.fillText(line, 24 * ts, 14 * ts + i * lineHeight);
        });

        if (cursorOn) {
          const cursorY = 14 * ts + termLines.length * lineHeight;
          termCtx.fillStyle = '#2bd97f';
          termCtx.fillRect(24 * ts, cursorY, 13 * ts, 22 * ts);
        }

        // Обобщённый тёмный таскбар (без копирования конкретной ОС)
        termCtx.fillStyle = '#161616';
        termCtx.fillRect(0, h - taskbarH, w, taskbarH);

        const iconColors = ['#3fa7ff', '#ff5f56', '#2bd97f', '#ffbd2e', '#a066ff'];
        iconColors.forEach((color, i) => {
          const size = taskbarH * 0.5;
          const x = 24 * ts + i * (size + 16 * ts);
          const y = h - taskbarH / 2 - size / 2;
          termCtx.fillStyle = color;
          termCtx.beginPath();
          if (termCtx.roundRect) {
            termCtx.roundRect(x, y, size, size, 6 * ts);
          } else {
            termCtx.rect(x, y, size, size);
          }
          termCtx.fill();
        });

        termCtx.fillStyle = '#cfcfcf';
        termCtx.font = `${20 * ts}px monospace`;
        termCtx.textAlign = 'right';
        termCtx.fillText(currentTime(now), w - 24 * ts, h - taskbarH / 2 + 7 * ts);
        termCtx.textAlign = 'left';

        termTexture.needsUpdate = true;
      }
      pushLine();
      drawTerminal(true, 0);

      const screenMat = new THREE.MeshBasicMaterial({ map: termTexture });
      const screen = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 1.42), screenMat);
      screen.position.set(0, 1.35, 0.13);
      monitor.add(screen);

      // --- Мышка: округлая форма + кольцо RGB-подсветки + провод к монитору ---
      const mouseGroup = new THREE.Group();
      const bodyGeo = new THREE.SphereGeometry(0.14, lite ? 10 : 14, lite ? 7 : 10);
      bodyGeo.scale(1, 0.55, 1.5);
      const mouseBodyMat = new THREE.MeshStandardMaterial({
        color: '#0f0f0f',
        flatShading: true,
        roughness: 0.35,
      });
      const mouseBody = new THREE.Mesh(bodyGeo, mouseBodyMat);
      mouseBody.position.set(0, 0.077, 0);
      mouseGroup.add(mouseBody);

      const rgbColor = new THREE.Color('#2bd9ff');

      // Плоское светящееся кольцо, лежащее на столе под мышкой —
      // именно оно даёт видимую "световую ветку", а не только засветку от лампы
      const ringGeo = new THREE.RingGeometry(0.07, 0.115, lite ? 20 : 32);
      ringGeo.rotateX(-Math.PI / 2);
      const glowMat = new THREE.MeshBasicMaterial({
        color: rgbColor,
        transparent: true,
        opacity: 0.9,
        side: THREE.DoubleSide,
      });
      const glowRing = new THREE.Mesh(ringGeo, glowMat);
      glowRing.position.set(0, 0.002, 0);
      mouseGroup.add(glowRing);

      const mouseLight = new THREE.PointLight(rgbColor, 0.5, 0.9);
      mouseLight.position.set(0, 0.03, 0);
      mouseGroup.add(mouseLight);

      mouseGroup.position.set(1.7, 0.075, 1.0);
      scene.add(mouseGroup);

      // Провод — аккуратная кривая от мышки к основанию монитора
      const cableCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(1.72, 0.085, 1.05),
        new THREE.Vector3(1.2, 0.095, 0.65),
        new THREE.Vector3(0.55, 0.1, 0.38),
        new THREE.Vector3(0.12, 0.1, 0.28),
      ]);
      const cableGeo = new THREE.TubeGeometry(
        cableCurve,
        lite ? 18 : 32,
        0.007,
        lite ? 4 : 6,
        false
      );
      const cableMat = new THREE.MeshStandardMaterial({ color: '#0d0d0d', flatShading: true });
      const cable = new THREE.Mesh(cableGeo, cableMat);
      scene.add(cable);

      if (await nextFrame() === null || cancelled || finished) return;

      let lastBlink = 0;
      let blinkOn = true;
      let lastLine = 0;

      function drawFrame(elapsed) {
        const pose = introPose(elapsed);
        camera.position.z = pose.z;
        camera.fov = pose.fov;
        camera.lookAt(0, 1.35, camera.position.z - 3);
        camera.updateProjectionMatrix();
        const now = elapsed;

        // Курсор мигает, команды бегут — эффект "живого" деплоя
        let terminalChanged = false;
        if (now - lastBlink > 500) {
          blinkOn = !blinkOn;
          lastBlink = now;
          terminalChanged = true;
        }
        if (now - lastLine > 180) {
          pushLine();
          lastLine = now;
          terminalChanged = true;
        }
        if (terminalChanged) drawTerminal(blinkOn, now);

        const hue = (now * 0.00015) % 1;
        rgbColor.setHSL(hue, 0.9, 0.55);
        glowMat.color.copy(rgbColor);
        mouseLight.color.copy(rgbColor);

        // Растущий чёрный круг: стягивается от центра экрана к полной тьме.
        //
        // Раньше на каждом кадре собиралась новая строка radial-gradient и
        // присваивалась в style.background — браузер разбирал её заново и
        // перерисовывал слой во весь экран шестьдесят раз в секунду. Теперь
        // круг нарисован один раз в CSS, а меняются только transform и
        // opacity: их обрабатывает композитор, без перерисовки вообще.
        if (overlayRef.current) {
          overlayRef.current.style.opacity = Math.min(1, pose.blackout * BLACKOUT_OPACITY_MULTIPLIER);
          overlayRef.current.style.transform = `scale(${pose.blackout * 4})`;
        }

        renderer.render(scene, camera);
        return introFullyCovered(pose);
      }

      // Calibrate stationary frames under the loader. Measure the actual
      // frame cadence after shader warmup; allow up to two reductions, not
      // drawing-buffer reallocations halfway through the moving camera.
      async function measureRenderInterval() {
        drawFrame(0);
        let last = await nextFrame();
        if (last === null || cancelled || finished) return null;
        const samples = [];
        for (let i = 0; i < 4; i++) {
          drawFrame(0);
          const now = await nextFrame();
          if (now === null || cancelled || finished) return null;
          samples.push(now - last);
          last = now;
        }
        return medianFrameInterval(samples);
      }

      let renderInterval = await measureRenderInterval();
      if (renderInterval === null || cancelled || finished) return;
      for (let i = 0; i < 2; i++) {
        const actualBudget = canvas.width * canvas.height;
        const budget = nextIntroPixelBudget(actualBudget, minPixelBudget, displayInterval, renderInterval);
        if (budget >= actualBudget) break;
        pixelBudget = budget;
        resizeRenderer();
        renderInterval = await measureRenderInterval();
        if (renderInterval === null || cancelled || finished) return;
      }
      // If even measured low-quality rendering cannot reach ~20 FPS, avoid
      // forcing a slideshow on the visitor. The homepage remains available.
      if (renderInterval > 50) { finish(true); return; }

      handleResize = () => {
        if (cancelled || finished) return;
        try {
          camera.aspect = window.innerWidth / window.innerHeight;
          camera.updateProjectionMatrix();
          resizeRenderer();
          // Keep the prepared frame valid during the fade. During flight the
          // next animation frame renders the new viewport.
          if (containerRef.current?.dataset.phase !== 'playing') drawFrame(0);
        } catch {
          finish(true);
        }
      };
      window.addEventListener('resize', handleResize);

      // Keep the camera still until the fade actually ends. That way not a
      // single moving frame is concealed by the loading screen.
      phase('revealing');
      await dismissStartupLoader();
      if (cancelled || finished) return;
      clearTimeout(watchdog);
      phase('playing');
      let elapsed = 0;
      let previousFrame = null;
      // Very slow/lost rendering must not strand someone in a temporary intro.
      watchdog = setTimeout(() => finish(true), 9000);

      function render(now) {
        if (cancelled || finished) return;
        try {
          if (previousFrame !== null) elapsed = advanceIntroTime(elapsed, now - previousFrame);
          previousFrame = now;
          const covered = drawFrame(elapsed);
          if (covered) finish();
          else rafId = requestAnimationFrame(render);
        } catch {
          finish(true);
        }
      }
      rafId = requestAnimationFrame(render);
    }

    prepare().catch(() => finish(true));

    return () => {
      cancelled = true;
      cancelFrame();
      clearTimeout(watchdog);
      clearTimeout(finishTimer);
      skipRef.current = null;
      canvas.removeEventListener('webglcontextlost', contextLost);
      if (revealComplete) containerRef.current?.removeEventListener('transitionend', revealComplete);
      if (handleResize) window.removeEventListener('resize', handleResize);
      // Dispose even partially constructed scenes (skip, fallback, StrictMode).
      const geometries = new Set(), materials = new Set();
      scene?.traverse(obj => {
        if (obj.geometry) geometries.add(obj.geometry);
        if (obj.material) {
          for (const material of Array.isArray(obj.material) ? obj.material : [obj.material]) materials.add(material);
        }
      });
      geometries.forEach(geometry => geometry.dispose());
      materials.forEach(material => material.dispose());
      woodTexture?.dispose();
      termTexture?.dispose();
      renderer?.dispose();
    };
  }, [onReveal, onFinish]);

  const handleSkip = () => skipRef.current?.();

  return (
      <div ref={containerRef} className={`intro-animation ${hidden ? 'intro-animation--hidden' : ''}`}>
        <canvas ref={canvasRef} className="intro-animation__canvas" />
        <div ref={overlayRef} className="intro-animation__blackout" />
        {!hidden && (
            <button className="intro-animation__skip" onClick={handleSkip}>
              Skip
            </button>
        )}
      </div>
  );
}

export default IntroAnimation;
