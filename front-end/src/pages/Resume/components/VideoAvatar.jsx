import { useEffect, useState } from 'react';
import { loadResumePhoto } from '../resumeApi';
import './VideoAvatar.css';

export default function VideoAvatar({ alt }) {
  const [src, setSrc] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl;
    loadResumePhoto(controller.signal).then(photo => {
      if (!controller.signal.aborted) {
        objectUrl = URL.createObjectURL(photo);
        setSrc(objectUrl);
      }
    }).catch(() => {
      // The text and parchment can open even if the portrait is unavailable.
    });

    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, []);

  return (
    <div className="video-avatar">
      {src && <img className="video-avatar__img" src={src} alt={alt} draggable="false" />}
    </div>
  );
}
