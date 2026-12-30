import React from 'react';

const OLD_DATA_DAYS = 7;

function ageInDays(dateString) {
  if (!dateString || dateString.length < 10) return 0;
  const date = new Date(`${dateString.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(date.getTime())) return 0;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.floor((today - date) / (24 * 60 * 60 * 1000));
}

export default function DataNotice({ data }) {
  if (!data) return null;
  const asOf = data.data_as_of || 'unknown date';
  if (data.from_snapshot) {
    return (
      <div className="data-notice" role="status">
        Offline snapshot data as of {asOf}. Yahoo Finance was unavailable.
      </div>
    );
  }
  const fallback = Boolean(data.from_fallback);
  const old = ageInDays(data.data_as_of) > OLD_DATA_DAYS;
  if (!fallback && !old) return null;
  const text = fallback
    ? `Data as of ${asOf}. Some prices may come from older cached data because Yahoo Finance was unavailable.`
    : `Data as of ${asOf}. This data may be delayed.`;
  return (
    <div className="data-notice" role="status">
      {text}
    </div>
  );
}
