import { Link } from "react-router-dom";
import { useInViewReveal } from "../hooks/useReveal";

export function ClosingCtaSection() {
  const { ref, isVisible } = useInViewReveal<HTMLElement>(0.2);

  return (
    <section ref={ref} className={`public-cta-band${isVisible ? " is-visible" : ""}`}>
      <svg className="cta-motif-svg" viewBox="0 0 360 200" fill="none" aria-hidden="true">
        <circle cx="290" cy="100" r="88" stroke="rgba(168, 197, 165, 0.16)" strokeWidth="1" />
        <circle cx="290" cy="100" r="56" stroke="rgba(168, 197, 165, 0.22)" strokeWidth="1" />
        <path
          d="M40 140 C 120 140, 150 60, 290 60"
          stroke="rgba(231, 239, 229, 0.35)"
          strokeWidth="1.5"
          strokeDasharray="4 4"
          className="hero-svg-flow"
        />
      </svg>
      <div className="public-container public-cta-inner">
        <div>
          <h2 className="public-cta-title">Take control of your financial operations.</h2>
          <p className="public-cta-sub">
            Discover a more accountable way to manage financial decisions.
          </p>
        </div>
        <div className="public-cta-actions">
          <Link to="/login" className="btn public-cta-btn">
            Access Platform
          </Link>
          <a href="#how-it-works" className="btn public-hero-btn-ghost">
            Explore How It Works
          </a>
        </div>
      </div>
    </section>
  );
}
