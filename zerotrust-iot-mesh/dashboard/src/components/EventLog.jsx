import React, { useState } from 'react';
import { Terminal, Shield, AlertTriangle, Key, Activity, Settings, ChevronDown, ChevronUp } from 'lucide-react';

export default function EventLog({ events }) {
  const [expandedId, setExpandedId] = useState(null);

  const getEventIcon = (type) => {
    switch (type) {
      case 'quarantine':
        return <Shield size={16} style={{ color: 'var(--danger)' }} />;
      case 'unquarantine':
        return <Shield size={16} style={{ color: 'var(--success)' }} />;
      case 'auth_failure':
      case 'replay_attack':
        return <Key size={16} style={{ color: 'var(--danger)' }} />;
      case 'anomaly':
        return <AlertTriangle size={16} style={{ color: 'var(--warning)' }} />;
      case 'command':
        return <Settings size={16} style={{ color: '#8b5cf6' }} />;
      case 'telemetry':
      default:
        return <Activity size={16} style={{ color: 'var(--success)' }} />;
    }
  };

  const getEventBadgeColor = (type) => {
    switch (type) {
      case 'quarantine':
        return { bg: 'rgba(239, 68, 68, 0.1)', text: 'var(--danger)', border: 'rgba(239, 68, 68, 0.2)' };
      case 'unquarantine':
        return { bg: 'rgba(16, 185, 129, 0.1)', text: 'var(--success)', border: 'rgba(16, 185, 129, 0.2)' };
      case 'auth_failure':
      case 'replay_attack':
        return { bg: 'rgba(239, 68, 68, 0.1)', text: 'var(--danger)', border: 'rgba(239, 68, 68, 0.2)' };
      case 'anomaly':
        return { bg: 'rgba(245, 158, 11, 0.1)', text: 'var(--warning)', border: 'rgba(245, 158, 11, 0.2)' };
      case 'command':
        return { bg: 'rgba(139, 92, 246, 0.1)', text: '#a78bfa', border: 'rgba(139, 92, 246, 0.2)' };
      case 'telemetry':
      default:
        return { bg: 'rgba(16, 185, 129, 0.05)', text: 'var(--text-muted)', border: 'rgba(255,255,255,0.03)' };
    }
  };

  const formatTimestamp = (ts) => {
    return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  };

  return (
    <div 
      className="glass-panel" 
      style={{
        padding: '24px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
        height: '400px',
        border: '1px solid rgba(255, 255, 255, 0.05)'
      }}
    >
      {/* Title */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', borderBottom: '1px solid rgba(255,255,255,0.05)', paddingBottom: '12px' }}>
        <Terminal size={18} style={{ color: 'var(--primary)' }} />
        <h3 style={{ fontSize: '16px', fontWeight: 600 }}>Security Events Auditing Log</h3>
      </div>

      {/* Log list container */}
      <div 
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
          overflowY: 'auto',
          flexGrow: 1,
          paddingRight: '4px'
        }}
      >
        {events.length === 0 ? (
          <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', color: 'var(--text-dark)', fontSize: '14px' }}>
            No security events logged yet.
          </div>
        ) : (
          events.map((event) => {
            const isExpanded = expandedId === event.id;
            const badge = getEventBadgeColor(event.event_type);
            
            return (
              <div 
                key={event.id}
                style={{
                  background: 'rgba(255,255,255,0.01)',
                  border: '1px solid rgba(255,255,255,0.03)',
                  borderRadius: '10px',
                  padding: '10px 14px',
                  transition: 'all 0.2s',
                  cursor: event.details ? 'pointer' : 'default'
                }}
                onClick={() => {
                  if (event.details) {
                    setExpandedId(isExpanded ? null : event.id);
                  }
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.03)'; }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.01)'; }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
                  
                  {/* Left part: Time & Badge & Msg */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexGrow: 1, overflow: 'hidden' }}>
                    <span style={{ fontSize: '11px', color: 'var(--text-dark)', fontFamily: 'monospace' }}>
                      {formatTimestamp(event.timestamp)}
                    </span>
                    {getEventIcon(event.event_type)}
                    <span 
                      style={{
                        fontSize: '10px',
                        fontWeight: 700,
                        textTransform: 'uppercase',
                        padding: '2px 6px',
                        borderRadius: '4px',
                        backgroundColor: badge.bg,
                        color: badge.text,
                        border: `1px solid ${badge.border}`,
                        whiteSpace: 'nowrap'
                      }}
                    >
                      {event.event_type}
                    </span>
                    <span 
                      style={{
                        fontSize: '13px',
                        color: 'var(--text-main)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap'
                      }}
                    >
                      <strong>{event.device_id}</strong>: {event.message}
                    </span>
                  </div>

                  {/* Dropdown Chevron */}
                  {event.details && (
                    <div style={{ color: 'var(--text-dark)' }}>
                      {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                    </div>
                  )}
                </div>

                {/* Expanded Details Section */}
                {isExpanded && event.details && (
                  <div 
                    style={{
                      marginTop: '8px',
                      background: 'rgba(0,0,0,0.2)',
                      padding: '10px',
                      borderRadius: '6px',
                      fontSize: '12px',
                      fontFamily: 'monospace',
                      color: 'var(--text-muted)',
                      borderLeft: `2px solid ${badge.text}`,
                      overflowX: 'auto',
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-all'
                    }}
                    onClick={(e) => e.stopPropagation()} // Prevent collapse on click details
                  >
                    {event.details}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
