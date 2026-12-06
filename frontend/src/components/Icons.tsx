interface IconProps {
  size?: number;
}

function Svg({ size = 15, children }: IconProps & { children: React.ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="square"
      strokeLinejoin="miter"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export function IconOverview() {
  return (
    <Svg>
      <rect x="2" y="2" width="5" height="5" />
      <rect x="9" y="2" width="5" height="5" />
      <rect x="2" y="9" width="5" height="5" />
      <rect x="9" y="9" width="5" height="5" />
    </Svg>
  );
}

export function IconDocument() {
  return (
    <Svg>
      <path d="M3 2h7l3 3v9H3V2z" />
      <path d="M5 7h6M5 10h6" />
    </Svg>
  );
}

export function IconBuilding() {
  return (
    <Svg>
      <rect x="3" y="2" width="10" height="12" />
      <path d="M6 5h1M9 5h1M6 8h1M9 8h1M7 14v-3h2v3" />
    </Svg>
  );
}

export function IconLedger() {
  return (
    <Svg>
      <path d="M2 4h12M2 8h12M2 12h8" />
    </Svg>
  );
}

export function IconShield() {
  return (
    <Svg>
      <path d="M8 2l5 2v4c0 3.2-2.1 5.1-5 6-2.9-.9-5-2.8-5-6V4l5-2z" />
    </Svg>
  );
}

export function IconWorkflow() {
  return (
    <Svg>
      <rect x="2" y="2" width="4" height="4" />
      <rect x="10" y="2" width="4" height="4" />
      <rect x="6" y="10" width="4" height="4" />
      <path d="M6 4h4M8 6v4" />
    </Svg>
  );
}

export function IconScale() {
  return (
    <Svg>
      <path d="M8 2v12M4 14h8M3 5h10" />
    </Svg>
  );
}

export function IconCheck() {
  return (
    <Svg>
      <rect x="2" y="2" width="12" height="12" />
      <path d="M5 8l2 2 4-4" />
    </Svg>
  );
}

export function IconPlay() {
  return (
    <Svg>
      <path d="M4 3l9 5-9 5V3z" />
    </Svg>
  );
}

export function IconAudit() {
  return (
    <Svg>
      <path d="M3 3h10v10H3V3z" />
      <path d="M5 6h6M5 9h4" />
    </Svg>
  );
}
