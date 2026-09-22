import { useEffect, useState } from 'react';
import {
  X, ArrowLeft, ArrowRight, Eye, EyeOff, Copy as CopyIcon, Check, LoaderCircle,
  CircleCheck, TriangleAlert, Wifi,
} from 'lucide-react';
import { fetchNetwork, probeSetupDevice, sendProvisioning } from '../api/client';
import { deviceState, isLive } from '../lib/devices';

// The board's setup WiFi, from firmware/common/include/device_config.h
// (ZT_SETUP_AP_PASS). Its name is "ZT-<device id>".
const SETUP_PASSWORD = 'zt-setup-1234';
const SETUP_SUBNET = '192.168.4.';
const SSID_KEY = 'zt.ssid';
const GIVE_UP_SEC = 120;
const STEPS = ['network', 'join', 'authorize', 'done'];

const readSsid = () => {
  try { return localStorage.getItem(SSID_KEY) || ''; } catch { return ''; }
};

function CopyChip({ text }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    } catch { /* clipboard unavailable; the text is still selectable */ }
  };
  return (
    <button type="button" className="copy mono" onClick={copy} title="Copy">
      {text} {copied ? <Check size={14} /> : <CopyIcon size={14} />}
    </button>
  );
}

function Check1({ ok, warn, children, hint }) {
  return (
    <div className={`check ${ok ? 'ok' : ''} ${warn ? 'warn' : ''}`}>
      <span className="mark">
        {ok ? <Check size={14} /> : warn ? <TriangleAlert size={13} /> : <LoaderCircle size={14} className="spin" />}
      </span>
      <div>{children}{hint && <small>{hint}</small>}</div>
    </div>
  );
}

export default function ConnectDeviceModal({ devices, now, onClose }) {
  const [step, setStep] = useState('network');
  const [form, setForm] = useState({ ssid: readSsid(), password: '', broker: '' });
  const [showPass, setShowPass] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [net, setNet] = useState(null);       // read BEFORE joining the setup WiFi
  const [found, setFound] = useState(null);   // the device that announced itself
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sentAt, setSentAt] = useState(0);
  const [netNow, setNetNow] = useState(null); // live view of this computer, after sending

  // What network is this computer on right now? Captured up front, because the
  // moment the operator joins the device's setup WiFi this computer's address
  // becomes the setup network's, not the one the device must be told about.
  useEffect(() => {
    let live = true;
    fetchNetwork()
      .then((n) => {
        if (!live) return;
        setNet(n);
        const usable = n.ip && !n.ip.startsWith(SETUP_SUBNET);
        setForm((f) => ({ ...f, ssid: f.ssid || n.ssid || '', broker: usable ? n.ip : f.broker }));
      })
      .catch(() => live && setNet({ ip: null, ssid: null }));
    return () => { live = false; };
  }, []);

  // Step 2: wait for a board in setup mode to answer.
  useEffect(() => {
    if (step !== 'join') return undefined;
    let live = true;
    const look = () =>
      probeSetupDevice()
        .then((r) => {
          if (!live || !r.found) return;
          setFound(r);
          setError(null);
          setStep('authorize');
        })
        .catch(() => {});
    look();
    const t = setInterval(look, 2000);
    return () => { live = false; clearInterval(t); };
  }, [step]);

  // Step 4: watch this computer come back onto the network.
  useEffect(() => {
    if (step !== 'done') return undefined;
    let live = true;
    const look = () =>
      fetchNetwork().then((n) => live && setNetNow(n)).catch(() => live && setNetNow(null));
    look();
    const t = setInterval(look, 3000);
    return () => { live = false; clearInterval(t); };
  }, [step]);

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && !busy && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [busy, onClose]);

  const ssidBytes = new TextEncoder().encode(form.ssid).length;
  const errs = {
    ssid: !form.ssid ? 'Enter the WiFi network name.' : ssidBytes > 32 ? 'Too long (32 bytes max).' : null,
    password:
      form.password && (form.password.length < 8 || form.password.length > 63)
        ? 'Must be 8–63 characters (or empty for an open network).' : null,
    broker: !/^[A-Za-z0-9.-]+$/.test(form.broker)
      ? 'Enter this computer\'s IP address on that network.'
      : form.broker.startsWith(SETUP_SUBNET)
        ? 'That is the device\'s own setup network, not your WiFi.' : null,
  };
  const valid = !errs.ssid && !errs.password && !errs.broker;
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const shown = (k) => (attempted || form[k]) && errs[k];

  const next = () => {
    if (!valid) { setAttempted(true); return; }
    setError(null);
    setStep('join');
  };

  const authorize = async () => {
    setBusy(true);
    setError(null);
    try {
      await sendProvisioning(form);
      try { localStorage.setItem(SSID_KEY, form.ssid); } catch { /* private mode */ }
      setSentAt(Math.floor(Date.now() / 1000));
      setStep('done');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  // ---- derived state for the final step ----
  const target = found && devices.find((d) => d.id === found.device_id);
  const online = Boolean(
    target && target.last_seen >= sentAt - 10 && isLive(deviceState(target, now)),
  );
  const backOnNetwork = Boolean(netNow?.ip && !netNow.ip.startsWith(SETUP_SUBNET));
  const addressMoved = backOnNetwork && form.broker && netNow.ip !== form.broker;
  const timedOut = step === 'done' && !online && sentAt > 0 && now - sentAt > GIVE_UP_SEC;

  const idx = STEPS.indexOf(step);
  const titles = {
    network: ['Connect a device', 'Tell the device which WiFi network to join.'],
    join: ['Join the device\'s setup WiFi', 'A device with no saved network starts its own WiFi and waits here.'],
    authorize: ['Authorize this device', 'Review it, then let it onto your network.'],
    done: online ? ['Device connected', 'It is reporting to the gateway.'] : ['Connecting…', 'The device is restarting onto your network.'],
  };
  const [title, subtitle] = titles[step];

  return (
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="Connect a device">
        <div className="modal-head">
          <div>
            <h2>{title}</h2>
            <p>{subtitle}</p>
          </div>
          <button className="btn btn-icon btn-sm" onClick={onClose} disabled={busy} aria-label="Close"><X size={16} /></button>
        </div>

        <div className="stepper" aria-hidden="true">
          {STEPS.map((s, i) => <i key={s} className={i < idx ? 'done' : i === idx ? 'now' : ''} />)}
        </div>

        {step === 'network' && (
          <div className="form">
            <p className="note">
              The device will join this WiFi and report to <b>this computer</b> (the gateway).
              Use the network this computer is on. The ESP32 only supports <b>2.4&nbsp;GHz</b>.
            </p>
            <div className="field">
              <label htmlFor="ssid">WiFi network name</label>
              <input id="ssid" autoFocus value={form.ssid} onChange={set('ssid')} placeholder="e.g. iphone"
                autoComplete="off" spellCheck="false" aria-invalid={Boolean(shown('ssid'))} />
              {shown('ssid') && <small className="err">{errs.ssid}</small>}
              {!net?.ssid && !form.ssid && <small>This computer can't report its network name, so type it in.</small>}
            </div>
            <div className="field">
              <label htmlFor="pw">WiFi password</label>
              <div className="row">
                <input id="pw" type={showPass ? 'text' : 'password'} value={form.password} onChange={set('password')}
                  placeholder="Leave empty for an open network" autoComplete="off" aria-invalid={Boolean(shown('password'))} />
                <button type="button" className="btn btn-icon" onClick={() => setShowPass((s) => !s)}
                  aria-label={showPass ? 'Hide password' : 'Show password'}>
                  {showPass ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              {shown('password')
                ? <small className="err">{errs.password}</small>
                : <small>Sent straight to the device. The gateway never stores it.</small>}
            </div>
            <div className="field">
              <label htmlFor="broker">This computer's address on that network</label>
              <input id="broker" className="mono" value={form.broker} onChange={set('broker')}
                placeholder="e.g. 172.20.10.3" autoComplete="off" spellCheck="false" aria-invalid={Boolean(shown('broker'))} />
              {shown('broker')
                ? <small className="err">{errs.broker}</small>
                : <small>{net?.ip ? 'Detected automatically. This is where the device will find the MQTT broker.' : 'Could not be detected. Enter it by hand.'}</small>}
            </div>
          </div>
        )}

        {step === 'join' && (
          <div className="form">
            <ol className="steps-list">
              <li><div>Power on the ESP32. A new device (or one reset by holding <b>BOOT</b> for 5 seconds) starts its own setup WiFi.</div></li>
              <li>
                <div>
                  On <b>this computer</b>, join the WiFi named after the device:
                  <div className="copy-list">
                    {devices.length
                      ? devices.map((d) => <CopyChip key={d.id} text={`ZT-${d.id}`} />)
                      : <CopyChip text="ZT-device-a-temp" />}
                  </div>
                </div>
              </li>
              <li><div>Password <CopyChip text={SETUP_PASSWORD} /></div></li>
            </ol>
            <p className="note">
              Keep this page open. Joining that WiFi drops your current one for a minute, and this
              page picks up where it left off once the device is found.
            </p>
            <div className="check"><span className="mark"><LoaderCircle size={14} className="spin" /></span>
              Looking for a device…</div>
            {error && <p className="banner tone-bad"><TriangleAlert size={17} /><span>{error}</span></p>}
          </div>
        )}

        {step === 'authorize' && found && (
          <div className="form">
            <div className="found">
              <CircleCheck size={22} />
              <div>
                <b>{found.device_id}</b>
                <span className="mono">{found.mac} · ready to connect</span>
              </div>
            </div>
            {!found.registered && (
              <p className="banner tone-warn">
                <TriangleAlert size={17} />
                <span>This device isn't enrolled with the gateway. Network access cannot be sent until
                  its device ID and HMAC key are enrolled.</span>
              </p>
            )}
            <div className="note">
              It will join <b>{form.ssid}</b> and report to <b className="mono">{form.broker}:{net?.mqtt_port || 1883}</b>.
              Authorizing hands it those details; it keeps its own identity and signing key.
            </div>
            {error && <p className="banner tone-bad"><TriangleAlert size={17} /><span>{error}</span></p>}
          </div>
        )}

        {step === 'done' && (
          <div className="form">
            <div className="checks">
              <Check1 ok>Network sent to <b>{found?.device_id}</b></Check1>
              <Check1 ok={backOnNetwork}
                hint={backOnNetwork ? `This computer is on ${netNow.ip}` : `Reconnect this computer to “${form.ssid}”.`}>
                This computer is back on your network
              </Check1>
              <Check1 ok={online} warn={timedOut}
                hint={online ? undefined : 'Takes about 25 seconds: it joins WiFi, syncs the clock, then connects.'}>
                {found?.device_id} is online
              </Check1>
            </div>
            {addressMoved && (
              <p className="banner tone-warn">
                <TriangleAlert size={17} />
                <span>This computer's address changed from <b className="mono">{form.broker}</b> to{' '}
                  <b className="mono">{netNow.ip}</b>, but the device was told the old one. Hold <b>BOOT</b> on the
                  device for 5 seconds and run setup again.</span>
              </p>
            )}
            {timedOut && (
              <p className="banner tone-warn">
                <TriangleAlert size={17} />
                <span>Still not connected. Check the password and that “{form.ssid}” is 2.4&nbsp;GHz (on an iPhone hotspot,
                  turn on <b>Maximize Compatibility</b>). After a wrong password the device wipes it and reopens its
                  setup WiFi within a minute or so.</span>
              </p>
            )}
          </div>
        )}

        <div className="modal-foot">
          {step === 'network' && (<><span /><button className="btn btn-primary" onClick={next}>Next <ArrowRight size={16} /></button></>)}
          {step === 'join' && (<button className="btn" onClick={() => setStep('network')}><ArrowLeft size={16} /> Back</button>)}
          {step === 'authorize' && (
            <>
              <button className="btn" onClick={() => { setError(null); setStep('join'); }} disabled={busy}><ArrowLeft size={16} /> Back</button>
              <button className="btn btn-primary" onClick={authorize}
                disabled={busy || !found?.registered}>
                {busy ? <LoaderCircle size={16} className="spin" /> : <Wifi size={16} />} Authorize &amp; connect
              </button>
            </>
          )}
          {step === 'done' && (<><span /><button className={`btn ${online ? 'btn-primary' : ''}`} onClick={onClose}>
            {online ? <><CircleCheck size={16} /> Done</> : 'Close'}</button></>)}
        </div>
      </div>
    </div>
  );
}
