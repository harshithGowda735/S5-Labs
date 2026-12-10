import { useEffect, useState } from "react";
import { usePrefersReducedMotion } from "../hooks/useReveal";

const HERO_STORY_STEPS = [
  "Sample agreement loaded",
  "Contract clauses highlighted",
  "Spend & usage aligned",
  "Action proposed for review",
  "Policy boundary evaluated",
  "Human approval confirmed",
  "Execution outcome verified",
];

export function HeroControlComposition() {
  const reducedMotion = usePrefersReducedMotion();
  const [beat, setBeat] = useState(6);

  useEffect(() => {
    if (reducedMotion) {
      setBeat(6);
      return;
    }
    setBeat(0);
    const timer = window.setInterval(() => {
      setBeat((prev) => (prev + 1) % HERO_STORY_STEPS.length);
    }, 1800);
    return () => window.clearInterval(timer);
  }, [reducedMotion]);

  return (
    <div
      className="hero-composition"
      aria-label="Illustrative financial control environment"
      data-reduced-motion={reducedMotion ? "true" : "false"}
    >
      <div className="hero-comp-dots" aria-hidden="true" />
      <svg className="hero-comp-arcs" viewBox="0 0 480 440" fill="none" aria-hidden="true">
        <circle cx="380" cy="340" r="130" stroke="rgba(168, 197, 165, 0.18)" strokeWidth="1" />
        <circle cx="380" cy="340" r="95" stroke="rgba(168, 197, 165, 0.12)" strokeWidth="1" />
        <path
          d="M145 145 C 205 145, 210 215, 275 215"
          stroke={beat >= 2 ? "#E7EFE5" : "rgba(168, 197, 165, 0.35)"}
          strokeWidth="1.6"
          strokeDasharray="4 4"
          className="hero-svg-flow"
        />
        <path
          d="M285 248 C 285 300, 225 305, 200 342"
          stroke={beat >= 4 ? "#E7EFE5" : "rgba(168, 197, 165, 0.35)"}
          strokeWidth="1.6"
          strokeDasharray="4 4"
          className="hero-svg-flow is-delayed"
        />
        <circle cx="275" cy="215" r="4" fill={beat >= 2 ? "#E7EFE5" : "#A8C5A5"} />
        <circle cx="200" cy="342" r="4" fill={beat >= 5 ? "#D96B43" : "#A8C5A5"} />
      </svg>

      {/* Floating Story Notification */}
      <div className="hero-float-notice" aria-live="polite">
        <span className="hero-notice-dot" aria-hidden="true" />
        <span>{HERO_STORY_STEPS[beat]}</span>
      </div>

      {/* 1 & 2: Floating Contract Document + Highlighted Clauses */}
      <div
        className={`hero-card hero-card-contract${beat === 0 || beat === 1 ? " is-focused" : ""}`}
      >
        <div className="hero-card-eyebrow">Illustrative Agreement</div>
        <div className="hero-doc-lines">
          <div className="hero-doc-line w-85" />
          <div className={`hero-doc-highlight${beat >= 1 ? " is-lit" : ""}`}>
            <span className="hero-doc-check" aria-hidden="true">
              ✓
            </span>
            <span>Minimum seat floor · Page 4</span>
          </div>
          <div className="hero-doc-line w-70" />
          <div className={`hero-doc-highlight is-amber${beat >= 1 ? " is-lit" : ""}`}>
            <span className="hero-doc-mark" aria-hidden="true">
              !
            </span>
            <span>Renewal notice · 90 days</span>
          </div>
        </div>
      </div>

      {/* 3: Financial Activity & Vendor Usage */}
      <div className={`hero-card hero-card-activity${beat === 2 ? " is-focused" : ""}`}>
        <div className="hero-activity-head">
          <span>Vendor Usage & Spend</span>
          <span className="hero-activity-tag">Sample</span>
        </div>
        <svg viewBox="0 0 220 72" className="hero-activity-svg" fill="none" aria-hidden="true">
          <path
            d="M4 54 C 36 48, 54 28, 86 34 C 118 40, 140 18, 174 22 C 194 25, 206 15, 216 12"
            stroke="#123D30"
            strokeWidth="2.2"
          />
          <path
            d="M4 54 C 36 48, 54 28, 86 34 C 118 40, 140 18, 174 22 C 194 25, 206 15, 216 12 L216 70 L4 70 Z"
            fill="rgba(57, 120, 92, 0.14)"
          />
          <circle cx="174" cy="22" r="4" fill="#D96B43" />
          <circle cx="216" cy="12" r="4" fill="#123D30" />
        </svg>
        <div className="hero-usage-mini">
          <span>Active utilization</span>
          <span className="mono">Floor protected</span>
        </div>
      </div>

      {/* 4, 5 & 6: Policy Decision & Approval Notification */}
      <div className={`hero-card hero-card-approval${beat >= 3 && beat <= 5 ? " is-focused" : ""}`}>
        <div className="hero-approval-top">
          <span className="hero-approval-badge">{beat >= 4 ? "Policy Gate" : "Proposal"}</span>
          <span className="hero-approval-state">
            {beat >= 5 ? "Approved" : beat >= 4 ? "Review" : "Pending"}
          </span>
        </div>
        <div className="hero-approval-title">Adjust unused licenses</div>
        <div className="hero-approval-bars">
          <span
            className="hero-bar-fill"
            style={{ width: beat >= 5 ? "100%" : beat >= 4 ? "66%" : "33%" }}
          />
        </div>
      </div>

      {/* 7: Execution Confirmation */}
      <div className={`hero-card hero-card-execution${beat === 6 ? " is-focused" : ""}`}>
        <span className="hero-exec-shield" aria-hidden="true">
          <svg
            width="18"
            height="18"
            viewBox="0 0 18 18"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
          >
            <path d="M9 2L3 4.5v4.5c0 3.7 2.5 6.4 6 7.5 3.5-1.1 6-3.8 6-7.5V4.5L9 2z" />
            <path d="M6.4 9.2l1.8 1.8 3.4-3.5" />
          </svg>
        </span>
        <div>
          <div className="hero-exec-title">{beat >= 6 ? "Outcome Verified" : "Awaiting Gate"}</div>
          <div className="hero-exec-sub">Independent check recorded</div>
        </div>
      </div>
    </div>
  );
}
