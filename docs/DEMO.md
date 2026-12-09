# CodeReview Agent Demo

## Before the demo

1. Start the backend and frontend using the commands in the root [README](../README.md#running-both-servers).
2. Configure `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` for a live review, or leave the backend in mock mode for an offline walkthrough.
3. Open <http://localhost:5173> and choose **New review**.

## Walkthrough

1. In **Demo sample**, select **Buggy Order App**. Point out the code editor, language and mode controls, and the safety note that submitted code is analyzed statically and never executed.
2. Click **Run review**. The same New Review workspace shows the progress stages, live activity, model-call count, and any warnings. Open **View agent trace** to inspect the detailed event timeline.
3. When analysis completes, inspect the findings. Use the severity summary and filters, select a finding, and show its **Problem**, **Fix**, and **Diff** tabs. Explain that fixes marked invalid are withheld and automatic fixes are unavailable for some findings.
4. Try the code wrapping and font-size controls, copy the source or report, and navigate with Previous/Next. Dismiss a finding and use Undo to restore it.
5. If validated fixes are available, open **Apply safe fixes** and inspect the preview. The editor is changed only after explicitly replacing its content and confirming.
6. Click **New review** in the completed findings view to return to the composer. Open **History** to view a saved review; saved reviews are read-only and can be returned to history or a new review.

## Offline walkthrough

Use the **Demo replay** controls in the header to load a recorded fixture. Replays are labeled as recorded output and do not make a live Gemini request. Select the degraded replay to show how retry warnings and incomplete reviews are surfaced.

## Key design points

- Deterministic static analyzers run alongside focused specialist model reviews; a verifier checks evidence and validates eligible fixes.
- Retryable provider failures are surfaced as warnings. Incomplete reviews are marked degraded instead of being presented as clean passes.
- Code is treated as untrusted input and is never executed by the review UI.
- History privacy controls can prevent source code and suggested patches from being stored.
