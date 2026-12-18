/**
 * Data Cleaner app mark — a gradient tile with a sparkle glyph.
 *
 * Drawn inline (instead of using an <img>) so it stays crisp at any size,
 * costs no extra request, and can be restyled with Tailwind classes.
 */
export function AppIcon({ size = 32, className, title = 'Data Cleaner', ...props }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role="img"
      aria-label={title}
      className={className}
      {...props}
    >
      <defs>
        <linearGradient id="dc-tile" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#6366f1" />
          <stop offset="55%" stopColor="#3b82f6" />
          <stop offset="100%" stopColor="#22d3ee" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="15" fill="url(#dc-tile)" />
      {/* hero sparkle */}
      <path
        d="M32 6 C34 22 42 30 58 32 C42 34 34 42 32 58 C30 42 22 34 6 32 C22 30 30 22 32 6 Z"
        fill="#fff"
      />
      {/* small sparkle, upper-left */}
      <path
        d="M17 6 C18 13.5 21.5 16 28 17 C21.5 18 18 21.5 17 28 C16 21.5 12.5 18 6 17 C12.5 16 16 13.5 17 6 Z"
        fill="#fff"
        fillOpacity="0.9"
      />
      {/* tiny sparkle, lower-right */}
      <path
        d="M48 41 C48.7 45.3 50.7 47.3 55 48 C50.7 48.7 48.7 50.7 48 55 C47.3 50.7 45.3 48.7 41 48 C45.3 47.3 47.3 45.3 48 41 Z"
        fill="#fff"
        fillOpacity="0.75"
      />
    </svg>
  );
}

export default AppIcon;
