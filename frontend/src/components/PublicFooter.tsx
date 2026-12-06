import { Link } from "react-router-dom";

export function PublicFooter() {
  return (
    <footer className="public-footer">
      <div className="public-container public-footer-inner">
        <div>
          <div className="public-footer-brand">S5-Labs</div>
          <p className="public-footer-desc">
            Contract-aware autonomous financial control for accountable teams.
          </p>
        </div>
        <nav className="public-footer-links" aria-label="Footer navigation">
          <a href="#product">Product</a>
          <a href="#how-it-works">How It Works</a>
          <a href="#security">Security</a>
          <Link to="/login">Access Platform</Link>
        </nav>
      </div>
    </footer>
  );
}
