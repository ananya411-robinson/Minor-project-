import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchDevices, fetchEvents, WS_BASE_URL } from '../api/client';

const POLL_MS = 5000;
const HISTORY_POINTS = 40;

// Seconds since the epoch, re-rendering every `ms`. Drives "last seen 3s ago"
// and the online/offline decision without each component running its own timer.
export function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    const t = setInterval(() => setNow(Math.floor(Date.now() / 1000)), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

/**
 * Everything the dashboard knows about the gateway.
 *
 * The gateway only pushes a WebSocket message when a score or status CHANGES,
 * so a healthy device sitting at 100 would never refresh last_seen. Polling is
 * therefore the source of truth and the socket is a fast path that triggers an
 * immediate re-fetch.
 */
export function useGateway() {
  const [devices, setDevices] = useState([]);
  const [events, setEvents] = useState([]);
  const [history, setHistory] = useState([]);
  const [linkUp, setLinkUp] = useState(false);
  const [error, setError] = useState(null);
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async ({ sample = false } = {}) => {
    try {
      const [d, e] = await Promise.all([fetchDevices(), fetchEvents(80)]);
      setDevices(d);
      setEvents(e);
      setError(null);
      setLoaded(true);
      if (sample) {
        // Sample on the poll clock only, so pushes don't bunch points together.
        // A device that has never connected has no score worth plotting.
        const point = { t: Date.now() };
        d.forEach((x) => { point[x.id] = x.last_seen ? x.score : null; });
        setHistory((h) => [...h, point].slice(-HISTORY_POINTS));
      }
    } catch (err) {
      setError(err.message || 'Gateway unreachable');
    }
  }, []);

  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;

  useEffect(() => {
    let closed = false;
    let ws = null;
    let retry = null;

    refreshRef.current({ sample: true });
    const poll = setInterval(() => refreshRef.current({ sample: true }), POLL_MS);

    const connect = () => {
      if (closed) return;
      ws = new WebSocket(WS_BASE_URL);
      ws.onopen = () => setLinkUp(true);
      ws.onmessage = (msg) => {
        try {
          const m = JSON.parse(msg.data);
          if (m.type === 'device_update' || m.type === 'devices_update') refreshRef.current();
        } catch {
          /* ignore non-JSON frames */
        }
      };
      ws.onclose = () => {
        setLinkUp(false);
        if (!closed) retry = setTimeout(connect, 3000);
      };
      ws.onerror = () => ws.close();
    };
    connect();

    return () => {
      // Without the `closed` guard, unmounting fires onclose, which would
      // schedule a reconnect and leak a socket per remount.
      closed = true;
      clearInterval(poll);
      clearTimeout(retry);
      if (ws) ws.close();
    };
  }, []);

  return { devices, events, history, linkUp, error, loaded, refresh };
}
