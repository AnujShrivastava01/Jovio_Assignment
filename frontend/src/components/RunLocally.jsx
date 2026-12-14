const REPO = "https://github.com/AnujShrivastava01/Jovio_Assignment";

// Shown instead of the search form when live searches aren't available here:
// on the public demo (no API keys on the server) or locally before keys are added.
export default function RunLocally({ demo, missing, samples, onOpenSample }) {
  return (
    <section className="local">
      <h1 className="ask-title">{demo ? "Run your own search" : "Add your API keys"}</h1>
      <p className="ask-sub">
        {demo
          ? "This online version shows real briefs that were made earlier. To search any role and city, run it on your computer with your own free keys. It takes about five minutes to set up."
          : `Live searches need these settings in your .env file: ${missing.join(", ")}. Saved briefs still work without them.`}
      </p>

      <ol className="local-steps">
        <li>
          <h3>Get two keys</h3>
          <p>
            An Anthropic API key from <a href="https://console.anthropic.com">console.anthropic.com</a>, and a free
            JSearch key from <a href="https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch">RapidAPI</a> (Basic
            plan, no card).
          </p>
        </li>
        <li>
          <h3>Download and install</h3>
          <pre>
            {`git clone ${REPO}.git
cd Jovio_Assignment
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt`}
          </pre>
        </li>
        <li>
          <h3>Add the keys and start</h3>
          <pre>
            {`copy .env.example .env      (then paste your keys into .env)
python -m scout.server       (then open http://localhost:8000)`}
          </pre>
          <p className="muted">On macOS or Linux, use source .venv/bin/activate and cp instead of copy.</p>
        </li>
      </ol>

      {samples.length > 0 && (
        <div className="local-samples">
          <h2>Or look at a real brief now</h2>
          <div className="local-sample-row">
            {samples.map((s) => (
              <button key={s.name} onClick={() => onOpenSample(s.name)}>
                <span className="local-role">{s.role}</span>
                <span className="muted">{s.location}, {s.outlook}</span>
              </button>
            ))}
          </div>
        </div>
      )}
      <p className="muted">
        Source code and setup guide: <a href={REPO}>{REPO.replace("https://", "")}</a>
      </p>
    </section>
  );
}
