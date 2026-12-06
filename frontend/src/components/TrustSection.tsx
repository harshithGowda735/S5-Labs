import { useInViewReveal } from "../hooks/useReveal";

interface TrustItem {
  id: string;
  label: string;
  caption: string;
}

const TRUST_ITEMS: TrustItem[] = [
  {
    id: "deterministic",
    label: "Deterministic Decisions",
    caption: "Consistent rules evaluate every proposal.",
  },
  {
    id: "human",
    label: "Human Oversight",
    caption: "Sensitive actions pause for explicit review.",
  },
  {
    id: "crypto",
    label: "Cryptographic Authorization",
    caption: "Approved actions carry a bound authorization.",
  },
  {
    id: "execution",
    label: "Controlled Execution",
    caption: "Changes flow only through governed pathways.",
  },
  {
    id: "verification",
    label: "Independent Verification",
    caption: "Outcomes are confirmed after execution.",
  },
  {
    id: "records",
    label: "Tamper-Evident Records",
    caption: "Every decision and outcome remains traceable.",
  },
];

function TrustGlyph({ id }: { id: string }) {
  switch (id) {
    case "deterministic":
      return (
        <svg viewBox="0 0 36 36" width="36" height="36" fill="none" aria-hidden="true">
          <rect
            x="4"
            y="4"
            width="28"
            height="28"
            rx="3"
            fill="#E7EFE5"
            stroke="#123D30"
            strokeWidth="1.5"
          />
          <path d="M11 18h14M18 11v14" stroke="#123D30" strokeWidth="1.8" />
          <circle cx="18" cy="18" r="3.5" fill="#39785C" />
        </svg>
      );
    case "human":
      return (
        <svg viewBox="0 0 36 36" width="36" height="36" fill="none" aria-hidden="true">
          <rect
            x="4"
            y="4"
            width="28"
            height="28"
            rx="3"
            fill="#FBF4E4"
            stroke="#8A5A14"
            strokeWidth="1.5"
          />
          <circle cx="18" cy="14" r="4" stroke="#8A5A14" strokeWidth="1.7" />
          <path
            d="M10.5 26c0-3.6 3.4-5.5 7.5-5.5s7.5 1.9 7.5 5.5"
            stroke="#8A5A14"
            strokeWidth="1.7"
          />
        </svg>
      );
    case "crypto":
      return (
        <svg viewBox="0 0 36 36" width="36" height="36" fill="none" aria-hidden="true">
          <rect x="4" y="4" width="28" height="28" rx="3" fill="#123D30" />
          <path
            d="M18 9l-8 3.2v5.4c0 4.6 3.3 8 8 9.4 4.7-1.4 8-4.8 8-9.4v-5.4L18 9z"
            stroke="#E7EFE5"
            strokeWidth="1.6"
          />
          <circle cx="18" cy="18" r="2.5" fill="#A8C5A5" />
        </svg>
      );
    case "execution":
      return (
        <svg viewBox="0 0 36 36" width="36" height="36" fill="none" aria-hidden="true">
          <rect
            x="4"
            y="4"
            width="28"
            height="28"
            rx="3"
            fill="#E7EFE5"
            stroke="#39785C"
            strokeWidth="1.5"
          />
          <path d="M11 18h14" stroke="#123D30" strokeWidth="1.8" />
          <path d="M20 13l5 5-5 5" stroke="#123D30" strokeWidth="1.8" />
        </svg>
      );
    case "verification":
      return (
        <svg viewBox="0 0 36 36" width="36" height="36" fill="none" aria-hidden="true">
          <rect
            x="4"
            y="4"
            width="28"
            height="28"
            rx="3"
            fill="#FFFFFF"
            stroke="#123D30"
            strokeWidth="1.5"
          />
          <circle cx="18" cy="18" r="8" fill="#E7EFE5" stroke="#123D30" strokeWidth="1.5" />
          <path d="M14.5 18.2l2.4 2.4 4.8-4.8" stroke="#123D30" strokeWidth="1.8" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 36 36" width="36" height="36" fill="none" aria-hidden="true">
          <rect
            x="4"
            y="4"
            width="28"
            height="28"
            rx="3"
            fill="#F6F5EF"
            stroke="#3E6E9E"
            strokeWidth="1.5"
          />
          <rect x="11" y="11" width="14" height="4" rx="1" fill="#3E6E9E" />
          <rect x="11" y="17" width="14" height="4" rx="1" fill="#123D30" />
          <rect x="11" y="23" width="9" height="3" rx="1" fill="#A8C5A5" />
        </svg>
      );
  }
}

export function TrustSection() {
  const { ref, isVisible } = useInViewReveal<HTMLDivElement>(0.15);

  return (
    <section id="security" className="public-section">
      <div className="public-container">
        <div className={`section-header-editorial${isVisible ? " is-visible" : ""}`}>
          <div className="public-eyebrow">Trust & Security</div>
          <h2 className="editorial-heading">Control at every critical boundary.</h2>
        </div>
        <div ref={ref} className={`trust-grid${isVisible ? " is-visible" : ""}`}>
          {TRUST_ITEMS.map((item, idx) => (
            <article
              key={item.id}
              className="trust-tile"
              style={{ transitionDelay: `${idx * 55}ms` }}
            >
              <div className="trust-icon">
                <TrustGlyph id={item.id} />
              </div>
              <h3>{item.label}</h3>
              <p>{item.caption}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
