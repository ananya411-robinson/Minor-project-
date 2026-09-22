import { useMemo, useState } from 'react';
import { Shield, Plus, TriangleAlert, PlugZap } from 'lucide-react';
import { useGateway, useNow } from './hooks/useGateway';
import { deviceState, isLive } from './lib/devices';
import DeviceCard from './components/DeviceCard';
import TopologyGraph from './components/TopologyGraph';
import TrustScoreChart from './components/TrustScoreChart';
import EventLog from './components/EventLog';
import ConnectDeviceModal from './components/ConnectDeviceModal';
import SetupDevicePanel from './components/SetupDevicePanel';

function Kpi({ label, value, hint, tone, text }) {
  return (
    <div className={`kpi ${tone ? `tone-${tone}` : ''}`}>
      <label>{label}</label>
      <strong className={text ? 'text' : ''}>{value}</strong>
      {hint && <small>{hint}</small>}
    </div>
  );
}

export default function App() {
  const { devices, events, history, linkUp, error, loaded, refresh } = useGateway();
  const now = useNow(1000);
  const [wizard, setWizard] = useState(false);

  const summary = useMemo(() => {
    const states = devices.map((d) => deviceState(d, now));
    const live = devices.filter((_, i) => isLive(states[i]));
    const quarantined = states.filter((s) => s === 'quarantined').length;
    const unhealthy = states.filter((s) => s === 'degraded' || s === 'suspicious').length;
    const avg = live.length ? Math.round(live.reduce((a, d) => a + d.score, 0) / live.length) : null;

    let status = { text: 'All trusted', tone: 'ok' };
    if (quarantined) status = { text: 'Device quarantined', tone: 'bad' };
    else if (unhealthy) status = { text: 'Needs attention', tone: 'warn' };
    else if (!live.length) status = { text: 'No devices online', tone: 'mute' };
    return { live: live.length, quarantined, avg, status };
  }, [devices, now]);

  const open = () => setWizard(true);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark"><Shield size={22} /></div>
          <div>
            <h1>Zero-Trust IoT Mesh</h1>
            <p>Continuous device authentication and quarantine</p>
          </div>
        </div>
        <div className="topbar-actions">
          <span className={`pill tone-${linkUp ? 'ok' : 'bad'}`}>
            <span className={`dot ${linkUp ? 'live' : ''}`} />
            {linkUp ? 'Gateway live' : 'Reconnecting…'}
          </span>
          <button className="btn btn-primary" onClick={open}><Plus size={17} /> Connect device</button>
        </div>
      </header>

      {error && (
        <div className="banner tone-bad" role="alert">
          <TriangleAlert size={18} />
          <span><b>Can't reach the gateway.</b> Is <code>python -m gateway.run</code> running on port 8000? ({error})</span>
        </div>
      )}

      <SetupDevicePanel devices={devices} onConnect={open} />

      <section className="kpis">
        <Kpi label="Network status" value={summary.status.text} tone={summary.status.tone} text />
        <Kpi label="Devices online" value={`${summary.live} / ${devices.length}`} hint="published in the last 15s" />
        <Kpi label="Average trust" value={summary.avg ?? '—'} tone={summary.avg == null ? undefined : summary.avg >= 90 ? 'ok' : summary.avg >= 50 ? 'warn' : 'bad'} hint="online devices only" />
        <Kpi label="Quarantined" value={summary.quarantined} tone={summary.quarantined ? 'bad' : undefined} hint="broker access revoked" />
      </section>

      <div className="layout">
        <div className="stack">
          <section>
            <h2 className="section-title">Devices <small>{devices.length}</small></h2>
            {loaded && devices.length === 0 ? (
              <div className="panel empty">
                <PlugZap size={28} />
                <h3>No devices yet</h3>
                <p>Power on an ESP32 and connect it to your network from here.</p>
                <button className="btn btn-primary" onClick={open}><Plus size={17} /> Connect device</button>
              </div>
            ) : (
              <div className="devices">
                {devices.map((d) => (
                  <DeviceCard key={d.id} device={d} now={now} onChanged={refresh} onConnect={open} />
                ))}
              </div>
            )}
          </section>
          <TrustScoreChart history={history} devices={devices} />
        </div>

        <div className="stack">
          <TopologyGraph devices={devices} now={now} />
          <EventLog events={events} />
        </div>
      </div>

      {wizard && <ConnectDeviceModal devices={devices} now={now} onClose={() => setWizard(false)} />}
    </div>
  );
}
