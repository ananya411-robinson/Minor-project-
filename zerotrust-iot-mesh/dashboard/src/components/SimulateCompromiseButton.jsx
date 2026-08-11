import React, { useState } from 'react';
import { Skull, RefreshCw, Send, AlertOctagon, Flame } from 'lucide-react';
import { sendDeviceCommand } from '../api/client';
import { API_BASE_URL } from '../api/client';

export default function SimulateCompromiseButton({ devices, onRefresh }) {
  const [targetDevice, setTargetDevice] = useState('device-a-temp');
  const [loading, setLoading] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [deviceCMisbehave, setDeviceCMisbehave] = useState(false);

  const runAttack = async (attackType) => {
    setLoading(true);
    setStatusMessage('');
    try {
      const response = await fetch(`${API_BASE_URL}/devices/${targetDevice}/simulate-attack`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ attack_type: attackType })
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || 'Attack simulation failed');
      }
      setStatusMessage(`[SUCCESS] ${data.message || 'Attack triggered successfully!'}`);
      onRefresh();
    } catch (err) {
      setStatusMessage(`[ERROR] ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  const toggleDeviceCMisbehaveMode = async () => {
    setLoading(true);
    setStatusMessage('');
    try {
      const command = deviceCMisbehave ? 'MISBEHAVE_OFF' : 'MISBEHAVE_ON';
      await sendDeviceCommand('device-c-actuator', command);
      setDeviceCMisbehave(!deviceCMisbehave);
      setStatusMessage(`[SUCCESS] Sent ${command} command to device-c-actuator`);
      onRefresh();
    } catch (err) {
      setStatusMessage(`[ERROR] ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div 
      className="glass-panel" 
      style={{
        padding: '24px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
        border: '1px solid rgba(239, 68, 68, 0.15)',
        position: 'relative'
      }}
    >
      {/* Glow Effect */}
      <div 
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: '4px',
          backgroundColor: 'var(--danger)',
          opacity: 0.8
        }}
      />

      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', borderBottom: '1px solid rgba(255,255,255,0.05)', paddingBottom: '12px' }}>
        <Skull size={18} style={{ color: 'var(--danger)' }} />
        <h3 style={{ fontSize: '16px', fontWeight: 600 }}>Zero-Trust Attack Simulation Sandbox</h3>
      </div>

      {/* Selector and Actions Layout */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        {/* Device selector */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
          <label style={{ fontSize: '11px', color: 'var(--text-muted)', fontWeight: 600 }}>SELECT TARGET DEVICE</label>
          <select
            value={targetDevice}
            onChange={(e) => setTargetDevice(e.target.value)}
            style={{
              padding: '10px',
              borderRadius: '8px',
              border: '1px solid rgba(255,255,255,0.08)',
              background: '#0d1122',
              color: 'var(--text-main)',
              fontSize: '13px',
              cursor: 'pointer',
              outline: 'none'
            }}
          >
            {devices.map(d => (
              <option key={d.device_id} value={d.device_id}>
                {d.device_id} (Score: {d.trust_score}, Status: {d.status})
              </option>
            ))}
          </select>
        </div>

        {/* Attack Actions grid */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '10px' }}>
          <button
            onClick={() => runAttack('replay')}
            disabled={loading}
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              padding: '12px 6px',
              borderRadius: '8px',
              border: '1px solid rgba(245, 158, 11, 0.25)',
              background: 'rgba(245, 158, 11, 0.05)',
              color: 'var(--warning)',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
              transition: 'all 0.2s'
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(245, 158, 11, 0.15)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(245, 158, 11, 0.05)'; }}
          >
            <RefreshCw size={16} /> REPLAY ATTACK
          </button>

          <button
            onClick={() => runAttack('tampering')}
            disabled={loading}
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              padding: '12px 6px',
              borderRadius: '8px',
              border: '1px solid rgba(239, 68, 68, 0.25)',
              background: 'rgba(239, 68, 68, 0.05)',
              color: 'var(--danger)',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
              transition: 'all 0.2s'
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.15)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.05)'; }}
          >
            <Send size={16} /> BAD SIGNATURE
          </button>

          <button
            onClick={() => runAttack('flooding')}
            disabled={loading}
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              padding: '12px 6px',
              borderRadius: '8px',
              border: '1px solid rgba(239, 68, 68, 0.25)',
              background: 'rgba(239, 68, 68, 0.05)',
              color: 'var(--danger)',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
              transition: 'all 0.2s'
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.15)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.05)'; }}
          >
            <Flame size={16} /> FLOOD PORT
          </button>
        </div>

        {/* Separator */}
        <div style={{ height: '1px', background: 'rgba(255,255,255,0.05)', margin: '4px 0' }} />

        {/* Hardware-level simulator compromise */}
        <button
          onClick={toggleDeviceCMisbehaveMode}
          disabled={loading}
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '8px',
            padding: '12px',
            borderRadius: '8px',
            border: deviceCMisbehave ? '1px solid rgba(16, 185, 129, 0.4)' : '1px solid rgba(239, 68, 68, 0.4)',
            background: deviceCMisbehave ? 'rgba(16, 185, 129, 0.05)' : 'rgba(239, 68, 68, 0.05)',
            color: deviceCMisbehave ? 'var(--success)' : 'var(--danger)',
            fontSize: '13px',
            fontWeight: 700,
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = deviceCMisbehave ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)'; }}
          onMouseLeave={(e) => { e.currentTarget.style.background = deviceCMisbehave ? 'rgba(16, 185, 129, 0.05)' : 'rgba(239, 68, 68, 0.05)'; }}
        >
          <AlertOctagon size={16} /> 
          {deviceCMisbehave ? "STOP DEVICE C MISBEHAVIOR" : "COMPROMISE DEVICE C (HARDWARE SIM)"}
        </button>

        {/* Message area */}
        {statusMessage && (
          <div 
            style={{
              padding: '10px',
              borderRadius: '6px',
              fontSize: '11px',
              fontFamily: 'monospace',
              background: 'rgba(0,0,0,0.2)',
              color: statusMessage.startsWith('[SUCCESS]') ? 'var(--success)' : 'var(--danger)',
              borderLeft: `2px solid ${statusMessage.startsWith('[SUCCESS]') ? 'var(--success)' : 'var(--danger)'}`,
              maxHeight: '60px',
              overflowY: 'auto'
            }}
          >
            {statusMessage}
          </div>
        )}
      </div>
    </div>
  );
}
