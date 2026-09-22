import { PlugZap, ShieldCheck, Wifi } from 'lucide-react';
import { kindOf, shortName } from '../lib/devices';

const FALLBACK_DEVICES = [
  { id: 'device-a-temp' },
  { id: 'device-b-motion' },
  { id: 'device-c-actuator' },
];

export default function SetupDevicePanel({ devices, onConnect }) {
  const setupDevices = devices.length ? devices.slice(0, 3) : FALLBACK_DEVICES;

  return (
    <section className="setup-panel" aria-labelledby="setup-title">
      <div className="setup-copy">
        <span className="eyebrow"><Wifi size={14} /> WiFi onboarding</span>
        <h2 id="setup-title">Connect an ESP32 device</h2>
        <p>
          Power on a new board, start setup here, then join its temporary WiFi.
          The gateway checks that the device is enrolled before sending your router credentials.
        </p>
        <button className="btn btn-primary" onClick={onConnect}>
          <PlugZap size={16} /> Start device setup
        </button>
      </div>

      <div className="setup-networks" aria-label="Supported setup networks">
        <span className="setup-state"><ShieldCheck size={14} /> Enrollment checked before access</span>
        {setupDevices.map((device) => {
          const { icon: Icon, label } = kindOf(device.id);
          return (
            <div className="setup-network" key={device.id}>
              <span className="setup-icon"><Icon size={17} /></span>
              <span><b>{shortName(device.id)}</b><small>{label} · ZT-{device.id}</small></span>
            </div>
          );
        })}
      </div>
    </section>
  );
}
