import { Link } from "react-router-dom";
import { ClosingCtaSection } from "../components/ClosingCtaSection";
import { EditorialSpotlight } from "../components/EditorialSpotlight";
import { FeatureShowcase } from "../components/FeatureShowcase";
import { FourStageJourney } from "../components/FourStageJourney";
import { HeroControlComposition } from "../components/HeroControlComposition";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { TrustSection } from "../components/TrustSection";
import { useInViewReveal } from "../hooks/useReveal";

export function HomePage() {
  const productHeader = useInViewReveal<HTMLDivElement>(0.2);
  const journeyHeader = useInViewReveal<HTMLDivElement>(0.2);

  return (
    <div className="public-shell">
      <PublicHeader />

      <main>
        <section className="public-hero">
          <div className="public-container public-hero-grid">
            <div className="public-hero-copy">
              <div className="public-eyebrow public-eyebrow-light">Financial Control Platform</div>
              <h1 className="public-hero-title">Intelligence meets financial control.</h1>
              <p className="public-hero-lead">
                Bring clarity, confidence and control to every financial decision.
              </p>
              <div className="public-hero-cta">
                <Link to="/login" className="btn public-hero-btn-primary">
                  Access Platform
                </Link>
                <a href="#how-it-works" className="btn public-hero-btn-ghost">
                  Discover How It Works
                </a>
              </div>
            </div>

            <HeroControlComposition />
          </div>
        </section>

        <section id="product" className="public-section">
          <div className="public-container">
            <div
              ref={productHeader.ref}
              className={`section-header-editorial${productHeader.isVisible ? " is-visible" : ""}`}
            >
              <div className="public-eyebrow">Product</div>
              <h2 className="editorial-heading">Designed for accountable financial teams</h2>
            </div>
            <FeatureShowcase />
          </div>
        </section>

        <EditorialSpotlight />

        <section id="how-it-works" className="public-section">
          <div className="public-container">
            <div
              ref={journeyHeader.ref}
              className={`section-header-editorial${journeyHeader.isVisible ? " is-visible" : ""}`}
            >
              <div className="public-eyebrow">How It Works</div>
              <h2 className="editorial-heading">From agreement to verified outcome</h2>
            </div>
            <FourStageJourney />
          </div>
        </section>

        <TrustSection />
        <ClosingCtaSection />
      </main>

      <PublicFooter />
    </div>
  );
}
