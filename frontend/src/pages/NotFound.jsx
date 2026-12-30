import React from 'react';
import { Link } from 'react-router-dom';
import TerminalWindow from '../components/TerminalWindow';

export default function NotFound() {
  return (
    <div className="page-container">
      <TerminalWindow title="~/page-not-found">
        <div className="not-found">
          <span className="badge badge-red">404</span>
          <h1>Page not found</h1>
          <p>The page you requested does not exist in MarketPulse.</p>
          <Link className="btn btn-primary" to="/">Back to Overview</Link>
        </div>
      </TerminalWindow>
    </div>
  );
}
