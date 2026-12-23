# Security and data handling

The public demo replays synthetic grants and aggregate study results. The local workbench models a directory and its readers. Keep it on loopback. Do not load live employee records, company access logs, database credentials or identity-provider tokens.

The local server writes state under `runs/`. Use a fresh test directory for each trial. Treat exports, audit checkpoints and screenshots as sensitive if you change the supplied fixtures.

For a security issue, use [private reporting](https://github.com/BryanXu3/AccessRisk/security/advisories/new). Include the revision, the affected check, a synthetic input and the expected and observed decisions. Omit real subject identifiers and credentials.
