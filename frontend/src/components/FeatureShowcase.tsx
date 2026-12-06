import { useInViewReveal } from "../hooks/useReveal";

function ContractIllustration() {
  return (
    <div className="feat-art feat-art-contract" aria-hidden="true">
      <div className="feat-contract-sheet">
        <div className="feat-sheet-header">
          <span className="feat-sheet-badge">Agreement</span>
          <span className="feat-sheet-check">✓ Extracted</span>
        </div>
        <svg viewBox="0 0 340 210" className="feat-svg" fill="none">
          <rect x="16" y="16" width="170" height="10" rx="2" fill="#D8DDD8" />
          <rect x="16" y="38" width="220" height="8" rx="2" fill="#E7EFE5" />
          {/* Animated highlighted clause 1 */}
          <rect
            x="12"
            y="58"
            width="248"
            height="32"
            rx="3"
            fill="#E7EFE5"
            stroke="#39785C"
            strokeWidth="1.5"
          />
          <rect x="22" y="69" width="168" height="9" rx="2" fill="#123D30" />
          <circle cx="240" cy="74" r="9" fill="#123D30" />
          <path d="M236 74l3 3 5-5" stroke="#FFFFFF" strokeWidth="1.7" />
          {/* Neutral lines */}
          <rect x="16" y="104" width="210" height="8" rx="2" fill="#E6EAE6" />
          <rect x="16" y="120" width="180" height="8" rx="2" fill="#E6EAE6" />
          {/* Animated highlighted clause 2 */}
          <rect
            x="12"
            y="142"
            width="248"
            height="32"
            rx="3"
            fill="#FBF4E4"
            stroke="#C88A2E"
            strokeWidth="1.5"
          />
          <rect x="22" y="153" width="150" height="9" rx="2" fill="#8A5A14" />
          <circle cx="240" cy="158" r="9" fill="#C88A2E" />
          <path d="M236 158l3 3 5-5" stroke="#FFFFFF" strokeWidth="1.7" />
          {/* Connecting evidence bracket */}
          <path
            d="M268 74 H292 V158 H268"
            stroke="#39785C"
            strokeWidth="1.6"
            strokeDasharray="4 3"
            className="feat-dash-anim"
          />
          <rect x="284" y="102" width="44" height="28" rx="3" fill="#123D30" />
          <path d="M297 116l5 5 11-11" stroke="#E7EFE5" strokeWidth="2" />
        </svg>
      </div>
    </div>
  );
}

function SpendIllustration() {
  return (
    <div className="feat-art feat-art-spend" aria-hidden="true">
      <div className="feat-spend-board">
        <div className="feat-spend-ledger">
          <div className="feat-ledger-row">
            <span className="feat-dot coral" />
            <span className="feat-bar w-60" />
            <span className="feat-pill-tag">Matched</span>
          </div>
          <div className="feat-ledger-row is-flagged">
            <span className="feat-dot amber" />
            <span className="feat-bar w-75" />
            <span className="feat-pill-tag is-warn">Duplicate</span>
          </div>
          <div className="feat-ledger-row">
            <span className="feat-dot forest" />
            <span className="feat-bar w-50" />
            <span className="feat-pill-tag">Verified</span>
          </div>
        </div>
        <svg viewBox="0 0 320 120" className="feat-svg" fill="none">
          {/* Reconciliation flow paths */}
          <path
            d="M24 28 C 96 28, 120 76, 196 76 H296"
            stroke="#39785C"
            strokeWidth="2"
            strokeDasharray="5 4"
            className="feat-dash-anim"
          />
          <path
            d="M24 88 C 102 88, 130 44, 210 44 H296"
            stroke="#D96B43"
            strokeWidth="2"
            strokeDasharray="5 4"
            className="feat-dash-anim is-slow"
          />
          {/* Seat utilization ring */}
          <circle cx="248" cy="60" r="34" fill="#FFFFFF" stroke="#D8DDD8" strokeWidth="2" />
          <circle
            cx="248"
            cy="60"
            r="26"
            stroke="#123D30"
            strokeWidth="6"
            strokeDasharray="120 165"
            strokeLinecap="butt"
          />
          <circle cx="248" cy="60" r="10" fill="#E7EFE5" />
        </svg>
      </div>
    </div>
  );
}

function GovernanceIllustration() {
  return (
    <div className="feat-art feat-art-govern" aria-hidden="true">
      <svg viewBox="0 0 360 220" className="feat-svg" fill="none">
        {/* Proposed action card */}
        <rect
          x="14"
          y="76"
          width="92"
          height="68"
          rx="3"
          fill="#FFFFFF"
          stroke="#3E6E9E"
          strokeWidth="1.8"
        />
        <rect x="26" y="92" width="54" height="8" rx="2" fill="#3E6E9E" />
        <rect x="26" y="108" width="68" height="7" rx="2" fill="#D8DDD8" />
        <rect x="26" y="122" width="46" height="7" rx="2" fill="#E7EFE5" />

        {/* Flowing connector into gate */}
        <path
          d="M106 110 H148"
          stroke="#123D30"
          strokeWidth="2"
          strokeDasharray="4 4"
          className="feat-dash-anim"
        />
        <circle cx="127" cy="110" r="4" fill="#D96B43" />

        {/* Deterministic policy diamond/gate */}
        <rect x="148" y="62" width="84" height="96" rx="3" fill="#123D30" />
        <path
          d="M190 82 L172 91 V108 C172 121 180 130 190 134 C200 130 208 121 208 108 V91 L190 82Z"
          stroke="#E7EFE5"
          strokeWidth="1.8"
        />
        <path d="M183 108l5 5 10-10" stroke="#A8C5A5" strokeWidth="2" />

        {/* Branching paths: Approved vs Held */}
        <path d="M232 94 H268" stroke="#39785C" strokeWidth="2" />
        <path d="M232 132 H268" stroke="#D96B43" strokeWidth="1.8" strokeDasharray="4 3" />

        {/* Human Approval Node */}
        <rect
          x="268"
          y="58"
          width="78"
          height="58"
          rx="3"
          fill="#E7EFE5"
          stroke="#39785C"
          strokeWidth="1.6"
        />
        <circle cx="292" cy="80" r="8" stroke="#123D30" strokeWidth="1.6" />
        <path d="M280 99 C280 92 304 92 304 99" stroke="#123D30" strokeWidth="1.6" />
        <circle cx="326" cy="87" r="9" fill="#123D30" />
        <path d="M322 87l3 3 5-5" stroke="#FFFFFF" strokeWidth="1.6" />

        {/* Held path */}
        <rect
          x="268"
          y="124"
          width="78"
          height="36"
          rx="3"
          fill="#F9ECEC"
          stroke="#D96B43"
          strokeWidth="1.5"
        />
        <rect x="282" y="138" width="50" height="8" rx="2" fill="#D96B43" />
      </svg>
    </div>
  );
}

function ExecutionIllustration() {
  return (
    <div className="feat-art feat-art-exec" aria-hidden="true">
      <svg viewBox="0 0 360 210" className="feat-svg" fill="none">
        {/* Action Envelope */}
        <rect
          x="16"
          y="72"
          width="84"
          height="66"
          rx="3"
          fill="#FFFFFF"
          stroke="#123D30"
          strokeWidth="1.8"
        />
        <path d="M16 76 L58 106 L100 76" stroke="#39785C" strokeWidth="1.6" />
        <rect x="30" y="114" width="56" height="8" rx="2" fill="#E7EFE5" />

        {/* Gateway Shield */}
        <path
          d="M100 105 H146"
          stroke="#39785C"
          strokeWidth="2"
          strokeDasharray="4 4"
          className="feat-dash-anim"
        />
        <rect
          x="146"
          y="58"
          width="68"
          height="94"
          rx="3"
          fill="#E7EFE5"
          stroke="#123D30"
          strokeWidth="1.8"
        />
        <path
          d="M180 78 L158 87 V104 C158 117 167 127 180 132 C193 127 202 117 202 104 V87 L180 78Z"
          fill="#123D30"
        />
        <path d="M172 105l5 5 11-11" stroke="#FFFFFF" strokeWidth="2" />

        {/* Verified Record */}
        <path d="M214 105 H254" stroke="#123D30" strokeWidth="2" />
        <rect
          x="254"
          y="48"
          width="90"
          height="114"
          rx="3"
          fill="#FFFFFF"
          stroke="#39785C"
          strokeWidth="1.8"
        />
        <rect x="268" y="66" width="62" height="10" rx="2" fill="#123D30" />
        <rect x="268" y="88" width="48" height="7" rx="2" fill="#D8DDD8" />
        <rect x="268" y="103" width="54" height="7" rx="2" fill="#D8DDD8" />
        <rect x="268" y="124" width="62" height="22" rx="2" fill="#E7EFE5" />
        <path d="M278 135l4 4 8-8" stroke="#123D30" strokeWidth="1.8" />
      </svg>
    </div>
  );
}

interface DiscoveryItem {
  id: string;
  eyebrow: string;
  headline: string;
  caption: string;
  accent: "mint" | "ivory" | "slate" | "forest";
  reverse?: boolean;
  illustration: React.ReactNode;
}

const DISCOVERY_ITEMS: DiscoveryItem[] = [
  {
    id: "contract",
    eyebrow: "Contract Intelligence",
    headline: "Every agreement, understood.",
    caption: "Bring contractual obligations into focus.",
    accent: "mint",
    illustration: <ContractIllustration />,
  },
  {
    id: "spend",
    eyebrow: "Spend Intelligence",
    headline: "See what your software really costs.",
    caption: "Connect spending with contractual reality.",
    accent: "ivory",
    reverse: true,
    illustration: <SpendIllustration />,
  },
  {
    id: "governance",
    eyebrow: "Intelligent Governance",
    headline: "Intelligence with boundaries.",
    caption: "Govern proposed actions with confidence.",
    accent: "slate",
    illustration: <GovernanceIllustration />,
  },
  {
    id: "execution",
    eyebrow: "Verified Execution",
    headline: "Every action, accountable.",
    caption: "Know what happened and verify the outcome.",
    accent: "forest",
    reverse: true,
    illustration: <ExecutionIllustration />,
  },
];

function DiscoveryRow({ item }: { item: DiscoveryItem }) {
  const { ref, isVisible } = useInViewReveal<HTMLDivElement>(0.15);

  return (
    <div
      ref={ref}
      className={`discovery-row accent-${item.accent}${item.reverse ? " is-reverse" : ""}${isVisible ? " is-visible" : ""}`}
    >
      <div className="discovery-copy">
        <div className="public-eyebrow">{item.eyebrow}</div>
        <h3 className="discovery-title">{item.headline}</h3>
        <p className="discovery-caption">{item.caption}</p>
      </div>
      <div className="discovery-visual">{item.illustration}</div>
    </div>
  );
}

export function FeatureShowcase() {
  return (
    <div className="discovery-stack">
      {DISCOVERY_ITEMS.map((item) => (
        <DiscoveryRow key={item.id} item={item} />
      ))}
    </div>
  );
}
