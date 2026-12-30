import React from 'react';
import { render, screen } from '@testing-library/react';
import DataNotice from './DataNotice';

test('shows the data date for fallback data', () => {
  render(<DataNotice data={{ data_as_of: '2020-01-02', from_fallback: true }} />);
  const notice = screen.getByRole('status');
  expect(notice.textContent).toContain('Data as of 2020-01-02');
  expect(notice.textContent).toContain('older cached data');
});

test('shows the data date when non-fallback data is old', () => {
  render(<DataNotice data={{ data_as_of: '2020-01-02', from_fallback: false }} />);
  const notice = screen.getByRole('status');
  expect(notice.textContent).toContain('Data as of 2020-01-02');
  expect(notice.textContent).toContain('may be delayed');
});

test('shows the snapshot notice', () => {
  render(<DataNotice data={{ data_as_of: '2026-09-15', from_snapshot: true }} />);
  expect(screen.getByRole('status').textContent).toContain('Offline snapshot data as of 2026-09-15');
});
