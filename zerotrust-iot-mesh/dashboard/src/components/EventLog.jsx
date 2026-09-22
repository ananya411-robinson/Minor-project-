import { useState } from 'react';
import { Terminal } from 'lucide-react';
import { classify, isRoutine } from '../lib/events';

const clock = (ts) =>
  new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

export default function EventLog({ events }) {
  const [showRoutine, setShowRoutine] = useState(false);
  const [open, setOpen] = useState(null);

  const rows = (showRoutine ? events : events.filter((e) => !isRoutine(e.event_type))).slice(0, 40);

  return (
    <section className="panel">
      <div className="panel-head">
        <h2><Terminal size={17} /> Security events</h2>
        <label className="switch">
          <input type="checkbox" checked={showRoutine} onChange={(e) => setShowRoutine(e.target.checked)} />
          Routine telemetry
        </label>
      </div>

      <div className="events">
        {rows.length === 0 && (
          <p className="quiet">
            {events.length ? 'Nothing needs attention. Routine telemetry is hidden.' : 'No events yet.'}
          </p>
        )}
        {rows.map((e) => {
          const { label, tone, icon: Icon } = classify(e.event_type);
          const expandable = Boolean(e.details);
          return (
            <button
              key={e.id}
              type="button"
              className={`event tone-${tone} ${expandable ? 'has-details' : ''}`}
              onClick={() => expandable && setOpen(open === e.id ? null : e.id)}
            >
              <Icon size={16} className="ev-icon" />
              <div className="ev-main">
                <div className="ev-top">
                  <span className="tag">{label}</span>
                  <span className="ev-dev">{e.device_id}</span>
                </div>
                <div className="ev-msg">{e.message}</div>
                {open === e.id && <div className="ev-details mono">{e.details}</div>}
              </div>
              <span className="ev-time">{clock(e.timestamp)}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
