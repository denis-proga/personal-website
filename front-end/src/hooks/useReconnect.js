import { useEffect } from 'react';

// Retry when connectivity returns or the visitor comes back to the tab.
// Only attach listeners to failed reads, not healthy pages or writes.
export default function useReconnect(failed, retry) {
  useEffect(() => {
    if (!failed) return;
    function visible() { if (!document.hidden) retry(); }
    window.addEventListener('online', retry);
    document.addEventListener('visibilitychange', visible);
    return () => {
      window.removeEventListener('online', retry);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [failed, retry]);
}
