import { createContext, useContext, useEffect, useState } from 'react';

// Direct entries keep their existing startup sequence. Only a client-side
// navigation holds the destination's entrance animation at its first frame.
export const RouteMotionContext = createContext({ entered: true, internal: false });
export const useRouteMotion = () => useContext(RouteMotionContext);

// A persistent layout (the homepage behind a project) must never restart an
// already-running animation just because its nested route changes.
export function useEntranceReady() {
  const { entered } = useRouteMotion();
  const [started, setStarted] = useState(entered);
  useEffect(() => { if (entered) setStarted(true); }, [entered]);
  return started || entered;
}
