import { Thermometer, Activity, ToggleRight, Cpu } from 'lucide-react';

// A device is "live" if it published within three 5s beats
// (firmware TELEMETRY_INTERVAL_SEC). last_seen is the device's own NTP-synced
// epoch and the gateway rejects anything >10s off its clock, so comparing it to
// this computer's clock is consistent with what the backend enforces.
export const LIVE_WINDOW_SEC = 15;

// gateway/core/trust_scorer.py: >=50 trusted, 20-49 suspicious, <20 quarantined.
export const TRUSTED_THRESHOLD = 50;
export const QUARANTINE_THRESHOLD = 20;
const HEALTHY_SCORE = 90;

export const STATES = {
  online: { label: 'Online', tone: 'ok' },
  degraded: { label: 'Degraded', tone: 'warn' },
  suspicious: { label: 'Suspicious', tone: 'warn' },
  quarantined: { label: 'Quarantined', tone: 'bad' },
  offline: { label: 'Offline', tone: 'mute' },
  new: { label: 'Not connected', tone: 'mute' },
};

// Live = currently talking to the gateway (whatever its trust level).
export const isLive = (state) => ['online', 'degraded', 'suspicious'].includes(state);

export function deviceState(d, nowSec) {
  if (d.status === 'quarantined') return 'quarantined';
  if (!d.last_seen) return 'new';
  if (nowSec - d.last_seen > LIVE_WINDOW_SEC) return 'offline';
  if (d.status === 'suspicious' || d.score < TRUSTED_THRESHOLD) return 'suspicious';
  if (d.score < HEALTHY_SCORE) return 'degraded';
  return 'online';
}

const KINDS = [
  ['temp', { icon: Thermometer, label: 'Temperature sensor' }],
  ['motion', { icon: Activity, label: 'Motion detector' }],
  ['actuator', { icon: ToggleRight, label: 'Smart actuator' }],
];

export function kindOf(id) {
  const hit = KINDS.find(([key]) => id.includes(key));
  return hit ? hit[1] : { icon: Cpu, label: 'IoT device' };
}

// "device-a-temp" -> "A · temp"
export function shortName(id) {
  const m = id.match(/^device-([a-z0-9]+)-(.+)$/i);
  return m ? `${m[1].toUpperCase()} · ${m[2]}` : id;
}

export function ago(nowSec, ts) {
  if (!ts) return 'never';
  const s = Math.max(0, Math.round(nowSec - ts));
  if (s < 5) return 'just now';
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  // "Sep 8", never "08/09/2026": that reads as two different dates by locale.
  return new Date(ts * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' });
}
