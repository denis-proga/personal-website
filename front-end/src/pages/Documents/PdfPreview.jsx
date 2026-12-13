import { useEffect, useRef, useState } from 'react';
import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';

GlobalWorkerOptions.workerSrc = workerUrl;

function PdfPage({ document, number }) {
  const box = useRef(null);
  const canvas = useRef(null);
  const [aspectRatio, setAspectRatio] = useState(null);

  useEffect(() => {
    const element = box.current;
    let disposed = false;
    let rendering = null;
    let renderedWidth = 0;
    let revision = 0;
    let observer;

    async function prepare() {
      const page = await document.getPage(number);
      if (disposed) return;
      const natural = page.getViewport({ scale: 1 });
      setAspectRatio(natural.width / natural.height);

      async function draw() {
        const width = Math.min(element.clientWidth, 1400);
        if (!width || renderedWidth === width) return;
        renderedWidth = width;
        const request = ++revision;
        if (rendering) {
          rendering.cancel();
          await rendering.promise.catch(() => {});
        }
        if (disposed || request !== revision) return;
        const viewport = page.getViewport({ scale: width * Math.min(devicePixelRatio || 1, 1.5) / natural.width });
        const target = canvas.current;
        target.width = Math.ceil(viewport.width);
        target.height = Math.ceil(viewport.height);
        rendering = page.render({ canvas: target, viewport });
        await rendering.promise.catch(() => {});
      }

      observer = new ResizeObserver(draw);
      observer.observe(element);
    }

    prepare().catch(() => {});
    return () => {
      disposed = true;
      observer?.disconnect();
      rendering?.cancel();
    };
  }, [document, number]);

  return (
    <span ref={box} className="document-pdf__page" style={aspectRatio ? { aspectRatio } : undefined}>
      <canvas ref={canvas} aria-hidden="true" />
    </span>
  );
}

function DeferredPage({ document, number }) {
  const ref = useRef(null);
  const [visible, setVisible] = useState(number === 1);

  useEffect(() => {
    if (visible) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setVisible(true);
    }, { rootMargin: '250px' });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [visible]);

  return (
    <div ref={ref}>
      {visible ? <PdfPage document={document} number={number} /> : <div className="document-pdf__page" />}
    </div>
  );
}

export default function PdfPreview({ url, thumbnail = false, loading = null, onError }) {
  const [document, setDocument] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let disposed = false;
    const task = getDocument({ url, disableRange: true, isEvalSupported: false });
    task.promise.then(pdf => {
      if (!disposed) setDocument(pdf);
    }).catch(() => {
      if (!disposed) setFailed(true);
    });

    return () => {
      disposed = true;
      task.destroy().catch(() => {});
    };
  }, [url]);

  useEffect(() => {
    if (failed) onError?.();
  }, [failed, onError]);

  if (!document) return failed ? null : loading;
  if (thumbnail) return <PdfPage document={document} number={1} />;

  return (
    <div className="document-pdf">
      {Array.from({ length: document.numPages }, (_, index) => (
        <DeferredPage key={index + 1} document={document} number={index + 1} />
      ))}
    </div>
  );
}
