import React, { useEffect, useRef } from 'react';

const OPTIONS = [
  { key: 'dashboard', title: 'View market data', description: 'Explore asset performance, current prices and charts.', path: '/' },
  { key: 'analysis', title: 'Analyze trends', description: 'Review correlation, shock propagation and model details.', path: '/analysis' },
  { key: 'simulator', title: 'Simulate an investment', description: 'Build a trade scenario and compare expected impact across markets.', path: '/simulator' },
  { key: 'trade', title: 'Demo trading', description: 'Run a live stock trade test and see profit or loss using current market prices.', path: '/trade' },
  { key: 'education', title: 'Learn the method', description: 'Read how prices, shocks, propagation, and limitations are calculated.', path: '/how-it-works' },
];

export default function WelcomeModal({ open, onChoose, onClose }) {
  const cardRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const previousFocus = document.activeElement;
    const card = cardRef.current;

    const getFocusable = () => {
      if (!card) return [];
      return Array.from(
        card.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')
      ).filter(el => !el.disabled && el.getAttribute('aria-hidden') !== 'true');
    };

    const focusFirst = () => {
      const items = getFocusable();
      if (items.length) items[0].focus();
    };
    const timer = setTimeout(focusFirst, 0);

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== 'Tab') return;
      const items = getFocusable();
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (!card.contains(active)) {
        event.preventDefault();
        first.focus();
      } else if (event.shiftKey && active === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('keydown', handleKeyDown);
      if (previousFocus && typeof previousFocus.focus === 'function') {
        previousFocus.focus();
      }
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="welcome-overlay">
      <div className="welcome-card" role="dialog" aria-modal="true" aria-labelledby="welcome-title" ref={cardRef}>
        <button
          type="button"
          className="welcome-close"
          aria-label="Close welcome dialog"
          onClick={onClose}
        >
          ×
        </button>
        <div className="welcome-header">
          <h2 id="welcome-title">Welcome to MarketPulse</h2>
          <p>Tell us your goal so we can guide you to the right experience.</p>
        </div>

        <div className="welcome-options">
          {OPTIONS.map(option => (
            <button
              key={option.key}
              className="welcome-option"
              onClick={() => onChoose(option)}
            >
              <div>
                <div className="welcome-option-title">{option.title}</div>
                <div className="welcome-option-desc">{option.description}</div>
              </div>
              <span className="welcome-option-action">Continue</span>
            </button>
          ))}
        </div>

        <div className="welcome-footer">
          <p>
            Data is sourced from Yahoo Finance and historical calculations are for informational use only.
            Always verify with your own research before making investment decisions.
          </p>
        </div>
      </div>
    </div>
  );
}
