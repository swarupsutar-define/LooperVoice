"use client";

const PIPELINE_STEPS = ["INCOMING", "ROUTING", "AI_ACTIVE", "BOOKING", "COMPLETE"];

interface PipelineProps {
  currentStep: number | string;
}

export default function Pipeline({ currentStep }: PipelineProps) {
  const idx =
    typeof currentStep === "number"
      ? currentStep
      : PIPELINE_STEPS.indexOf((currentStep || "").toUpperCase());
  const activeIdx = idx < 0 ? 2 : idx;

  return (
    <div className="pipeline">
      {PIPELINE_STEPS.map((step, i) => (
        <>
          {i > 0 && (
            <span className="pipeline-arrow" key={`arrow-${i}`}>
              <i className="fa-solid fa-chevron-right" />
            </span>
          )}
          <span
            key={step}
            className={`pipeline-step${i < activeIdx ? " done" : i === activeIdx ? " active" : ""}`}
          >
            {step}
          </span>
        </>
      ))}
    </div>
  );
}
