import { ShieldAlert, ShieldCheck, Key, TriangleAlert, RefreshCw, Wifi, Info, Activity } from 'lucide-react';

// The gateway mixes upper- and lower-case event types
// (quarantine_manager: QUARANTINED / RELEASED; mqtt_listener: auth_failure,
// status_change, session_restart, telemetry; routes_provision: provisioning).
// Normalise once here so no component has to know the spellings.
export function classify(type) {
  switch (String(type || '').toLowerCase()) {
    case 'quarantined':
    case 'quarantine':
      return { label: 'Quarantined', tone: 'bad', icon: ShieldAlert };
    case 'released':
    case 'unquarantine':
      return { label: 'Released', tone: 'ok', icon: ShieldCheck };
    case 'auth_failure':
    case 'replay_attack':
      return { label: 'Auth failure', tone: 'bad', icon: Key };
    case 'anomaly':
      return { label: 'Anomaly', tone: 'warn', icon: TriangleAlert };
    case 'status_change':
      return { label: 'Status change', tone: 'warn', icon: RefreshCw };
    case 'session_restart':
      return { label: 'Restarted', tone: 'info', icon: RefreshCw };
    case 'provisioning':
      return { label: 'Network', tone: 'info', icon: Wifi };
    case 'system':
      return { label: 'System', tone: 'mute', icon: Info };
    default:
      return { label: 'Telemetry', tone: 'mute', icon: Activity };
  }
}

// One row per device every 5s would bury everything that matters.
export const isRoutine = (type) => String(type || '').toLowerCase() === 'telemetry';
