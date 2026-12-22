
import { useEffect, useRef, useState } from "react";

function displayValue(value) {
  if (value === null || value === undefined || value === "") {
    return "not available";
  }
  return String(value);
}

function ScenarioDetailsJson({ result }) {
  const [copied, setCopied] = useState(false);
  const detailsRef = useRef(null);

  // Automatically expand whenever a new or updated result arrives.
  useEffect(() => {
    if (detailsRef.current) {
      detailsRef.current.open = true;
    }
  }, [result]);

  const details = result || {};
  const parameter =
    details?.error?.failing_parameter ||
    details?.diagnosis?.failing_parameter ||
    {};

  const resolution = details?.resolution || {};

  const changes =
    resolution.changes ||
    resolution.changed ||
    {};

  const changeEntries = Object.entries(changes);

  const hasParameter = Object.values(parameter).some(
    (value) => value !== null && value !== undefined && value !== ""
  );

  const hasRecovery =
    changeEntries.length > 0 ||
    Boolean(resolution.action) ||
    typeof resolution.verified === "boolean";

  const hasFieldFault = hasParameter || hasRecovery;

  const jsonText = JSON.stringify(details, null, 2);

  async function copyJson() {
    try {
      await navigator.clipboard.writeText(jsonText);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <section className="panel scenario-panel">
      <details
        ref={detailsRef}
        className="scenario-json-details"
        open
      >
        <summary>
          <strong>Details (JSON)</strong>
          <span>Live scenario execution response</span>
        </summary>

        {!hasFieldFault ? (
          <p className="scenario-json-no-fault">
            No field-level fault in this scenario.
          </p>
        ) : (
          <div className="scenario-json-highlights">
            {hasParameter && (
              <div className="scenario-json-highlight failure">
                <h3>Failing parameter</h3>
                <p>
                  <strong>Name:</strong>{" "}
                  {displayValue(parameter.name)}
                </p>
                <p>
                  <strong>Observed:</strong>{" "}
                  {displayValue(parameter.observed)}
                </p>
                <p>
                  <strong>Rule:</strong>{" "}
                  {displayValue(parameter.rule)}
                </p>
                <p>
                  <strong>Message:</strong>{" "}
                  {displayValue(parameter.message)}
                </p>
              </div>
            )}

            {hasRecovery && (
              <div className="scenario-json-highlight recovery">
                <h3>Recovery changes</h3>

                {resolution.action && (
                  <p>
                    <strong>Action:</strong>{" "}
                    {displayValue(resolution.action)}
                  </p>
                )}

                {changeEntries.length === 0 ? (
                  <p>Changes: not available</p>
                ) : (
                  changeEntries.map(([field, change]) => (
                    <div key={field}>
                      <strong>{field}</strong>
                      <p>
                        Before: {displayValue(change?.before)}
                      </p>
                      <p>
                        After: {displayValue(change?.after)}
                      </p>
                    </div>
                  ))
                )}

                <p>
                  <strong>Verified:</strong>{" "}
                  {resolution.verified === true
                    ? "Yes"
                    : resolution.verified === false
                      ? "No"
                      : "not available"}
                </p>
              </div>
            )}
          </div>
        )}

        <div className="scenario-json-toolbar">
          <strong>Live Response JSON</strong>
          <button type="button" onClick={copyJson}>
            {copied ? "Copied!" : "Copy JSON"}
          </button>
        </div>

        <pre className="scenario-json-code">
          <code>{jsonText}</code>
        </pre>
      </details>
    </section>
  );
}

export default ScenarioDetailsJson;
