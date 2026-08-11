import React, { useState, useEffect, useRef } from 'react';
import { Shield, Radio, ShieldCheck, Activity, Terminal } from 'lucide-react';
import { fetchDevices, fetchEvents, WS_BASE_URL } from './api/client';
import DeviceCard from './components/DeviceCard';
import EventLog from './components/EventLog';
import TrustScoreChart from './components/TrustScoreChart';
import SimulateCompromiseButton from './components/SimulateCompromiseButton';
import TopologyGraph from './components/TopologyGraph';

export default function App() {
  const [devices, setDevices] = useState([]);
  const [events, setEvents] = useState([]);
  const [history, setHistory] = useState([]);
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef(null);

  const loadData = async () => {
    try {
      const devData = await fetchDevices();
      setDevices(devData);

      const evtData = await fetchEvents(30);
      setEvents(evtData);

      // Append current scores to history
      setHistory(prev => {
        const timeStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        const newPoint = { time: timeStr };
        devData.forEach(d => {
          newPoint[d.device_id] = d.trust_score;
        });

        const updated = [...prev, newPoint];
        if (updated.length > 15) {
          updated.shift();
        }
        return updated;
      });

    } catch (err) {
      console.error('Error loading API data:', err);
    }
  };

  useEffect(() => {
    // Initial fetch
    loadData();

    // Setup WebSockets
    const connectWS = () => {
      console.log('Connecting to WebSocket...');
      const ws = new WebSocket(WS_BASE_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        console.log('WebSocket connection established.');
        setIsConnected(true);
      };

      ws.onmessage = (event) => {
        const message = JSON.parse(event.data);
        console.log('WS Message received:', message);

        if (message.type === 'devices_update') {
          loadData();
        } else if (message.type === 'event') {
          // Prepend event
          setEvents(prev => [message.data, ...prev].slice(0, 50));
        }
      };

      ws.onclose = () => {
        console.log('WebSocket connection closed. Retrying in 3 seconds...');
        setIsConnected(false);
        setTimeout(connectWS, 3000);
      };

      ws.onerror = (err) => {
        console.error('WebSocket error:', err);
        ws.close();
      };
    };

    connectWS();

    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, []);

  const totalDevices = devices.length;
  const quarantinedDevices = devices.filter(d => d.status === 'quarantined').length;
  const averageTrust = totalDevices > 0 
    ? Math.round(devices.reduce((acc, d) => acc + d.trust_score, 0) / totalDevices)
    : 100;

  return (
    <div style={{ maxWidth: '1400px', margin: '0 auto', padding: '30px 20px', display: 'flex', flexDirection: 'column', gap: '24px' }}>
      
      {/* Top Navbar */}
      <header 
        className="glass-panel" 
        style={{
          padding: '16px 24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          border: '1px solid rgba(255, 255, 255, 0.05)'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div 
            style={{
              background: 'linear-gradient(135deg, #6366f1 0%, #4338ca 100%)',
              padding: '10px',
              borderRadius: '12px',
              boxShadow: '0 4px 12px var(--primary-glow)'
            }}
          >
            <Shield size={24} style={{ color: '#fff' }} />
          </div>
          <div>
            <h1 style={{ fontSize: '20px', fontWeight: 800, background: 'linear-gradient(90deg, #fff 0%, #a5b4fc 100%)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
              Zero-Trust IoT Mesh
            </h1>
            <span style={{ fontSize: '11px', color: 'var(--text-muted)', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              Phase 1: Dynamic Quarantine Console
            </span>
          </div>
        </div>

        {/* WS Connection Status */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'rgba(255,255,255,0.02)', padding: '8px 16px', borderRadius: '20px', border: '1px solid rgba(255,255,255,0.04)' }}>
          <Radio size={14} className="pulse-dot" style={{ backgroundColor: isConnected ? 'var(--success)' : 'var(--danger)', animationDuration: '1.5s' }} />
          <span style={{ fontSize: '12px', fontWeight: 600, color: isConnected ? 'var(--text-main)' : 'var(--danger)' }}>
            {isConnected ? "GATEWAY LINK ACTIVE" : "DISCONNECTED - RETRYING"}
          </span>
        </div>
      </header>

      {/* Network Health Stats Cards */}
      <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '20px' }}>
        <div className="glass-panel" style={{ padding: '20px', display: 'flex', alignItems: 'center', gap: '16px', border: '1px solid rgba(16, 185, 129, 0.15)' }}>
          <div style={{ background: 'rgba(16, 185, 129, 0.1)', padding: '12px', borderRadius: '10px', color: 'var(--success)' }}>
            <ShieldCheck size={24} />
          </div>
          <div>
            <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Network State</span>
            <h4 style={{ fontSize: '18px', fontWeight: 700, color: quarantinedDevices > 0 ? 'var(--warning)' : 'var(--success)' }}>
              {quarantinedDevices > 0 ? "DEGRADED (ATTACK DETECTED)" : "FULLY TRUSTED"}
            </h4>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '20px', display: 'flex', alignItems: 'center', gap: '16px', border: '1px solid rgba(99, 102, 241, 0.15)' }}>
          <div style={{ background: 'rgba(99, 102, 241, 0.1)', padding: '12px', borderRadius: '10px', color: 'var(--primary)' }}>
            <Activity size={24} />
          </div>
          <div>
            <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Average Trust Rating</span>
            <h4 style={{ fontSize: '20px', fontWeight: 800, color: averageTrust >= 80 ? 'var(--success)' : (averageTrust >= 50 ? 'var(--warning)' : 'var(--danger)') }}>
              {averageTrust}%
            </h4>
          </div>
        </div>

        <div className="glass-panel" style={{ padding: '20px', display: 'flex', alignItems: 'center', gap: '16px', border: '1px solid rgba(239, 68, 68, 0.15)' }}>
          <div style={{ background: 'rgba(239, 68, 68, 0.1)', padding: '12px', borderRadius: '10px', color: 'var(--danger)' }}>
            <Shield size={24} style={{ color: 'var(--danger)' }} />
          </div>
          <div>
            <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Quarantined Devices</span>
            <h4 style={{ fontSize: '20px', fontWeight: 800, color: quarantinedDevices > 0 ? 'var(--danger)' : 'var(--text-muted)' }}>
              {quarantinedDevices} / {totalDevices}
            </h4>
          </div>
        </div>
      </section>

      {/* Main Panel Grid */}
      <main style={{ display: 'grid', gridTemplateColumns: '2.5fr 1.5fr', gap: '24px' }}>
        
        {/* Left Side: Devices list */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
          <div>
            <h2 style={{ fontSize: '18px', fontWeight: 700, marginBottom: '12px' }}>Mesh Nodes</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '20px' }}>
              {devices.map(device => (
                <DeviceCard 
                  key={device.device_id} 
                  device={device} 
                  onRefresh={loadData} 
                />
              ))}
            </div>
          </div>
          
          {/* Trust Line Chart */}
          <TrustScoreChart history={history} />
        </div>

        {/* Right Side: Network Topology & Simulators */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
          {/* Topology visual */}
          <TopologyGraph devices={devices} />
          
          {/* Sandbox controls */}
          <SimulateCompromiseButton devices={devices} onRefresh={loadData} />
          
          {/* Events feed log */}
          <EventLog events={events} />
        </div>

      </main>
    </div>
  );
}
