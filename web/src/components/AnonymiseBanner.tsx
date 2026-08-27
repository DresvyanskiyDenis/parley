export function AnonymiseBanner() {
  return (
    <div className="anonymise-banner" role="status">
      <svg
        className="anonymise-banner__icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
        <circle cx="12" cy="12" r="3" />
        <path d="M4.5 4.5l15 15" />
      </svg>
      <div className="anonymise-banner__content">
        <span>Anonymisation mode is ON. Raw transcript will not be saved.</span>
        <a href="#" className="anonymise-banner__link">Learn more</a>
      </div>
    </div>
  );
}
