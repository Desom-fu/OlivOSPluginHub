export default function StarMapTrigger({ label, onClick }) {
  return (
    <button type="button" className="star-map-trigger" onClick={onClick}>
      <svg
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
      >
        <circle cx="12" cy="12" r="2.2" />
        <circle cx="5" cy="6" r="1.5" />
        <circle cx="19" cy="6" r="1.5" />
        <circle cx="5" cy="18" r="1.5" />
        <circle cx="19" cy="18" r="1.5" />
        <line x1="10.4" y1="10.6" x2="6.2" y2="7.1" />
        <line x1="13.6" y1="10.6" x2="17.8" y2="7.1" />
        <line x1="10.4" y1="13.4" x2="6.2" y2="16.9" />
        <line x1="13.6" y1="13.4" x2="17.8" y2="16.9" />
      </svg>
      <span>{label}</span>
    </button>
  );
}
