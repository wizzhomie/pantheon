# What the reviewer must know about this repository

This is project context (ADR-002): the file lives in the repository, is reviewed like code and
is injected into the reviewer's prompt. It holds only the rules that cannot be derived from the diff.

- Public contracts are pydantic `StrictModel`: frozen, `extra="forbid"`, no fields «just in case».
  A new contract field is a new promise in the report.
- Project commands are argv lists. No `shell=True`, no string with `;` inside a single element.
- The verdict is computed by code. The model proposes findings but cannot issue PASS or remove a
  mandatory gate.
- Documentation does not promise what does not exist: if a feature is not written, the README says so
  outright.
- A test for every new behaviour; the exception is when a test is impossible, and then that is written down.
- Secrets do not reach artifacts or reports. The child check environment is an allow-list.

The reviewer's rules of substance: a defect, a risk and a test gap are the only three kinds of findings;
style, naming and formatting are not findings.
