import React, { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';

function getUsMarketStatus() {
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/New_York',
      weekday: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(new Date());
    const get = (type) => parts.find(p => p.type === type)?.value;
    const weekday = get('weekday');
    const hour = Number(get('hour'));
    const minute = Number(get('minute'));
    const minutes = hour * 60 + minute;
    const isWeekday = weekday && !['Sat', 'Sun'].includes(weekday);
    const isOpen = isWeekday && minutes >= 570 && minutes < 960;
    return isOpen ? 'US markets open' : 'US markets closed';
  } catch (e) {
    return 'US markets closed';
  }
}

export default function Navbar() {
  const [isOpen, setIsOpen] = useState(false);
  const [marketStatus, setMarketStatus] = useState(getUsMarketStatus);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', 'dark');
    const timer = setInterval(() => setMarketStatus(getUsMarketStatus()), 60000);
    return () => clearInterval(timer);
  }, []);

  return (
    <nav className="navbar">
      <NavLink to="/" className="navbar-logo" onClick={() => setIsOpen(false)}>
        <img src="/marketpulse-logo.svg" alt="" className="navbar-logo-icon" />
        <span><strong>Market</strong>Pulse</span>
      </NavLink>

      <button
        type="button"
        className="hamburger"
        aria-label="Toggle navigation menu"
        aria-expanded={isOpen}
        aria-controls="primary-navigation"
        onClick={() => setIsOpen(!isOpen)}
      >
        <span className={`bar ${isOpen ? 'open' : ''}`}></span>
        <span className={`bar ${isOpen ? 'open' : ''}`}></span>
        <span className={`bar ${isOpen ? 'open' : ''}`}></span>
      </button>

      <ul id="primary-navigation" className={`navbar-links ${isOpen ? 'mobile-menu-open' : ''}`}>
        <li><NavLink to="/" end className={({isActive}) => isActive ? 'active' : ''} onClick={() => setIsOpen(false)}>Overview</NavLink></li>
        <li><NavLink to="/analysis" className={({isActive}) => isActive ? 'active' : ''} onClick={() => setIsOpen(false)}>Cross-asset</NavLink></li>
        <li><NavLink to="/simulator" className={({isActive}) => isActive ? 'active' : ''} onClick={() => setIsOpen(false)}>Scenarios</NavLink></li>
        <li><NavLink to="/trade" className={({isActive}) => isActive ? 'active' : ''} onClick={() => setIsOpen(false)}>Trade lab</NavLink></li>
        <li><NavLink to="/how-it-works" className={({isActive}) => isActive ? 'active' : ''} onClick={() => setIsOpen(false)}>How it works</NavLink></li>
      </ul>

      <div className="navbar-meta desktop-only"><span className="market-status-dot" /> {marketStatus}</div>
    </nav>
  );
}
