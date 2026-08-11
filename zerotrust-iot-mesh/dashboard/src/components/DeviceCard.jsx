import React, { useState } from 'react';
import { Shield, ShieldAlert, RotateCcw, Power, AlertTriangle, Cpu } from 'lucide-react';
import { toggleQuarantine, resetDevice, sendDeviceCommand } from '../api/client';

export default function DeviceCard({ device, onRefresh }) {
  const [loading, setLoading] = useState(false);
  const { device_id, status, trust_score, last_seq, last_timestamp } = device;

  const isQuarantined = status === 'quarantined';
  
  // Decide border and color themes
  let statusColor = 'var(--success)';
  let glowClass = 'glow-success';
  let borderClass = 'rgba(16, 185, 129, 0.2)';
  
  if (isQuarantined) {
    statusColor = 'var(--danger)';
    glowClass = 'glow-danger';
    borderClass = 'rgba(239, 68, 68, 0.3)';
  } else if (trust_score < 100) {
    statusColor = 'var(--warning)';
    glowClass = 'glow-warning';
    borderClass = 'rgba(245, 158, 11, 0.3)';
  }

  const handleQuarantineToggle = async () => {
    setLoading(true);
    try {
      const nextStatus = isQuarantined ? 'trusted' : 'quarantined';
      await toggleQuarantine(device_id, nextStatus);
      onRefresh();
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleReset = async () => {
    setLoading(true);
    try {
      await resetDevice(device_id);
      onRefresh();
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleCommand = async (cmd) => {
    setLoading(true);
    try {
      await sendDeviceCommand(device_id, cmd);
      onRefresh();
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div 
      className="glass-panel" 
      style={{
        padding: '24px',
        border: `1px solid ${borderClass}`,
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
        position: 'relative',
        overflow: 'hidden'
      }}
    >
      {/* Top Banner Indicator */}
      <div 
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: '4px',
          backgroundColor: statusColor,
          opacity: 0.8
        }}
      />

      {/* Header Info */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Cpu size={20} style={{ color: statusColor }} />
          <h3 style={{ fontSize: '18px', fontWeight: 600 }}>{device_id}</h3>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span 
            className="pulse-dot" 
            style={{ backgroundColor: statusColor }}
          />
          <span style={{ 
            fontSize: '12px', 
            fontWeight: 700, 
            textTransform: 'uppercase', 
            color: statusColor,
            letterSpacing: '0.05em' 
          }}>
            {status}
          </span>
        </div>
      </div>

      {/* Trust Score Gauge */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 0' }}>
        <div>
          <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Trust Score</span>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: '4px' }}>
            <span style={{ fontSize: '36px', fontWeight: 800, color: statusColor }}>{trust_score}</span>
            <span style={{ fontSize: '14px', color: 'var(--text-muted)' }}>/100</span>
          </div>
        </div>
        
        {/* SVG Circular Progress Gauge */}
        <svg width="60" height="60" viewBox="0 0 36 36">
          <path
            d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
            fill="none"
            stroke="rgba(255,255,255,0.05)"
            strokeWidth="3"
          />
          <path
            d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
            fill="none"
            stroke={statusColor}
            strokeDasharray={`${trust_score}, 100`}
            strokeWidth="3.5"
            strokeLinecap="round"
            style={{ transition: 'stroke-dasharray 0.5s ease-in-out' }}
          />
        </svg>
      </div>

      {/* Telemetry Stats */}
      <div 
        style={{
          background: 'rgba(255, 255, 255, 0.02)',
          padding: '12px',
          borderRadius: '10px',
          fontSize: '13px',
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: '8px',
          border: '1px solid rgba(255,255,255,0.03)'
        }}
      >
        <div>
          <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '11px' }}>Last Sequence</span>
          <span style={{ fontFamily: 'monospace', fontWeight: 600 }}>{last_seq || 'N/A'}</span>
        </div>
        <div>
          <span style={{ color: 'var(--text-muted)', display: 'block', fontSize: '11px' }}>Last Seen</span>
          <span style={{ fontWeight: 600 }}>
            {last_timestamp ? new Date(last_timestamp * 1000).toLocaleTimeString() : 'Never'}
          </span>
        </div>
      </div>

      {/* Actuator commands interface (for Device C only) */}
      {device_id === 'device-c-actuator' && !isQuarantined && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', padding: '4px 0' }}>
          <span style={{ fontSize: '11px', color: 'var(--text-muted)', fontWeight: 600 }}>ACTUATOR CONTROLS</span>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
            <button
              onClick={() => handleCommand('ON')}
              disabled={loading}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '6px',
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid rgba(16, 185, 129, 0.3)',
                background: 'rgba(16, 185, 129, 0.05)',
                color: 'var(--success)',
                fontWeight: 600,
                cursor: 'pointer',
                transition: 'all 0.2s'
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(16, 185, 129, 0.15)'; }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(16, 185, 129, 0.05)'; }}
            >
              <Power size={14} /> ON
            </button>
            <button
              onClick={() => handleCommand('OFF')}
              disabled={loading}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '6px',
                padding: '8px 12px',
                borderRadius: '8px',
                border: '1px solid rgba(239, 68, 68, 0.3)',
                background: 'rgba(239, 68, 68, 0.05)',
                color: 'var(--danger)',
                fontWeight: 600,
                cursor: 'pointer',
                transition: 'all 0.2s'
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.15)'; }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.05)'; }}
            >
              <Power size={14} /> OFF
            </button>
          </div>
        </div>
      )}

      {/* Control Buttons */}
      <div 
        style={{
          marginTop: 'auto',
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: '10px',
          paddingTop: '8px',
          borderTop: '1px solid rgba(255,255,255,0.05)'
        }}
      >
        <button
          onClick={handleQuarantineToggle}
          disabled={loading}
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '6px',
            padding: '10px',
            borderRadius: '8px',
            border: isQuarantined ? '1px solid rgba(16, 185, 129, 0.4)' : '1px solid rgba(239, 68, 68, 0.4)',
            background: isQuarantined ? 'rgba(16, 185, 129, 0.05)' : 'rgba(239, 68, 68, 0.05)',
            color: isQuarantined ? 'var(--success)' : 'var(--danger)',
            fontSize: '13px',
            fontWeight: 600,
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = isQuarantined ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)'; }}
          onMouseLeave={(e) => { e.currentTarget.style.background = isQuarantined ? 'rgba(16, 185, 129, 0.05)' : 'rgba(239, 68, 68, 0.05)'; }}
        >
          {isQuarantined ? (
            <>
              <Shield size={14} /> Trust Device
            </>
          ) : (
            <>
              <ShieldAlert size={14} /> Quarantine
            </>
          )}
        </button>

        <button
          onClick={handleReset}
          disabled={loading || (trust_score === 100 && !isQuarantined)}
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '6px',
            padding: '10px',
            borderRadius: '8px',
            border: '1px solid rgba(255,255,255,0.08)',
            background: 'transparent',
            color: (trust_score === 100 && !isQuarantined) ? 'var(--text-dark)' : 'var(--text-main)',
            fontSize: '13px',
            fontWeight: 600,
            cursor: (trust_score === 100 && !isQuarantined) ? 'not-allowed' : 'pointer',
            transition: 'all 0.2s'
          }}
          onMouseEnter={(e) => { if (trust_score < 100 || isQuarantined) e.currentTarget.style.background = 'rgba(255,255,255,0.05)'; }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
        >
          <RotateCcw size={14} /> Reset
        </button>
      </div>
    </div>
  );
}
