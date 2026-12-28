# Security and data handling

The public demo replays synthetic grants and aggregate study results. The local workbench models a directory and its readers. Keep it on loopback. Do not load live employee records, company access logs, database credentials or identity-provider tokens.

The local server writes state under `runs/`. Use a fresh test directory for each trial. Treat exports, audit checkpoints and screenshots as sensitive if you change the supplied fixtures.

The [schedule preview](examples/schedule-review/README.md) accepts coded CSV files in a trusted local directory. Codes, dates, assignments and the input digest can still link people across reports. Use synthetic data and keep output off shared logs. The digest identifies input bytes only. The review assumes a complete schedule and the bundled role definitions.

The [explanation](examples/schedule-review/explanation/README.md) validates the full input before isolating one person. HTML reports work offline without JavaScript. They include the same sensitive aliases and policy details as JSON. Use a new private output path. The six public examples are synthetic. A modeled alternative does not verify effective permissions in any connected database.

For a security issue, use [private reporting](https://github.com/BryanXu3/AccessRisk/security/advisories/new). Include the revision, the affected check, a synthetic input and the expected and observed decisions. Omit real subject identifiers and credentials.
