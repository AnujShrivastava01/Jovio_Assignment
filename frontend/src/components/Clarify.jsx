import { useState } from "react";
import { StepTrail } from "./Progress.jsx";

export default function Clarify({ request, interrupt, steps, onAnswer }) {
  const [answers, setAnswers] = useState(interrupt.questions.map(() => ""));
  const [sending, setSending] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setSending(true);
    await onAnswer(answers);
  }

  return (
    <section className="clarify">
      <h1 className="run-title">
        {request.role}
        {request.location && <span> in {request.location}</span>}
      </h1>
      <StepTrail steps={steps} />

      <form className="exchange" onSubmit={submit}>
        <p className="agent-says">
          Before I search, I need {interrupt.questions.length === 1 ? "one detail" : "a couple of details"}.
          {interrupt.reasoning && <span className="agent-why"> {interrupt.reasoning}</span>}
        </p>
        {interrupt.questions.map((q, i) => (
          <label key={i} className="qa">
            <span className="q">{q}</span>
            <input
              value={answers[i]}
              autoFocus={i === 0}
              onChange={(e) => setAnswers(answers.map((a, j) => (j === i ? e.target.value : a)))}
              placeholder="Your answer"
            />
          </label>
        ))}
        <button className="primary" type="submit" disabled={sending}>
          {sending ? "Sending..." : "Continue with these answers"}
        </button>
      </form>
    </section>
  );
}
