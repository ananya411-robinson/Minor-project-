import { TrendingUp } from 'lucide-react';
import { shortName, TRUSTED_THRESHOLD, QUARANTINE_THRESHOLD } from '../lib/devices';

const W = 560, H = 210, PL = 30, PR = 12, PT = 12, PB = 24;
const COLORS = ['#7f86ff', '#34d399', '#fbbf24', '#f472b6', '#60a5fa', '#a78bfa'];

const clock = (t) => new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

// One polyline per device. A null score (device never connected) breaks the
// line instead of drawing a fake flat 100.
function path(history, id, x, y) {
  let d = '';
  let pen = false;
  history.forEach((p, i) => {
    const v = p[id];
    if (v == null) { pen = false; return; }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)} `;
    pen = true;
  });
  return d;
}

export default function TrustScoreChart({ history, devices }) {
  const x = (i) => PL + (i * (W - PL - PR)) / Math.max(history.length - 1, 1);
  const y = (v) => PT + ((100 - v) * (H - PT - PB)) / 100;
  const ready = history.length > 1 && devices.some((d) => history.some((p) => p[d.id] != null));

  return (
    <section className="panel">
      <div className="panel-head">
        <h2><TrendingUp size={17} /> Trust score history</h2>
        <div className="legend">
          {devices.map((d, i) => (
            <span key={d.id}><i style={{ background: COLORS[i % COLORS.length] }} />{shortName(d.id)}</span>
          ))}
        </div>
      </div>

      {!ready ? (
        <p className="quiet">Collecting data… scores are sampled every 5 seconds once a device is online.</p>
      ) : (
        <div className="svg-wrap">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Trust score of each device over time">
            {[0, 25, 50, 75, 100].map((v) => (
              <g key={v}>
                <line x1={PL} x2={W - PR} y1={y(v)} y2={y(v)} stroke="var(--border)" strokeWidth="1" />
                <text x={PL - 6} y={y(v) + 3.5} textAnchor="end" className="sub">{v}</text>
              </g>
            ))}
            {/* Policy lines from gateway/core/trust_scorer.py */}
            <line x1={PL} x2={W - PR} y1={y(TRUSTED_THRESHOLD)} y2={y(TRUSTED_THRESHOLD)} stroke="var(--warn)" strokeWidth="1" strokeDasharray="4 4" opacity=".55" />
            <line x1={PL} x2={W - PR} y1={y(QUARANTINE_THRESHOLD)} y2={y(QUARANTINE_THRESHOLD)} stroke="var(--bad)" strokeWidth="1" strokeDasharray="4 4" opacity=".6" />
            <text x={W - PR} y={y(TRUSTED_THRESHOLD) - 4} textAnchor="end" className="sub" style={{ fill: 'var(--warn)' }}>suspicious below {TRUSTED_THRESHOLD}</text>
            <text x={W - PR} y={y(QUARANTINE_THRESHOLD) - 4} textAnchor="end" className="sub" style={{ fill: 'var(--bad)' }}>quarantined below {QUARANTINE_THRESHOLD}</text>

            {devices.map((d, i) => {
              const color = COLORS[i % COLORS.length];
              const last = history.length - 1;
              const v = history[last]?.[d.id];
              return (
                <g key={d.id}>
                  <path d={path(history, d.id, x, y)} fill="none" stroke={color} strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
                  {v != null && <circle cx={x(last)} cy={y(v)} r="3.6" fill={color} />}
                </g>
              );
            })}

            <text x={PL} y={H - 6} className="sub">{clock(history[0].t)}</text>
            <text x={W - PR} y={H - 6} textAnchor="end" className="sub">{clock(history[history.length - 1].t)}</text>
          </svg>
        </div>
      )}
    </section>
  );
}
