import { Link } from "react-router-dom";
import { useInViewReveal } from "../hooks/useReveal";

const SIDE_MEDALLIONS = [
  { label: "Clause Extraction", tone: "teal", href: "#product" },
  { label: "Duplicate Detection", tone: "coral", href: "#product" },
  { label: "Seat Floor Guard", tone: "blue", href: "#product" },
  { label: "Approval Gate", tone: "amber", href: "#how-it-works" },
  { label: "Audit Lineage", tone: "forest", href: "#security" },
];

function MedallionIcon({ tone }: { tone: string }) {
  switch (tone) {
    case "teal":
      return (
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          aria-hidden="true"
        >
          <path d="M6 3h8l4 4v14H6V3z" />
          <path d="M9 12h6M9 16h4" />
        </svg>
      );
    case "coral":
      return (
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          aria-hidden="true"
        >
          <path d="M12 3l7 3v5c0 4.5-3 8.2-7 9.8-4-1.6-7-5.3-7-9.8V6l7-3z" />
          <path d="M9.5 12l1.8 1.8 3.5-3.6" />
        </svg>
      );
    case "blue":
      return (
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          aria-hidden="true"
        >
          <rect x="4" y="5" width="16" height="14" rx="2" />
          <path d="M8 10h8M8 14h5" />
        </svg>
      );
    case "amber":
      return (
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          aria-hidden="true"
        >
          <circle cx="12" cy="8" r="3.5" />
          <path d="M6 19c0-3 2.7-4.8 6-4.8s6 1.8 6 4.8" />
        </svg>
      );
    default:
      return (
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          aria-hidden="true"
        >
          <rect x="4" y="4" width="7" height="7" rx="1" />
          <rect x="13" y="4" width="7" height="7" rx="1" />
          <rect x="4" y="13" width="7" height="7" rx="1" />
          <rect x="13" y="13" width="7" height="7" rx="1" />
        </svg>
      );
  }
}

export function EditorialSpotlight() {
  const { ref, isVisible } = useInViewReveal<HTMLDivElement>(0.15);

  return (
    <section className="public-section public-section-surface">
      <div ref={ref} className={`public-container spotlight-grid${isVisible ? " is-visible" : ""}`}>
        <div className="spotlight-left">
          <div className="public-eyebrow">Operational Clarity</div>
          <h2 className="editorial-heading">Look ahead with contract-backed certainty.</h2>
          <p className="spotlight-copy">
            Connect agreements, software usage, and approvals in a single governed control plane.
          </p>
          <Link to="/login" className="spotlight-link">
            Access Platform →
          </Link>

          <div className="medallion-cluster" aria-label="Key control capabilities">
            {SIDE_MEDALLIONS.map((item, idx) => (
              <a
                key={item.label}
                href={item.href}
                className="medallion-item"
                style={{ transitionDelay: `${idx * 70}ms` }}
              >
                <span className={`medallion-circle tone-${item.tone}`}>
                  <MedallionIcon tone={item.tone} />
                </span>
                <span className="medallion-label">{item.label}</span>
                <span className="medallion-arrow" aria-hidden="true">
                  →
                </span>
              </a>
            ))}
          </div>
        </div>

        {/* Custom editorial character + lens illustration */}
        <div className="spotlight-art" aria-hidden="true">
          <svg viewBox="0 0 360 320" className="spotlight-svg" fill="none">
            {/* Soft botanical / architectural backdrop arc */}
            <path
              d="M270 20 C330 60, 345 150, 315 240"
              stroke="#A8C5A5"
              strokeWidth="12"
              strokeLinecap="round"
              opacity="0.35"
            />
            {/* Signal rays from lens */}
            <path d="M58 64 L82 78" stroke="#123D30" strokeWidth="1.8" strokeLinecap="round" />
            <path d="M46 92 L76 96" stroke="#39785C" strokeWidth="1.8" strokeLinecap="round" />
            <path d="M56 120 L82 112" stroke="#123D30" strokeWidth="1.8" strokeLinecap="round" />

            {/* Tripod stand */}
            <path d="M188 124 L150 292" stroke="#202522" strokeWidth="2.5" strokeLinecap="round" />
            <path d="M192 124 L218 292" stroke="#202522" strokeWidth="2.5" strokeLinecap="round" />
            <path d="M190 124 L184 282" stroke="#747C75" strokeWidth="2" strokeLinecap="round" />

            {/* Telescope / analytical lens */}
            <path
              d="M98 78 L236 106 L232 128 L94 106 Z"
              fill="#FFFFFF"
              stroke="#202522"
              strokeWidth="2.2"
              strokeLinejoin="round"
            />
            <path d="M132 85 L128 111 L152 115 L156 90 Z" fill="#D96B43" />
            <path d="M184 95 L181 120 L201 123 L204 99 Z" fill="#39785C" />
            <ellipse
              cx="96"
              cy="92"
              rx="6"
              ry="14"
              fill="#E7EFE5"
              stroke="#202522"
              strokeWidth="2"
            />

            {/* Operator silhouette in crisp editorial jacket */}
            <circle cx="256" cy="116" r="22" fill="#FFFFFF" stroke="#202522" strokeWidth="2.2" />
            <path
              d="M238 110 C240 93, 272 92, 276 114 C272 108, 250 106, 238 110 Z"
              fill="#123D30"
            />
            <circle cx="249" cy="116" r="2" fill="#202522" />
            {/* Jacket & posture */}
            <path
              d="M224 152 C226 140, 240 136, 258 138 C278 140, 294 156, 296 186 L300 268 L224 268 Z"
              fill="#D96B43"
              stroke="#202522"
              strokeWidth="2.2"
              strokeLinejoin="round"
            />
            <path
              d="M244 140 L256 268 L272 268 L266 142 Z"
              fill="#FFFFFF"
              stroke="#202522"
              strokeWidth="1.8"
            />
            {/* Arm reaching toward lens */}
            <path
              d="M232 162 L196 144 L204 128"
              stroke="#202522"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle cx="204" cy="126" r="6" fill="#FFFFFF" stroke="#202522" strokeWidth="2" />
          </svg>
        </div>
      </div>
    </section>
  );
}
