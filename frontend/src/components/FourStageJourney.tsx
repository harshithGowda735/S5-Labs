import { useEffect, useState } from "react";
import { useInViewReveal, usePrefersReducedMotion } from "../hooks/useReveal";

interface JourneyStage {
  id: string;
  step: string;
  label: string;
  heading: string;
  sentence: string;
  signalLabel: string;
}

const JOURNEY_STAGES: JourneyStage[] = [
  {
    id: "understand",
    step: "01",
    label: "Understand",
    heading: "Understand the agreement.",
    sentence: "Contracts and financial records become structured information.",
    signalLabel: "Clauses highlighted",
  },
  {
    id: "analyze",
    step: "02",
    label: "Analyze",
    heading: "Connect spend with reality.",
    sentence: "Spend, usage and contractual obligations are reconciled.",
    signalLabel: "Terms compared",
  },
  {
    id: "govern",
    step: "03",
    label: "Govern",
    heading: "Put intelligence under control.",
    sentence: "Intelligent proposals meet deterministic rules and human approval where required.",
    signalLabel: "Gate & approval active",
  },
  {
    id: "verify",
    step: "04",
    label: "Verify",
    heading: "Prove what happened.",
    sentence: "Authorized actions are executed and their outcomes are independently verified.",
    signalLabel: "Outcome verified",
  },
];

function StageArtwork({ stageId, active }: { stageId: string; active: boolean }) {
  switch (stageId) {
    case "understand":
      return (
        <svg viewBox="0 0 120 76" className="journey-svg" fill="none" aria-hidden="true">
          <rect
            x="26"
            y="8"
            width="68"
            height="60"
            rx="3"
            fill="#FFFFFF"
            stroke="#39785C"
            strokeWidth="1.6"
          />
          <rect x="36" y="20" width="48" height="6" rx="1.5" fill="#D8DDD8" />
          <rect
            x="34"
            y="32"
            width="52"
            height="12"
            rx="2"
            fill={active ? "#E7EFE5" : "#F6F5EF"}
            stroke={active ? "#123D30" : "#D8DDD8"}
            strokeWidth="1.4"
          />
          <rect x="39" y="36" width="32" height="4" rx="1" fill="#123D30" />
          <circle cx="78" cy="38" r="4" fill={active ? "#39785C" : "#A8C5A5"} />
          <rect x="36" y="52" width="40" height="5" rx="1.5" fill="#E6EAE6" />
        </svg>
      );
    case "analyze":
      return (
        <svg viewBox="0 0 120 76" className="journey-svg" fill="none" aria-hidden="true">
          <rect
            x="14"
            y="16"
            width="38"
            height="44"
            rx="3"
            fill="#FFFFFF"
            stroke="#3E6E9E"
            strokeWidth="1.5"
          />
          <rect x="21" y="26" width="24" height="5" rx="1.5" fill="#3E6E9E" />
          <rect x="21" y="36" width="18" height="5" rx="1.5" fill="#D8DDD8" />
          <path
            d="M52 38 H74"
            stroke={active ? "#D96B43" : "#A8C5A5"}
            strokeWidth="2"
            strokeDasharray="3 3"
          />
          <circle
            cx="88"
            cy="38"
            r="19"
            fill={active ? "#FBF4E4" : "#FFFFFF"}
            stroke="#C88A2E"
            strokeWidth="1.6"
          />
          <path d="M88 26 V38 L97 44" stroke="#8A5A14" strokeWidth="1.8" />
        </svg>
      );
    case "govern":
      return (
        <svg viewBox="0 0 120 76" className="journey-svg" fill="none" aria-hidden="true">
          <rect
            x="22"
            y="14"
            width="38"
            height="48"
            rx="3"
            fill={active ? "#123D30" : "#FFFFFF"}
            stroke="#123D30"
            strokeWidth="1.6"
          />
          <path
            d="M41 25 L31 30 V39 C31 45 35 50 41 52 C47 50 51 45 51 39 V30 L41 25Z"
            stroke={active ? "#E7EFE5" : "#123D30"}
            strokeWidth="1.5"
          />
          <path d="M60 38 H74" stroke="#39785C" strokeWidth="1.8" />
          <circle
            cx="88"
            cy="38"
            r="16"
            fill={active ? "#E7EFE5" : "#FFFFFF"}
            stroke="#39785C"
            strokeWidth="1.6"
          />
          <circle cx="88" cy="33" r="4.5" stroke="#123D30" strokeWidth="1.4" />
          <path d="M79 47 C79 42 97 42 97 47" stroke="#123D30" strokeWidth="1.4" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 120 76" className="journey-svg" fill="none" aria-hidden="true">
          <rect
            x="20"
            y="14"
            width="80"
            height="48"
            rx="3"
            fill={active ? "#E7EFE5" : "#FFFFFF"}
            stroke="#123D30"
            strokeWidth="1.6"
          />
          <circle cx="44" cy="38" r="12" fill="#123D30" />
          <path d="M39 38l3.5 3.5 7-7" stroke="#FFFFFF" strokeWidth="1.8" />
          <rect x="64" y="30" width="26" height="6" rx="1.5" fill="#123D30" />
          <rect x="64" y="42" width="20" height="5" rx="1.5" fill="#39785C" />
        </svg>
      );
  }
}

export function FourStageJourney() {
  const reducedMotion = usePrefersReducedMotion();
  const { ref, isVisible } = useInViewReveal<HTMLDivElement>(0.2);
  const [activeIndex, setActiveIndex] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(() => !reducedMotion);

  useEffect(() => {
    if (reducedMotion) {
      setIsPlaying(false);
    }
  }, [reducedMotion]);

  useEffect(() => {
    if (!isVisible || !isPlaying || reducedMotion) {
      return;
    }
    const timer = window.setInterval(() => {
      setActiveIndex((prev) => (prev + 1) % JOURNEY_STAGES.length);
    }, 2400);
    return () => window.clearInterval(timer);
  }, [isVisible, isPlaying, reducedMotion]);

  const activeStage = JOURNEY_STAGES[activeIndex];

  return (
    <div
      ref={ref}
      className={`journey-wrap${isVisible ? " is-visible" : ""}`}
      data-reduced-motion={reducedMotion ? "true" : "false"}
    >
      <div className="journey-track" role="list" aria-label="Four-stage financial control journey">
        {JOURNEY_STAGES.map((stage, index) => {
          const isActive = index === activeIndex;
          const isPassed = index < activeIndex;
          return (
            <div
              key={stage.id}
              className="journey-item"
              role="listitem"
              style={{ transitionDelay: `${index * 85}ms` }}
            >
              <button
                type="button"
                className={`journey-card${isActive ? " is-active" : ""}${isPassed ? " is-passed" : ""}`}
                onClick={() => {
                  setActiveIndex(index);
                  setIsPlaying(false);
                }}
                onMouseEnter={() => {
                  if (!isPlaying) {
                    setActiveIndex(index);
                  }
                }}
                aria-current={isActive ? "step" : undefined}
              >
                <div className="journey-card-head">
                  <span className="journey-step mono">
                    {stage.step} · {stage.label}
                  </span>
                  <span className="journey-signal">{stage.signalLabel}</span>
                </div>
                <div className="journey-art-box">
                  <StageArtwork stageId={stage.id} active={isActive} />
                </div>
                <h3 className="journey-title">{stage.heading}</h3>
                <p className="journey-sentence">{stage.sentence}</p>
              </button>

              {index < JOURNEY_STAGES.length - 1 && (
                <div
                  className={`journey-connector${isActive ? " is-flowing" : ""}${isPassed ? " is-passed" : ""}`}
                  aria-hidden="true"
                >
                  <svg viewBox="0 0 44 16" className="journey-connector-svg" fill="none">
                    <path
                      d="M2 8 H38"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeDasharray="4 4"
                      className="journey-connector-path"
                    />
                    <path d="M34 3 L41 8 L34 13" stroke="currentColor" strokeWidth="1.8" />
                  </svg>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="journey-footer">
        <div>
          <div className="journey-active-label mono">
            Stage {activeStage.step}: {activeStage.label}
          </div>
          <p className="journey-principle">
            AI proposes. Deterministic policies decide. Authorization controls. Execution acts.
            Verification proves.
          </p>
        </div>
        <div className="journey-controls">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setActiveIndex(0);
              if (!reducedMotion) {
                setIsPlaying(true);
              }
            }}
          >
            Replay
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setIsPlaying((prev) => !prev)}
            disabled={reducedMotion}
            aria-pressed={isPlaying}
          >
            {reducedMotion ? "Reduced motion" : isPlaying ? "Pause" : "Play"}
          </button>
        </div>
      </div>
    </div>
  );
}
