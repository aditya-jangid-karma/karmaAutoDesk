/** Small inline icon set, so nothing is loaded from the internet. */
const PATHS = {
  plus: 'M12 5v14M5 12h14',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM21 21l-4.3-4.3',
  edit: 'M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  play: 'M7 4l13 8-13 8V4z',
  pause: 'M8 5v14M16 5v14',
  retry: 'M4 12a8 8 0 108-8H7M7 4L4 7l3 3',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 100 6 3 3 0 000-6z',
  eyeoff: 'M3 3l18 18M10.6 6.1A9.6 9.6 0 0112 6c6 0 10 6 10 6a17 17 0 01-3.2 3.8M6.5 7.6C3.7 9.4 2 12 2 12s4 7 10 7c1.6 0 3-.4 4.3-1M9.9 9.9a3 3 0 004.2 4.2',
  lock: 'M6 11h12v9H6zM8 11V8a4 4 0 018 0v3',
  key: 'M14 10a4 4 0 11-1.2-2.9L21 15v3h-3v-2h-2v-2h-2l-1.8-1.8',
  bank: 'M3 10l9-6 9 6M5 10v8M9 10v8M15 10v8M19 10v8M3 20h18',
  mail: 'M3 6h18v12H3zM3 7l9 7 9-7',
  table: 'M3 4h18v16H3zM3 10h18M3 15h18M9 4v16',
  chat: 'M4 5h16v11H9l-5 4V5z',
  facebook: 'M14 8h3V4h-3a4 4 0 00-4 4v3H7v4h3v6h4v-6h3l1-4h-4V8z',
  camera: 'M4 7h4l2-3h4l2 3h4v13H4zM12 10a4 4 0 100 8 4 4 0 000-8z',
  sparkle: 'M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2 2-6z',
  back: 'M15 5l-7 7 7 7',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3zM9 12l2 2 4-4',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  x: 'M6 6l12 12M18 6L6 18',
};

export default function Icon({ name, size = 18 }) {
  if (name === 'bolt')
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
        <path d="M13 2L4 14h6l-1 8 9-12h-6l1-8z" />
      </svg>
    );
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

export const CONNECTOR_ICON = {
  quickbooks: 'bank',
  gmail: 'mail',
  sheets: 'table',
  slack: 'chat',
  facebook: 'facebook',
  instagram: 'camera',
};
