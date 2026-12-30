import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import TradeDemo from './TradeDemo';

jest.mock('../utils/api', () => {
  const actual = jest.requireActual('../utils/api');
  return {
    ...actual,
    api: {
      ...actual.api,
      priceHistory: jest.fn(),
      verify: jest.fn(),
    },
  };
});

const { api } = require('../utils/api');

test('shows the historical result when /api/verify fails', async () => {
  api.priceHistory.mockResolvedValue({
    dates: ['2026-11-30'],
    start_price: 100,
    current_price: 110,
    data_as_of: '2026-12-29',
    from_snapshot: false,
    from_fallback: false,
  });
  api.verify.mockRejectedValue(new Error('Yahoo Finance unavailable'));

  render(<TradeDemo mode="historical" setMode={() => {}} />);
  fireEvent.click(screen.getByRole('button', { name: /run position check/i }));

  await waitFor(() => expect(screen.getByText('Net position result')).toBeTruthy());
  expect(screen.getByText('Current_Valuation')).toBeTruthy();
  expect(screen.queryByText(/Demo failed/i)).toBeNull();
  expect(screen.queryByText('Latest quote')).toBeNull();
});
