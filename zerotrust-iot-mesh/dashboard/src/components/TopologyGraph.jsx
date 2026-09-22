import { Network } from 'lucide-react';
import { STATES, deviceState, isLive, shortName } from '../lib/devices';

// Narrow viewBox on purpose: the panel is ~440px wide, so a 460 viewBox renders
// text near its true size instead of shrinking labels to unreadable.
const W = 460;
const ROUTER = { x: 232 };
const GATEWAY = { x: 398 };
const DEVICE_X = 60;

// Devices -> WiFi router -> Gateway (MQTT broker). The router is drawn as
// neutral infrastructure: the gateway cannot observe it, so it is never shown
// as up or down, only as the hop the traffic takes.
export default function TopologyGraph({ devices, now }) {
  const n = Math.max(devices.length, 1);
  const H = Math.max(230, 60 + n * 64);
  const midY = H / 2;

  const nodes = devices.map((d, i) => {
    const state = deviceState(d, now);
    return { d, state, tone: STATES[state].tone, y: (H / n) * (i + 0.5) };
  });
  const anyLive = nodes.some((x) => isLive(x.state));

  return (
    <section className="panel">
      <div className="panel-head">
        <h2><Network size={17} /> Network topology</h2>
      </div>
      <div className="svg-wrap">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Devices connect through a WiFi router to the gateway">
          {/* router -> gateway */}
          <line x1={ROUTER.x} y1={midY} x2={GATEWAY.x} y2={midY}
            stroke={anyLive ? 'var(--ok)' : 'var(--border-strong)'} strokeWidth="2"
            strokeDasharray={anyLive ? '0' : '5 5'} opacity={anyLive ? 0.7 : 0.6} />

          {/* device -> router */}
          {nodes.map(({ d, state, tone, y }) => {
            const live = isLive(state);
            const color = `var(--${tone === 'mute' ? 'border-strong' : tone})`;
            return (
              <g key={d.id}>
                <line x1={DEVICE_X} y1={y} x2={ROUTER.x} y2={midY} stroke={color} strokeWidth="2"
                  strokeDasharray={live ? '0' : '5 5'} opacity={live ? 0.75 : 0.7} />
                {state === 'quarantined' && (
                  <text x={(DEVICE_X + ROUTER.x) / 2} y={(y + midY) / 2 - 6} textAnchor="middle"
                    style={{ fill: 'var(--bad)', fontWeight: 700, fontSize: 11 }}>
                    blocked
                  </text>
                )}
              </g>
            );
          })}

          {/* device nodes */}
          {nodes.map(({ d, state, tone, y }) => (
            <g key={`n-${d.id}`} transform={`translate(${DEVICE_X} ${y})`}>
              <circle r="17" fill="var(--bg)" stroke={`var(--${tone === 'mute' ? 'faint' : tone})`} strokeWidth="2.5" />
              <circle r="5" fill={`var(--${tone === 'mute' ? 'faint' : tone})`} />
              <text y="-25" textAnchor="middle">{shortName(d.id)}</text>
              <text y="34" textAnchor="middle" className="sub">{STATES[state].label.toLowerCase()}</text>
            </g>
          ))}

          {/* router */}
          <g transform={`translate(${ROUTER.x} ${midY})`}>
            <rect x="-30" y="-14" width="60" height="28" rx="8" fill="var(--bg)" stroke="var(--border-strong)" strokeWidth="2" />
            <circle cx="-14" cy="0" r="2.6" fill="var(--faint)" />
            <circle cx="-4" cy="0" r="2.6" fill="var(--faint)" />
            <circle cx="6" cy="0" r="2.6" fill="var(--faint)" />
            <path d="M-12 -14 L-18 -26 M12 -14 L18 -26" stroke="var(--border-strong)" strokeWidth="2" strokeLinecap="round" />
            <text y="34" textAnchor="middle">WiFi router</text>
          </g>

          {/* gateway */}
          <g transform={`translate(${GATEWAY.x} ${midY})`}>
            <rect x="-24" y="-24" width="48" height="20" rx="6" fill="var(--bg)" stroke="var(--accent)" strokeWidth="2.5" />
            <rect x="-24" y="2" width="48" height="20" rx="6" fill="var(--bg)" stroke="var(--accent)" strokeWidth="2.5" />
            <circle cx="-13" cy="-14" r="2.5" fill="var(--accent)" />
            <circle cx="-13" cy="12" r="2.5" fill="var(--accent)" />
            <text y="42" textAnchor="middle">Gateway</text>
            <text y="55" textAnchor="middle" className="sub">MQTT broker :1883</text>
          </g>
        </svg>
      </div>
    </section>
  );
}
