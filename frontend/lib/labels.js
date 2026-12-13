export const SOURCE_LABELS = {
  financials: "Financials",
  price_history: "Price History",
  technical_indicators: "Technical Indicators",
  documents: "Uploaded Documents",
  news: "News",
};

export const PREFERENCE_LABELS = {
  brief: "Brief",
  standard: "Standard",
  detailed: "Detailed",
  extended: "Extended",
};

export function labelForSource(key) {
  return SOURCE_LABELS[key] || key;
}

export function labelForPreference(val) {
  return PREFERENCE_LABELS[val] || val;
}
