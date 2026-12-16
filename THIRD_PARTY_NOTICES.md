# Third-party notices

This project implements original code. The following external projects, tools,
documents and design patterns were used as references:

| Source | Use in this repository | License / status |
|---|---|---|
| `manhuaju-skills-pack` / `short-drama-produce` | prepare → confirm → run → collect → audit safety-gate pattern, job fingerprinting, provider adapter boundaries | MIT; no source file copied verbatim |
| `media-api-hub` | AgentScope and ShyfAI endpoint/model contracts; upload, polling and response-shape reference | Machine-local documentation; adapter code here is an original implementation |
| `wan3-prompt-expert` | Prompt-contract validation ideas (duration, aspect ratio, reference caps) | Design reference only; no code copied |
| `asset-qc-audit` and `D:\ai-drama-studio-wan3` review/OCR tools | Image corner audit, contact sheet, black/freeze and OCR QC ideas | Design reference only; no code copied |
| Bohrium CLI 2.12.0 | Optional `bohr paper`, `bohr pdf`, `bohr lkm` integration | External dependency; not bundled |
| `paper-ready` | Deterministic scientific rendering and numeric-traceability philosophy | MIT; separate project, no code copied |
| Okabe & Ito (2008) | Colour-blind-safe palette | Referenced in documentation |

The bundled example data and fixture outputs are synthetic. No API keys,
credentials, private papers or personal data are included in this repository.
