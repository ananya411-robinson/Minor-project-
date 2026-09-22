import { useEffect, useRef, useState } from 'react';
import { ShieldAlert, ShieldCheck, PlugZap, LoaderCircle } from 'lucide-react';
import { setQuarantine } from '../api/client';
import { STATES, deviceState, kindOf, ago } from '../lib/devices';

const RADIUS = 28;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export default function DeviceCard({ device, now, onChanged, onConnect }) {
  const state = deviceState(device, now);
  const { label, tone } = STATES[state];
  const { icon: Icon, label: kind } = kindOf(device.id);

  const [busy, setBusy] = useState(false);
  const [armed, setArmed] = useState(false); // quarantine needs a second click
  const [error, setError] = useState(null);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);

  const run = async (status) => {
    setBusy(true);
    setError(null);
    try {
      await setQuarantine(device.id, status);
      await onChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onQuarantine = () => {
    if (!armed) {
      setArmed(true);
      timer.current = setTimeout(() => setArmed(false), 3000);
      return;
    }
    clearTimeout(timer.current);
    setArmed(false);
    run('quarantined');
  };

  const neverConnected = state === 'new';
  const quarantined = state === 'quarantined';
  const canConnect = neverConnected || state === 'offline';
  const offset = CIRCUMFERENCE * (1 - Math.max(0, Math.min(100, device.score)) / 100);

  return (
    <article className={`card tone-${tone}`}>
      <div className="card-head">
        <span className="card-icon"><Icon size={19} /></span>
        <div className="card-title">
          <h3 title={device.id}>{device.id}</h3>
          <p>{kind}</p>
        </div>
        <span className="pill">
          <span className={`dot ${tone === 'ok' ? 'live' : ''}`} />
          {label}
        </span>
      </div>

      <div className="card-body">
        {neverConnected ? (
          <div className="card-meta">
            <b>Waiting for first connection</b>
            <span>Power the device on and run setup to bring it onto the network.</span>
          </div>
        ) : (
          <>
            <div className="ring" aria-label={`Trust score ${device.score} of 100`}>
              <svg width="66" height="66" viewBox="0 0 66 66">
                <circle className="track" cx="33" cy="33" r={RADIUS} fill="none" strokeWidth="6" />
                <circle
                  className="value" cx="33" cy="33" r={RADIUS} fill="none" strokeWidth="6"
                  strokeLinecap="round" strokeDasharray={CIRCUMFERENCE} strokeDashoffset={offset}
                />
              </svg>
              <b>{device.score}</b>
            </div>
            <div className="card-meta">
              <span>Last seen <b>{ago(now, device.last_seen)}</b></span>
              <span>Broker access <b>{quarantined ? 'revoked' : 'granted'}</b></span>
            </div>
          </>
        )}
      </div>

      {error && <p className="card-error">{error}</p>}

      <div className="card-actions">
        {canConnect && (
          <button className="btn btn-sm" onClick={onConnect}>
            <PlugZap size={15} /> {neverConnected ? 'Connect' : 'Reconnect'}
          </button>
        )}
        {quarantined ? (
          <button className="btn btn-sm btn-good" onClick={() => run('trusted')} disabled={busy}>
            {busy ? <LoaderCircle size={15} className="spin" /> : <ShieldCheck size={15} />} Release
          </button>
        ) : !neverConnected && (
          <button className={`btn btn-sm btn-danger ${armed ? 'armed' : ''}`} onClick={onQuarantine} disabled={busy}>
            {busy ? <LoaderCircle size={15} className="spin" /> : <ShieldAlert size={15} />}
            {armed ? 'Click to confirm' : 'Quarantine'}
          </button>
        )}
      </div>
    </article>
  );
}
