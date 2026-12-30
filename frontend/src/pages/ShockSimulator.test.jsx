import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import ShockSimulator from './ShockSimulator';

jest.mock('../components/charts/BarChart', () => () => <div data-testid="bar-chart" />);

jest.mock('../utils/api', () => {
  const actual = jest.requireActual('../utils/api');
  return {
    ...actual,
    api: {
      ...actual.api,
      simulate: jest.fn(),
    },
  };
});

const { api } = require('../utils/api');

test('shows the shock event count and Not enough history below five events', async () => {
  api.simulate.mockResolvedValue({
    source_asset: 'BrentOil',
    shock_pct: 10,
    impacts: [],
    message: 'Not enough history: only 2 historical positive shock events were found for BrentOil. At least 5 are needed.',
    shock_count: 2,
    min_shock_events: 5,
    data_as_of: '2026-12-29',
    from_snapshot: false,
    from_fallback: false,
  });

  render(<ShockSimulator mode="historical" setMode={() => {}} />);
  fireEvent.change(screen.getByPlaceholderText(/e.g./), { target: { value: '10' } });
  fireEvent.click(screen.getByRole('button', { name: /run scenario/i }));

  await waitFor(() => expect(screen.getByText(/Shock events behind this result/i)).toBeTruthy());
  expect(screen.getByText(/Shock events behind this result/i).textContent).toContain('2');
  expect(screen.getAllByText(/Not enough history/i).length).toBeGreaterThan(0);
  expect(screen.queryByTestId('bar-chart')).toBeNull();
});

test('shows shock events on each numeric result', async () => {
  api.simulate.mockResolvedValue({
    source_asset: 'BrentOil',
    shock_pct: 10,
    impacts: [
      { target: 'Gold', impact_pct: 1.25, direction: 'Positive', shock_events: 7 },
    ],
    message: null,
    shock_count: 7,
    min_shock_events: 5,
    data_as_of: '2026-12-29',
    from_snapshot: false,
    from_fallback: false,
  });

  render(<ShockSimulator mode="historical" setMode={() => {}} />);
  fireEvent.change(screen.getByPlaceholderText(/e.g./), { target: { value: '10' } });
  fireEvent.click(screen.getByRole('button', { name: /run scenario/i }));

  await waitFor(() => expect(screen.getByText('EVENTS: 7')).toBeTruthy());
  expect(screen.getByText(/Shock events behind this result/i).textContent).toContain('7');
});
