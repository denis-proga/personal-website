import { useEffect, useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { createFabricRenderer } from './curtainFabric.js';
import { createCanvasFabric } from './curtainCanvas.js';
import './CurtainReveal.css';

gsap.registerPlugin(ScrollTrigger);

const SCROLL_LENGTH = '+=180%';
export const CURTAIN_TRIGGER_ID = 'curtain-projects';
const RINGS_PER_PANEL = 12;

// Keep the original end beat, including the final fold stagger.
const MOBILE_END = 1.046;
const DESKTOP_END = 1.158;

function CurtainReveal({ children }) {
  const containerRef = useRef(null);
  const stageRef = useRef(null);
  const fabricRef = useRef(null);
  const fallbackRef = useRef(null);
  const canvas2dRef = useRef(null);
  const railRef = useRef(null);

  useEffect(() => {
    const container = containerRef.current;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const stage = stageRef.current;
    const canvas = fabricRef.current;
    const fallback = fallbackRef.current;
    const rail = railRef.current;
    const rings = [...rail.querySelectorAll('.curtain-rail__ring')];
    const frame = { pull: 0, gather: 0, opacity: 1, railLift: 0, offset: 0, lag: 0 };

    let width = 0;
    let height = 0;
    let scale = 0;
    let visible = false;
    let renderer;
    let previousPose;
    let followFrame = 0;
    let lastTime = 0;
    let hemPull = 0;
    function scheduleFabric() {
      if (visible && !document.hidden && !followFrame) {
        followFrame = requestAnimationFrame(() => {
          followFrame = 0;
          render();
        });
      }
    }

    function render() {
      if (!visible || document.hidden || !width || !height) return;
      const pose = Math.round(timeline.time() * 1000);
      const now = performance.now();
      const elapsed = now - lastTime;
      lastTime = now;
      const delta = frame.pull - hemPull;
      if (elapsed > 250 || Math.abs(delta) < 0.00035 || frame.pull === 0 || frame.pull === 1) {
        hemPull = frame.pull;
      } else {
        hemPull += delta * (1 - Math.exp(-elapsed / 125));
        scheduleFabric();
      }
      const drag = Math.max(-0.16, Math.min(0.16, frame.pull - hemPull));
      if (pose === previousPose && drag === frame.drag) return;
      frame.drag = drag;
      previousPose = pose;

      frame.lag = 4 * frame.pull * (1 - frame.pull);
      frame.offset = -0.206 * frame.pull;
      const topWidth = 0.502 * (1 - 0.78 * frame.gather);
      const offset = frame.offset * width;
      const span = topWidth * width;
      const inset = Math.min(20, width * 0.05);
      for (let i = 0; i < RINGS_PER_PANEL; i++) {
        const x = offset + inset + (span - inset * 1.25) * i / (RINGS_PER_PANEL - 1);
        rings[i].style.transform = `translateX(${x}px)`;
        rings[i + RINGS_PER_PANEL].style.transform = `translateX(${-x}px)`;
      }

      if (!stage.hasAttribute('data-rings-positioned')) stage.dataset.ringsPositioned = '';
      if (renderer) {
        renderer.draw(frame);

      } else {
        const bottom = frame.offset + 0.502 * (1 - 0.70 * frame.gather) + 0.062 * frame.lag + frame.drag * frame.lag * 0.32;
        fallback.style.opacity = frame.opacity;
        fallback.style.setProperty('--fabric-offset', `${frame.offset * 100}%`);
        fallback.style.setProperty('--fabric-top', `${(frame.offset + topWidth) * 100}%`);
        fallback.style.setProperty('--fabric-bottom', `${bottom * 100}%`);
      }
    }

    function measure() {
      if (!visible) return;
      const nextWidth = stage.clientWidth;
      const nextHeight = stage.clientHeight;
      const nextScale = window.devicePixelRatio;
      if (!nextWidth || !nextHeight) return;
      if (renderer === undefined) {
        renderer = createFabricRenderer(canvas);
        if (renderer) stage.dataset.fabric = 'mesh';
        else {
          renderer = createCanvasFabric(canvas2dRef.current);
          if (renderer) stage.dataset.fabric = 'canvas';
        }
      }
      if (width !== nextWidth || height !== nextHeight || scale !== nextScale) {
        width = nextWidth;
        height = nextHeight;
        scale = nextScale;
        renderer?.resize(width, height);
        previousPose = undefined;
      }
      render();
    }

    let timeline;
    const ctx = gsap.context(() => {
      timeline = gsap.timeline({
        scrollTrigger: {
          id: CURTAIN_TRIGGER_ID,
          trigger: container,
          start: 'top top',
          end: SCROLL_LENGTH,
          pin: true,
          scrub: 0.6,
          anticipatePin: 1,
        },
      });

      const duration = window.innerWidth < 760 ? MOBILE_END : DESKTOP_END;
      timeline.to(frame, { pull: 1, ease: 'sine.inOut', duration }, 0)
        .to(frame, { gather: 1, ease: 'power1.inOut', duration: duration * 0.94 }, 0.02)
        .to(rail, { opacity: 0, y: -34, ease: 'power1.out', duration: 0.12 }, 0.74)
        .to(frame, { railLift: 34, ease: 'power1.out', duration: 0.12 }, 0.74)
        .set(frame, { opacity: 0 }, duration)
        .set(stage, { autoAlpha: 0 }, duration);
      timeline.eventCallback('onUpdate', scheduleFabric);
    }, container);

    const intersection = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) measure();
    }, { rootMargin: '120px 0px' });
    intersection.observe(stage);

    const resize = new ResizeObserver(measure);
    resize.observe(stage);

    function loseContext(event) {
      event.preventDefault();
      renderer = createCanvasFabric(canvas2dRef.current);
      if (renderer) {
        renderer.resize(width, height);
        stage.dataset.fabric = 'canvas';
      } else delete stage.dataset.fabric;
      previousPose = undefined;
      render();
    }

    function restoreContext() {
      renderer = undefined;
      scale = 0;
      measure();
    }

    canvas.addEventListener('webglcontextlost', loseContext);
    canvas.addEventListener('webglcontextrestored', restoreContext);
    window.addEventListener('resize', measure);
    document.addEventListener('visibilitychange', measure);

    return () => {
      cancelAnimationFrame(followFrame);
      visible = false;
      intersection.disconnect();
      resize.disconnect();
      canvas.removeEventListener('webglcontextlost', loseContext);
      canvas.removeEventListener('webglcontextrestored', restoreContext);
      window.removeEventListener('resize', measure);
      document.removeEventListener('visibilitychange', measure);
      renderer?.dispose();
      delete stage.dataset.fabric;
      delete stage.dataset.ringsPositioned;
      ctx.revert();
    };
  }, []);

  return (
    <div className="curtain-reveal" ref={containerRef}>
      <div className="curtain-reveal__stage" ref={stageRef} aria-hidden="true">
        <div className="curtain-fallback" ref={fallbackRef}>
          <div className="curtain-fallback__panel" />
          <div className="curtain-fallback__panel" />
        </div>
        <canvas className="curtain-fabric curtain-fabric--canvas" ref={canvas2dRef} width={1} height={1} />
        <canvas className="curtain-fabric curtain-fabric--mesh" ref={fabricRef} width={1} height={1} />

        <div className="curtain-rail" ref={railRef}>
          <div className="curtain-rail__bar" />
          {['left', 'right'].map((side) => (
            <div className={`curtain-rail__rings curtain-rail__rings--${side}`} key={side}>
              {Array.from({ length: RINGS_PER_PANEL }, (_, i) => (
                <span key={i} className="curtain-rail__ring" />
              ))}
            </div>
          ))}
          <span className="curtain-rail__cap curtain-rail__cap--left" />
          <span className="curtain-rail__cap curtain-rail__cap--right" />
        </div>
      </div>

      {children}
    </div>
  );
}

export default CurtainReveal;
