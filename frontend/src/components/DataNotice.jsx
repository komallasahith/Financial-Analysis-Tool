import React from 'react';

export default function DataNotice({ data }) {
  if (!data?.from_snapshot) return null;
  const asOf = data.data_as_of || 'unknown date';
  return (
    <div className="data-notice" role="status">
      Offline snapshot data as of {asOf}. Yahoo Finance was unavailable.
    </div>
  );
}
