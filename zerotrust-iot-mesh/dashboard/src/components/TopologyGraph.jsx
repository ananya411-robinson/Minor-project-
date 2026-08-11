import React from 'react';
import { Network, Server } from 'lucide-react';

export default function TopologyGraph({ devices }) {
  const width = 500;
  const height = 220;

  // Center node (Broker/Gateway)
  const center = { x: 250, y: 110, label: 'Gateway Broker' };

  // Device nodes positioning
  const nodePositions = {
    'device-a-temp': { x: 90, y: 50, label: 'Device A' },
    'device-b-motion': { x: 90, y: 170, label: 'Device B' },
    'device-c-actuator': { x: 410, y: 110, label: 'Device C' }
  };

  const getDeviceStatus = (id) => {
    const dev = devices.find(d => d.device_id === id);
    return dev ? dev.status : 'offline';
  };

  const getDeviceColor = (id) => {
    const status = getDeviceStatus(id);
    if (status === 'quarantined') return 'var(--danger)';
    if (status === 'trusted') {
      const dev = devices.find(d => d.device_id === id);
      return dev && dev.trust_score < 100 ? 'var(--warning)' : 'var(--success)';
    }
    return 'var(--text-dark)';
  };

  return (
    <div 
      className="glass-panel" 
      style={{
        padding: '24px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
        height: '320px',
        border: '1px solid rgba(255, 255, 255, 0.05)',
        position: 'relative'
      }}
    >
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', borderBottom: '1px solid rgba(255,255,255,0.05)', paddingBottom: '12px' }}>
        <Network size={18} style={{ color: 'var(--primary)' }} />
        <h3 style={{ fontSize: '16px', fontWeight: 600 }}>IoT Mesh Star Topology</h3>
      </div>

      {/* SVG Container */}
      <div style={{ flexGrow: 1, position: 'relative', width: '100%', height: '100%' }}>
        <svg style={{ width: '100%', height: '100%', overflow: 'visible' }} viewBox={`0 0 ${width} ${height}`}>
          
          {/* Connection Lines (Links) */}
          {Object.entries(nodePositions).map(([id, pos]) => {
            const color = getDeviceColor(id);
            const status = getDeviceStatus(id);
            const isQuarantined = status === 'quarantined';
            
            return (
              <g key={id}>
                {/* Connection Line */}
                <line
                  x1={pos.x}
                  y1={pos.y}
                  x2={center.x}
                  y2={center.y}
                  stroke={color}
                  strokeWidth={isQuarantined ? "1" : "2"}
                  strokeDasharray={isQuarantined ? "4 4" : "0"}
                  opacity={isQuarantined ? 0.2 : 0.6}
                  style={{ transition: 'all 0.5s' }}
                />
                
                {/* Animated Data Packets traveling along link (if trusted) */}
                {!isQuarantined && status === 'trusted' && (
                  <circle r="4" fill={color} opacity="0.8">
                    <animateMotion
                      dur="2.5s"
                      repeatCount="indefinite"
                      path={`M ${pos.x} ${pos.y} L ${center.x} ${center.y}`}
                    />
                  </circle>
                )}
              </g>
            );
          })}

          {/* Central Gateway Node */}
          <g transform={`translate(${center.x}, ${center.y})`}>
            {/* Pulsing glow ring */}
            <circle
              r="24"
              fill="rgba(99, 102, 241, 0.1)"
              stroke="var(--primary)"
              strokeWidth="1.5"
              style={{
                animation: 'pulse 3s infinite ease-in-out',
                transformOrigin: 'center'
              }}
            />
            {/* Center core */}
            <circle
              r="18"
              fill="#0d1122"
              stroke="var(--primary)"
              strokeWidth="2.5"
            />
            {/* Icon representation (Server) */}
            <g transform="translate(-8, -8)" style={{ color: 'var(--primary)' }}>
              <path 
                d="M4 4h16c1.1 0 2 .9 2 2v4c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2zM4 14h16c1.1 0 2 .9 2 2v4c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2v-4c0-1.1.9-2 2-2z" 
                fill="none" 
                stroke="var(--primary)" 
                strokeWidth="2"
              />
            </g>
            <text
              y="38"
              fill="var(--text-main)"
              fontSize="11"
              fontWeight="700"
              textAnchor="middle"
            >
              {center.label}
            </text>
          </g>

          {/* Device Nodes */}
          {Object.entries(nodePositions).map(([id, pos]) => {
            const color = getDeviceColor(id);
            const status = getDeviceStatus(id);
            const isQuarantined = status === 'quarantined';
            
            return (
              <g key={id} transform={`translate(${pos.x}, ${pos.y})`}>
                {/* Node Ring */}
                <circle
                  r="14"
                  fill="#0d1122"
                  stroke={color}
                  strokeWidth="2.5"
                  style={{ transition: 'all 0.5s' }}
                />
                
                {/* Small indicator dot */}
                <circle
                  r="4"
                  fill={color}
                  style={{ transition: 'all 0.5s' }}
                />

                {/* Text Label */}
                <text
                  y="-20"
                  fill="var(--text-main)"
                  fontSize="11"
                  fontWeight="600"
                  textAnchor="middle"
                >
                  {pos.label}
                </text>

                {/* Status Subtext */}
                <text
                  y="26"
                  fill={color}
                  fontSize="9"
                  fontWeight="700"
                  textAnchor="middle"
                  style={{ textTransform: 'uppercase', letterSpacing: '0.02em', transition: 'all 0.5s' }}
                >
                  {isQuarantined ? 'quarantined' : 'online'}
                </text>
              </g>
            );
          })}
          
        </svg>
      </div>
    </div>
  );
}
