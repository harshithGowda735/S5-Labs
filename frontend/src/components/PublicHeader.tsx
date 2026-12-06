import { useState } from "react";
import { Link } from "react-router-dom";
import { useScrollProgress } from "../hooks/useReveal";

export function PublicHeader() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const scrollProgress = useScrollProgress();

  return (
    <header className="public-header">
      <div className="public-container public-header-inner">
        <Link to="/" className="public-wordmark">
          <span className="public-wordmark-mark" aria-hidden="true">
            S5
          </span>
          <span>S5-Labs</span>
        </Link>

        <nav className="public-nav" aria-label="Public navigation">
          <a href="#product" className="public-nav-link">
            Product
          </a>
          <a href="#how-it-works" className="public-nav-link">
            How It Works
          </a>
          <a href="#security" className="public-nav-link">
            Security
          </a>
        </nav>

        <div className="public-header-actions">
          <Link to="/login" className="btn public-header-cta">
            Access Platform
          </Link>
          <button
            type="button"
            className="btn public-mobile-toggle"
            aria-expanded={mobileOpen}
            aria-controls="public-mobile-menu"
            aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            {mobileOpen ? "Close" : "Menu"}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <nav
          id="public-mobile-menu"
          className="public-mobile-menu"
          aria-label="Mobile public navigation"
        >
          <a href="#product" className="public-mobile-link" onClick={() => setMobileOpen(false)}>
            Product
          </a>
          <a
            href="#how-it-works"
            className="public-mobile-link"
            onClick={() => setMobileOpen(false)}
          >
            How It Works
          </a>
          <a href="#security" className="public-mobile-link" onClick={() => setMobileOpen(false)}>
            Security
          </a>
          <Link to="/login" className="btn public-header-cta" onClick={() => setMobileOpen(false)}>
            Access Platform
          </Link>
        </nav>
      )}
      <div className="scroll-progress-track" aria-hidden="true">
        <span className="scroll-progress-bar" style={{ transform: `scaleX(${scrollProgress})` }} />
      </div>
      <div
        className="scroll-progress-track"
        aria-hidden="true"
      >
        <span
          className="scroll-progress-bar"
          style={{ transform: `scaleX(${scrollProgress})` }}
        />
      </div>
    </header>
  );
}
