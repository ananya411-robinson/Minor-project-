import React from 'react';
import { TrendingUp } from 'lucide-react';

export default function TrustScoreChart({ history }) {
  // Dimensions
  const width = 500;
  const height = 220;
  const paddingX = 40;
  const paddingY = 25;

  const devices = [
    { id: 'device-a-temp', color: '#10b981', label: 'Device A' },
    { id: 'device-b-motion', color: '#f59e0b', label: 'Device B' },
    { id: 'device-c-actuator', color: '#8b5cf6', label: 'Device C' }
  ];

  // If not enough data, show a message
  const hasData = history && history.length > 1;

  // Calculate coordinates helper
  const getCoordinates = (device_id) => {
    if (!hasData) return '';
    
    return history.map((point, index) => {
      const x = paddingX + (index * (width - 2 * paddingX)) / (history.length - 1);
      const score = point[device_id] !== undefined ? point[device_id] : 100;
      // y=0 is top, y=height is bottom, score=100 is at top (paddingY), score=0 is at bottom (height-paddingY)
      const y = paddingY + ((100 - score) * (height - 2 * paddingY)) / 100;
      return `${x},${y}`;
    }).join(' ');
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
      {/* Title */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid rgba(255,255,255,0.05)', paddingBottom: '12px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <TrendingUp size={18} style={{ color: 'var(--primary)' }} />
          <h3 style={{ fontSize: '16px', fontWeight: 600 }}>Trust Scores History</h3>
        </div>
        
        {/* Legends */}
        <div style={{ display: 'flex', gap: '12px', fontSize: '12px' }}>
          {devices.map(dev => (
            <div key={dev.id} style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
              <span style={{ display: 'inline-block', width: '8px', height: '8px', borderRadius: '50%', backgroundColor: dev.color }} />
              <span style={{ color: 'var(--text-muted)' }}>{dev.label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* SVG Canvas Area */}
      <div style={{ flexGrow: 1, position: 'relative', width: '100%' }}>
        {!hasData ? (
          <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center', color: 'var(--text-dark)', fontSize: '13px' }}>
            Awaiting telemetry data to plot history...
          </div>
        ) : (
          <svg style={{ width: '100%', height: '100%', overflow: 'visible' }} viewBox={`0 0 ${width} ${height}`}>
            
            {/* Grid Y-lines (at 0, 50, 100) */}
            {[0, 50, 100].map(gridScore => {
              const y = paddingY + ((100 - gridScore) * (height - 2 * paddingY)) / 100;
              return (
                <g key={gridScore}>
                  <line
                    x1={paddingX}
                    y1={y}
                    x2={width - paddingX}
                    y2={y}
                    stroke="rgba(255, 255, 255, 0.05)"
                    strokeWidth="1"
                    strokeDasharray={gridScore === 50 ? "4 4" : "0"}
                  />
                  <text
                    x={paddingX - 10}
                    y={y + 4}
                    fill="var(--text-dark)"
                    fontSize="10"
                    textAnchor="end"
                    fontFamily="monospace"
                  >
                    {gridScore}
                  </text>
                </g>
              );
            })}

            {/* Threshold Line at 50 */}
            <line
              x1={paddingX}
              y1={paddingY + (50 * (height - 2 * paddingY)) / 100}
              x2={width - paddingX}
              y2={paddingY + (50 * (height - 2 * paddingY)) / 100}
              stroke="rgba(239, 68, 68, 0.2)"
              strokeWidth="1.5"
              strokeDasharray="4 4"
            />
            <text
              x={width - paddingX + 5}
              y={paddingY + (50 * (height - 2 * paddingY)) / 100 + 3}
              fill="rgba(239, 68, 68, 0.5)"
              fontSize="9"
              fontWeight="600"
            >
              LIMIT
            </text>

            {/* Render lines for each device */}
            {devices.map(dev => {
              const coords = getCoordinates(dev.id);
              return (
                <g key={dev.id}>
                  {/* Subtle shadow glow */}
                  <polyline
                    fill="none"
                    stroke={dev.color}
                    strokeWidth="4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    opacity="0.1"
                    points={coords}
                  />
                  {/* Main Line */}
                  <polyline
                    fill="none"
                    stroke={dev.color}
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    points={coords}
                    style={{ transition: 'all 0.3s ease' }}
                  />
                  {/* Point circles */}
                  {history.map((point, index) => {
                    const x = paddingX + (index * (width - 2 * paddingX)) / (history.length - 1);
                    const score = point[dev.id] !== undefined ? point[dev.id] : 100;
                    const y = paddingY + ((100 - score) * (height - 2 * paddingY)) / 100;
                    return (
                      <circle
                        key={index}
                        cx={x}
                        cy={y}
                        r="3"
                        fill={dev.color}
                        stroke="#070913"
                        strokeWidth="1"
                      />
                    );
                  })}
                </g>
              );
            })}

            {/* X-axis labels (times) */}
            {history.map((point, index) => {
              // Show labels for first, middle, and last
              const shouldShow = index === 0 || index === Math.floor(history.length / 2) || index === history.length - 1;
              if (!shouldShow) return null;

              const x = paddingX + (index * (width - 2 * paddingX)) / (history.length - 1);
              return (
                <text
                  key={index}
                  x={x}
                  y={height - 5}
                  fill="var(--text-dark)"
                  fontSize="9"
                  textAnchor="middle"
                  fontFamily="monospace"
                >
                  {point.time}
                </text>
              );
            })}
          </svg>
        )}
      </div>
    </div>
  );
}
